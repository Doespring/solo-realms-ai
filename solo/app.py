import asyncio
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager, aclosing
from typing import Literal
from pathlib import Path
import psutil
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import Field,SecretStr
from fastapi.exceptions import RequestValidationError
from .contracts import Strict, Hero, Master, Plan, Step
from .selection import Selection
from .version import VERSION
from .storage import Store, dump
from .llm import CloudLLM,CloudUnavailable,BudgetExceeded
from .cloud_settings import CloudSettings,CloudProfile,KeyVaultError,select_vault
from .cloud_cost import CostLedger
from .game import Game
from .profiles import RISK_LIMITATION

ROOT = Path(__file__).resolve().parents[1]

# The chat-only shell (?ui=chat) is one screen: the story feed and the composer.
# The panel scripts are not loaded at all, so their panels never reach the DOM,
# and the markup between the cut markers in web/index.html is dropped. The list
# lives here only: a copy inside the test would drift away from the application.
# wizard.js is the hero editor itself: the chat shell has no rules panel and
# no second copy of the catalogues, so without it the second step of the one
# entry dead-ends. Dropping it makes «Собрать героя» find no window.soloWizard.
CHAT_ONLY_SCRIPTS = ('play.js', 'wizard.js')
CHAT_ONLY_CUT = ('<!-- chat-only:cut -->', '<!-- /chat-only:cut -->')
SCRIPT_SRC = re.compile(r'<script\b[^>]*\bsrc="([^"]+)"[^>]*>\s*</script>\s*', re.I)


def chat_only_shell(html: str) -> str:
    """Reduce web/index.html to the single chat screen served for ?ui=chat."""
    start, end = CHAT_ONLY_CUT
    html = re.sub(re.escape(start) + r'.*?' + re.escape(end) + r'\s*', '', html, flags=re.S)
    def kept(match):
        name = match.group(1).split('?')[0].rsplit('/', 1)[-1]
        return match.group(0) if name in CHAT_ONLY_SCRIPTS else ''
    html = SCRIPT_SRC.sub(kept, html)
    return re.sub(r'<html\b', '<html data-ui="chat"', html, count=1)

class NewCampaign(Strict):
    """r210: единственный калькулятор — Nat20.

    Поля ``hero``, ``ruleset`` и мира остались в контракте, чтобы старый
    клиент получил причину отказа с текстом, а не 422 на незнакомое поле.
    Они больше не читаются: лист героя считает движок Nat20, а не ручная
    форма. Кампания без явной сцены Nat20 не создаётся вовсе.
    """
    name: str = Field(min_length=1,max_length=100)
    scene: Literal['lantern-post'] | None = None
    hero: Hero | None = None
    ruleset: str = Field(default='dnd2024',max_length=80)
    world_mode: str = Field(default='story',pattern='^(story|sandbox|mixed)$')
    map_travel: bool = False
class ActionRequest(Strict):
    request_id: str = Field(min_length=1,max_length=80)
    text: str = Field(min_length=1,max_length=4000)
    mode: str = Field(default='action',pattern='^(action|dialogue|gm)$')
    target: str = Field(default='',max_length=120)
    step: Step | None = None
class PlayRequest(Strict):
    request_id: str = Field(min_length=1,max_length=80)
    text: str = Field(min_length=1,max_length=4000)
    selection: Selection | None = None

class CommandTurnRequest(Strict):
    request_id: str = Field(pattern=r'^[a-zA-Z0-9_.-]{1,80}$')
    text: str = Field(min_length=1, max_length=4000)
    expected_version: int = Field(ge=0, strict=True)
    selected_target: str | None = Field(default=None, max_length=120)
class SaveRequest(Strict):
    name: str = Field(min_length=1,max_length=100)
class NarrativeRequest(Strict):
    regenerate: bool = False
class NarrativeCorrection(Strict):
    text: str = Field(min_length=1,max_length=12000)
class ProposalDecision(Strict):
    approve: bool
class ProfileRequest(Strict):
    name: str = Field(min_length=1,max_length=100)
    master: Master

class ApiKeyRequest(Strict):
    api_key: SecretStr=Field(min_length=1,max_length=4096)
class ConfirmBudget(Strict):
    confirm: bool

logger=logging.getLogger('solo.app')

# Человеческие имена полей и причин для отказа формы. Английский `msg` pydantic
# уходит игроку как есть только там, где своего перевода нет.
_FIELD_TITLES={'name':'имя героя','draft':'черновик героя','answers':'ответы шагов',
    'build':'лист героя','hero':'герой','text':'текст','adventure':'приключение',
    'request_id':'номер запроса','prepared_spells':'заклинания','ability_scores':'характеристики',
    'selected_choices':'выборы класса','backstory':'предыстория','background_slug':'предыстория',
    # n02: профиль мастера — тоже форма; игроку нужен темп, а не путь в JSON.
    'master.literary.rhythm':'темп повествования','master.literary':'художественный стиль',
    'master.literary.detail':'подробность','master.literary.emotion':'эмоциональность',
    'master.literary.dialogue':'диалоги','master.literary.imagery':'образность',
    'master.literary.initiative':'инициативность подачи','master.literary.surprises':'сюжетные неожиданности',
    'master.literary.freedom':'фокус мира','master.literary.tension':'атмосфера',
    'master.literary.pace':'темп','master.literary.npc_autonomy':'самостоятельность NPC',
    'master.literary.focus':'акцент','master.literary.consequences':'подача последствий',
    'master.profile_name':'имя профиля'}
_VALIDATION_TEXTS={'string_too_short':'пустое или слишком короткое значение',
    'string_too_long':'слишком длинный текст','missing':'поле не передано',
    'dict_type':'ожидается набор «ключ → значение»','list_type':'ожидается список',
    'int_parsing':'нужно целое число','int_type':'нужно целое число',
    'float_parsing':'нужно число','literal_error':'недопустимое значение',
    'bool_parsing':'нужно «да» или «нет»','extra_forbidden':'лишнее поле',
    'string_type':'ожидается текст','value_error':'значение не принято'}


def validation_message(rows):
    """Русская причина отказа формы, а не общее «не удалось обработать запрос»."""
    parts=[]
    for row in list(rows or ())[:3]:
        loc=[str(part) for part in (row.get('loc') or ()) if part not in ('body','query','path')]
        field='.'.join(loc) or 'запрос'
        named=_FIELD_TITLES.get(field) or _FIELD_TITLES.get(field.split('.')[0]) or field
        parts.append(named+' — '+_VALIDATION_TEXTS.get(row.get('type'),row.get('msg') or 'значение не принято'))
    return ('Сервер не принял запрос: '+'; '.join(parts)+'.') if parts else 'Сервер не принял запрос: неверная форма тела.'


def create_app(db=None,llm=None,*,local_port=8000,experimental=False,offline_mock=False,web_auth=None):
    from .prototype_profile import application_database
    store = Store(application_database(db))
    cloud_settings=getattr(llm,'settings',None) or CloudSettings(store.path.parent/'cloud-profiles.json',select_vault(store.path.parent/'cloud-secrets'))
    costs=getattr(llm,'ledger',None) or CostLedger(store.path.parent/'cloud-usage.sqlite3')
    game = Game(store,llm or CloudLLM(cloud_settings,costs))
    readiness={'status':'initializing'}
    @asynccontextmanager
    async def lifespan(app):
        async def initialize():
            try:
                async with game.operation:
                    readiness.update(await game.llm.warmup() if hasattr(game.llm,'warmup') else {'status':'ready'})
            except Exception as exc:readiness.update(status='unavailable',error=str(exc))
        task=asyncio.create_task(initialize())
        # r238: разбор книги не ждёт вкладку. Прогон живёт в базе, поэтому прошлый
        # процесс мог умереть посреди разбора: на старте всё, у чего есть остаток,
        # продолжается само, а дальше за брошенным следит сторож (`tick` раз в 60 с).
        # Прогон, который сам не поднялся, сторож поднимет на первом же проходе.
        pipeline=getattr(app.state,'preparation_pipeline',None)
        watchdog=boot=None
        if pipeline is not None and not offline_mock:
            from .preparation_watchdog import PreparationWatchdog
            try:interval=float(os.environ.get('SOLO_PREPARATION_WATCHDOG','60') or 60)
            except ValueError:interval=60.0
            if interval>0:
                watchdog=PreparationWatchdog(pipeline,interval=interval,
                    log_path=store.path.parent/'preparation-watchdog.log')
                app.state.preparation_watchdog=watchdog
            async def boot_work():
                try:
                    raised=await pipeline.resume_pending()
                    if raised:logger.warning('r238: поднял после перезапуска %s прогон(ов) подготовки: %s',len(raised),', '.join(raised))
                except Exception as exc:logger.warning('r238: подъём подготовки после перезапуска не удался: %s',exc)
                if watchdog is not None:await watchdog.start()
            boot=asyncio.create_task(boot_work())
        yield
        task.cancel()
        try:await task
        except asyncio.CancelledError:pass
        if boot is not None:
            boot.cancel()
            try:await boot
            except asyncio.CancelledError:pass
        if watchdog is not None:await watchdog.stop()
        if hasattr(app.state,'preparation_pipeline'):await app.state.preparation_pipeline.close()
        if hasattr(app.state,'adventure_jobs'):app.state.adventure_jobs.close()
        if hasattr(game.llm,'close'):await game.llm.close()
    app = FastAPI(title='Solo Realms AI',docs_url=None,redoc_url=None,lifespan=lifespan)
    app.state.store,app.state.game = store,game
    app.state.cloud_settings,app.state.costs=cloud_settings,costs
    app.state.desktop=None
    app.state.local_port=local_port
    app.state.experimental=experimental
    app.state.offline_mock=offline_mock

    @app.post('/api/campaigns/{campaign}/command-turn')
    async def command_turn(request: Request, campaign: str, body: CommandTurnRequest):
        from .saas import check_and_consume_quota, QuotaExceededError
        _u = getattr(request.state, 'user', None)
        if _u:
            try:
                check_and_consume_quota(store, int(_u['id']), 'turn', cost_rub=0.04)
            except QuotaExceededError as exc:
                raise HTTPException(429, {'code': 'quota_exceeded', 'message': str(exc)}) from exc
        return await game.play_command(campaign, body.request_id, body.text, body.expected_version, selected_target=body.selected_target)

    @app.post('/api/campaigns/{campaign}/command-turn/stream')
    async def command_turn_stream(request: Request, campaign: str, body: CommandTurnRequest):
        from .saas import check_and_consume_quota, QuotaExceededError
        _u = getattr(request.state, 'user', None)
        if _u:
            try:
                check_and_consume_quota(store, int(_u['id']), 'turn', cost_rub=0.04)
            except QuotaExceededError as exc:
                raise HTTPException(429, {'code': 'quota_exceeded', 'message': str(exc)}) from exc
        from .cloud import STREAM_SINK
        q: asyncio.Queue = asyncio.Queue()

        async def _runner():
            tok = STREAM_SINK.set(q)
            try:
                res = await game.play_command(campaign, body.request_id, body.text, body.expected_version, selected_target=body.selected_target)
                await q.put({'type': 'done', 'result': res})
            except Exception as exc:
                await q.put({'type': 'error', 'message': str(exc)})
            finally:
                STREAM_SINK.reset(tok)

        task = asyncio.create_task(_runner())

        async def _gen():
            try:
                while True:
                    ev = await q.get()
                    yield 'data: ' + dump(ev) + '\n\n'
                    if ev.get('type') in ('done', 'error'):
                        break
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(_gen(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    from .tabletop_api import register_tabletop_api
    register_tabletop_api(app,store,game)
    use_web_auth = (os.environ.get('SOLO_WEB_AUTH','').strip().lower() in ('1','true','yes')) if web_auth is None else bool(web_auth)
    allow_register = os.environ.get('SOLO_ALLOW_REGISTER','').strip().lower() in ('1','true','yes')
    allowed_hosts = ([h.strip() for h in os.environ.get('SOLO_ALLOWED_HOSTS','*').split(',') if h.strip()]
                     if use_web_auth else ['127.0.0.1','localhost','testserver'])
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=allowed_hosts)

    # r250: журнал действий владельца — что нажал, что запросил, что ответил сервер.
    from .telemetry import install as install_actions
    install_actions(app, Path(os.environ['SOLO_ACTIONS_LOG']) if os.environ.get('SOLO_ACTIONS_LOG')
                    else store.path.parent/'actions.jsonl')

    from .tactics_api import register_tactics_api
    register_tactics_api(app, store)

    from .saas_api import register_saas_api
    register_saas_api(app, store, auth_enabled=use_web_auth)

    from .web_auth import register_web_auth, same_origin
    register_web_auth(app, store, enabled=use_web_auth, allow_register=allow_register)

    @app.middleware('http')
    async def local_only(request,call_next):
        origin = request.headers.get('origin')
        local_origins = (f'http://127.0.0.1:{local_port}',f'http://localhost:{local_port}','http://testserver')
        origin_ok = (origin in local_origins) or (use_web_auth and same_origin(request))
        if request.method not in ('GET','HEAD') and origin and not origin_ok:
            # n02: у отказа есть машиночитаемый код и русская причина — экран печатает
            # message, а код уходит в журнал. Голый текст читался как «не удалось».
            return JSONResponse({'detail':{'code':'foreign_origin','message':
                'Запрос пришёл с чужого адреса и не принят. Откройте приложение по адресу 127.0.0.1 и повторите.'}},status_code=403)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'"
        return response

    @app.exception_handler(KeyError)
    async def missing(request,exc):
        # str(KeyError) оборачивает текст в кавычки: игрок читал «'Кампания не
        # найдена'». Причина называется как есть, без обёртки.
        return JSONResponse({'detail':str(exc.args[0]) if exc.args else 'Не найдено'},status_code=404)
    @app.exception_handler(ValueError)
    async def invalid(request,exc):
        return JSONResponse({'detail':str(exc)},status_code=409)

    @app.exception_handler(BudgetExceeded)
    async def budget(request,exc):
        return JSONResponse({'detail':str(exc),'code':'budget_exceeded','approval':exc.approval,'quote':exc.quote,'currency':exc.currency},status_code=409)
    @app.exception_handler(CloudUnavailable)
    async def unavailable(request,exc):return JSONResponse({'detail':str(exc)},status_code=503)
    @app.exception_handler(KeyVaultError)
    async def key_vault(request,exc):
        # Отказ хранилища — не 500 и не трейсбек: человеку нужен русский текст и что делать.
        return JSONResponse({'detail':str(exc)},status_code=409)
    @app.exception_handler(RequestValidationError)
    async def validation(request,exc):
        # Never echo rejected input values, including a submitted API key.
        rows=[{'loc':e['loc'],'type':e['type'],'msg':e['msg']} for e in exc.errors()]
        # Отказ формы раньше уходил только списком pydantic: ни в журнале, ни на экране
        # причины не было. Теперь поля и тип есть в журнале, а рядом с `detail` (форма
        # списка не изменилась) лежит русская `message`, которую читает клиент.
        logger.warning('api: форма запроса отклонена %s %s: %s',request.method,request.url.path,
            '; '.join(f"{'.'.join(str(part) for part in row['loc'])} {row['type']}" for row in rows[:5]))
        return JSONResponse({'detail':rows,'message':validation_message(rows)},status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(request,exc):
        # 500 без записи в журнале оставлял игрока с «Не удалось обработать запрос» и без
        # причины: приложение логировало маршруты почти никак. Любая необработанная
        # ошибка оставляет в журнале тип, маршрут и трейсбек.
        logger.exception('api: необработанная ошибка %s %s',request.method,request.url.path)
        return JSONResponse({'detail':{'code':'internal','message':
            'Внутренняя ошибка приложения: действие не выполнено. Повторите; если повторяется — сообщите время и шаг.'}},status_code=500)

    @app.get('/')
    def index(request: Request):
        ui=request.query_params.get('ui')
        page=ROOT/'web/index.html'
        if ui=='chat':
            return HTMLResponse(chat_only_shell(page.read_text(encoding='utf-8')))
        v2=ROOT/'web/v2/index.html'
        if ui!='classic' and v2.exists() and (ui=='v2' or not os.environ.get('SOLO_TEST')):
            return FileResponse(v2)
        if experimental:
            mode='OFFLINE MOCK · без AI-запросов' if offline_mock else 'Облачный Мастер · подключение и расходы включаются вами'
            html=page.read_text(encoding='utf-8').replace('<body>',
                '<body><div role="status" class="notice">ЭКСПЕРИМЕНТАЛЬНЫЙ ПРОТОТИП · '+mode+'</div>')
            return HTMLResponse(html)
        return FileResponse(page)
    from .navigation import register_document_api
    register_document_api(app,ROOT)
    app.mount('/static',StaticFiles(directory=ROOT/'web'),name='static')

    @app.get('/manifest.webmanifest')
    def pwa_manifest():
        return FileResponse(ROOT / 'web' / 'manifest.webmanifest', media_type='application/manifest+json')

    @app.get('/sw.js')
    def pwa_service_worker():
        return FileResponse(
            ROOT / 'web' / 'sw.js',
            media_type='application/javascript',
            headers={'Service-Worker-Allowed': '/', 'Cache-Control': 'no-cache'},
        )

    @app.get('/api/health')
    async def health():
        available=await game.llm.available()
        status='unconfigured' if not available else ('ready' if getattr(game.llm,'last_generation',None) else 'configured')
        from .build_identity import build_identity
        # build_identity() shells out to git; running it here would block the event
        # loop and starve every other request until git returns.
        identity=await asyncio.to_thread(build_identity)
        return dict(product='Solo Realms AI',llm=available,version=VERSION,offline=offline_mock,cloud_only=not offline_mock,
                    experimental=experimental,build=identity['build'],commit=identity['commit'],
                    readiness={**readiness,'status':status},risk_limitation=RISK_LIMITATION)

    @app.get('/api/desktop/status')
    def desktop_status():return app.state.desktop.status() if app.state.desktop else {'available':False}

    @app.get('/api/ai/profiles')
    def ai_profiles():return cloud_settings.public()
    from .cloud_setup import SetupCloud
    @app.post('/api/ai/setup')
    async def ai_setup(body:SetupCloud):
        from .cloud_setup import setup
        if not isinstance(game.llm,CloudLLM):raise ValueError('Подключение недоступно для тестового адаптера')
        async with game.operation:return await setup(game.llm,body)
    @app.get('/api/ai/groq-preset')
    def groq_preset():
        from .groq import preset,CANDIDATES
        return dict(profile=preset().model_dump(mode='json'),candidates=CANDIDATES,verification='documentation_only',account_models_verified=False)
    @app.get('/api/ai/routerai-preset')
    def routerai_preset():
        from .ai_roles import routerai_preset
        return dict(profile=routerai_preset().model_dump(mode='json'),verification='public_catalog_only',account_models_verified=False,generation_tested=False)
    @app.get('/api/ai/quota')
    def quota():return cloud_settings.quota
    @app.post('/api/ai/profiles')
    async def ai_save(body:CloudProfile):
        from .cloud_settings import KNOWN_PROVIDERS,verify_public_address
        async with game.operation:
            previous=cloud_settings.profiles.get(body.id)
            if body.enabled and (previous is None or not previous.enabled):raise ValueError('Используйте «Включить облачный AI» и подтвердите разовый лимит расходов.')
            if body.total_budget!=(previous.total_budget if previous else None):raise ValueError('Общий лимит меняется только через явное подтверждение включения AI.')
            # Кому достанется ключ, решают провайдер и адрес, а не модель: смена
            # модели — тот же сервер. Изменился получатель — старый ключ больше
            # не действует, профиль выключен, включение заново требует лимита.
            changed=previous is not None and previous.delivery_target()!=body.delivery_target()
            if previous is None or changed:
                # getaddrinfo блокирующий: в потоке, иначе держит событийный цикл.
                await asyncio.to_thread(verify_public_address,body.base_url)
            custom=body.provider.strip().lower() not in KNOWN_PROVIDERS and (previous is None or changed)
            notice=None
            if changed:
                body=body.model_copy(update=dict(enabled=False))
                notice=('Провайдер или адрес изменены: профиль выключен, сохранённый ключ удалён. '
                        'Включите облачный AI заново и подтвердите лимит расходов.')
            profile_id=cloud_settings.save(body)
            if changed and cloud_settings.vault.exists(profile_id):cloud_settings.vault.delete(profile_id)
            return dict(id=profile_id,key_present=cloud_settings.vault.exists(profile_id),disabled=changed,notice=notice,
                        warning=('Свой адрес: ключ будет отправлен на сервер, который вы указали. '
                                 'Убедитесь, что это ваш сервер или ему можно доверять.') if custom else None)
    @app.get('/api/ai/profiles/{profile}/status')
    def ai_profile_status(profile:str):
        from .cloud_control import status
        return status(cloud_settings,profile,costs)
    from .cloud_control import EnableCloud
    @app.post('/api/ai/profiles/{profile}/enable')
    async def ai_enable(profile:str,body:EnableCloud):
        from .cloud_control import enable
        async with game.operation:return enable(cloud_settings,costs,profile,body,getattr(game.llm,'session',None))
    @app.post('/api/ai/profiles/{profile}/activate')
    async def ai_activate(profile:str):
        async with game.operation:cloud_settings.activate(profile)
        return {'active':profile}
    @app.delete('/api/ai/profiles/{profile}')
    async def ai_delete(profile:str):
        async with game.operation:cloud_settings.delete(profile)
        return {'deleted':True}
    @app.put('/api/ai/profiles/{profile}/key')
    async def ai_key(profile:str,body:ApiKeyRequest):
        async with game.operation:
            cloud_settings.profile(profile);cloud_settings.vault.set(profile,body.api_key.get_secret_value())
        return {'key_present':True}
    @app.delete('/api/ai/profiles/{profile}/key')
    async def ai_delete_key(profile:str):
        async with game.operation:cloud_settings.profile(profile);cloud_settings.vault.delete(profile)
        return {'key_present':False}
    @app.get('/api/ai/profiles/{profile}/models')
    async def ai_models(profile:str):
        if not isinstance(game.llm,CloudLLM):raise ValueError('Каталог недоступен для тестового адаптера')
        return await game.llm.models(profile)
    @app.get('/api/ai/profiles/{profile}/endpoints/{role}')
    async def ai_endpoints(profile:str,role:str):
        if not isinstance(game.llm,CloudLLM):raise ValueError('Каталог недоступен для тестового адаптера')
        return await game.llm.endpoints(profile,role)
    @app.post('/api/ai/profiles/{profile}/probe')
    async def ai_probe(profile:str):
        async with game.operation:
            if cloud_settings.active!=profile:raise ValueError('Сначала активируйте профиль')
            from .ai_roles import select_role
            cfg,_=select_role(cloud_settings.profile(profile),'connection')
            bound=1024 if cfg.thinking in ('low','medium') else 64
            text=''.join([c async for c in game.llm.stream('Ответь по-русски одним словом.','Готов?',mode='connection',max_tokens=bound,temperature=.05)])
            return {'text':text,'generation_tested':True,'metric':game.llm.metrics[-1]}
    @app.get('/api/ai/costs')
    def ai_costs(campaign:str|None=None):
        result=costs.summary(campaign,getattr(game.llm,'session',None))
        result['limits']=costs.quotas(cloud_settings.profile(),getattr(game.llm,'session',None)) if cloud_settings.active else []
        return result
    @app.post('/api/ai/budgets/{approval}/approve')
    async def ai_approve(approval:str,body:ConfirmBudget):
        if not body.confirm:raise ValueError('Нужно явное подтверждение')
        costs.approve(approval);return {'approved':approval,'single_use':True}

    @app.get('/api/campaigns')
    def campaigns(request: Request):
        from .saas import list_campaigns_for_user
        return list_campaigns_for_user(store, getattr(request.state, 'user', None))

    # n02: чтение кампании и её лент говорит одним языком отказов. Раньше лента
    # старой кампании отдавала 200 и пустоту, а ненайденная — строку с кавычками;
    # игрок видел «Не удалось обработать запрос» и не знал, что делать.
    MISSING_CAMPAIGN=dict(code='campaign_not_found',
        message='Кампания не найдена: возможно, её удалили. Откройте список кампаний и выберите другую.')
    def readable_campaign(campaign):
        """Кампания для чтения: нет такой — 404, сохранение прежней версии — 409."""
        try:current=store.campaign(campaign)
        except KeyError:raise HTTPException(404,MISSING_CAMPAIGN) from None
        from .command_backend import is_native,legacy_refusal
        if not is_native(current):raise HTTPException(409,legacy_refusal())
        return current

    @app.post('/api/campaigns')
    async def create(request: Request, body:NewCampaign):
        # r210: кампания рождается только через Nat20. Прежний путь считал лист
        # героя рукописным калькулятором (RulesetRepository/RulesetEngine) и
        # принимал кампанию без единого признака движка — так и появлялся
        # rules_backend=legacy. Теперь без сцены Nat20 — отказ с причиной.
        from .command_backend import creation_refusal
        if body.scene is None:raise HTTPException(409,creation_refusal())
        name=body.name.strip()
        if not name:raise ValueError('Введите название кампании.')
        from .playable_ui import create_native_campaign
        async with game.operation:
            result=await asyncio.to_thread(create_native_campaign,store,name,body.scene)
        from .saas import bind_campaign_owner
        _u = getattr(request.state, 'user', None)
        if _u: bind_campaign_owner(store, result['id'], int(_u['id']))
        return dict(id=result['id'],name=result['name'],backend='nat20')
    @app.delete('/api/campaigns/{campaign}')
    async def delete_campaign(campaign:str):
        """Удаление кампании вместе с историей — только по явному подтверждению игрока.

        Возвращаем число удалённых записей — по нему видно, что чистилась вся
        история, а не одна строка кампании. Ключи кабинета, профили Мастера и
        книги сюда не входят: кампания владеет только своей историей.
        """
        async with game.operation:
            try:removed=store.delete_campaign(campaign)
            except KeyError:raise HTTPException(404,MISSING_CAMPAIGN) from None
        return dict(deleted=campaign,rows=removed)

    @app.get('/api/campaigns/{campaign}')
    def state(campaign:str):
        # r210: сохранение прежней версии не открывается. Не миграция и не
        # бейдж совместимости: ручного калькулятора больше нет, поэтому
        # человеку нужна причина и предложение начать новую кампанию.
        current = readable_campaign(campaign)
        current['master']={**Master().model_dump(),**current['master']}
        from .combat_view import public_campaign
        history=store.history(campaign);conversation=store.conversation_history(campaign)
        # One accepted turn is one public exchange. A conversational turn is
        # written twice by design: an event in the journal (with its narrative)
        # and a conversation row linked to that event by context.journal_id.
        # Both are true records, so nothing is deleted; the projection marks the
        # linked row with 'journal_event' so the reader renders one pair instead
        # of two. Two identical-sounding player lines remain two turns because
        # their journals and request ids differ.
        journals={str(r.get('id')) for r in history}
        for row in conversation:
            context=row.get('context')
            # The column stores JSON text, so a reader that expects a dict sees
            # nothing and silently keeps the duplicate pair on screen.
            if isinstance(context,str):
                try:context=json.loads(context)
                except ValueError:context=None
            link=context.get('journal_id') if isinstance(context,dict) else None
            if link and str(link) in journals:row['journal_event']=str(link)
        # The reader needs to know whether older turns exist and how to ask for
        # them; without this the page simply ended at fifty.
        total=store.conversation_count(campaign)
        more=len(conversation)<total
        return dict(**public_campaign(current),conversation_cursor=store.conversation_cursor(conversation),
                    conversation_total=total,conversation_more=more,
                    history=history,pending=store.pending(campaign),saves=store.saves(campaign),gm_history=store.gm_history(campaign),conversation=conversation)

    @app.get('/api/campaigns/{campaign}/conversation')
    def conversation_page(campaign:str,before:str='',limit:int=50):
        """Older dialogue, addressed by the cursor the campaign response returned."""
        # Лента — продолжение той же кампании: те же 404 и 409, что у самой
        # кампании, иначе игрок получал пустую историю вместо причины.
        readable_campaign(campaign)
        cursor=None
        if before:
            try:
                created,ident=json.loads(before)
                cursor=(float(created),str(ident))
            except (ValueError,TypeError):
                # Битый курсор приходит только из испорченной ссылки: код и
                # русская причина вместо голого 400 без объяснения.
                raise HTTPException(400,dict(code='history_cursor_invalid',
                    message='Ссылка на продолжение истории повреждена. Откройте кампанию заново — история начнётся с последних реплик.')) from None
        limit=max(1,min(int(limit),200))
        rows=store.conversation_history(campaign,limit=limit,before=cursor)
        return dict(conversation=rows,conversation_cursor=store.conversation_cursor(rows),
                    conversation_more=len(rows)==limit)

    @app.post('/api/campaigns/{campaign}/actions')
    async def action(campaign:str,body:ActionRequest):
        try:
            return await game.route(campaign,body)
        except Exception as exc:
            if isinstance(exc,(ValueError,KeyError)):
                raise
            raise HTTPException(503,'Облачный Мастер недоступен или выдал неверный JSON: '+str(exc)) from exc

    @app.put('/api/actions/{action}')
    async def edit(action:str,body:Plan):
        async with game.operation:
            return store.edit(action,body)
    @app.post('/api/actions/{action}/cancel')
    async def cancel(action:str):
        async with game.operation:
            store.cancel(action)
            return {'ok':True}
    @app.post('/api/actions/{action}/confirm')
    async def confirm(action:str):
        async with game.operation:
            return game.public_event(store.apply(action))

    @app.post('/api/events/{event}/narrate')
    async def narrate(event:str,body:NarrativeRequest):
        store.event(event)
        async def stream():
            try:
                async with aclosing(game.narrate(event,body.regenerate)) as stream:
                    async for data in stream:
                        yield 'data: '+dump(data)+'\n\n'
            except Exception as exc:
                yield 'data: '+dump({'type':'error','message':str(exc)})+'\n\n'
        return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

    @app.put('/api/events/{event}/narrative')
    async def correct(event:str,body:NarrativeCorrection):
        async with game.operation:return game.public_event(store.edit_narrative(event,body.text))

    @app.post('/api/events/{event}/proposals/{proposal}')
    async def proposal(event:str,proposal:str,body:ProposalDecision):
        async with game.operation:
            result=store.decide_proposal(event,proposal,body.approve)
            return {'event':game.public_event(result) if result else None}

    @app.post('/api/gm/{message}/stream')
    async def gm_stream(message:str):
        store.gm_message(message)
        async def stream():
            async with aclosing(game.gm_answer(message)) as stream:
                async for data in stream:yield 'data: '+dump(data)+'\n\n'
        return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-cache'})

    @app.get('/api/master/profiles')
    def profiles():
        # n02: чтение библиотеки профилей не падает из-за одной записи. Профиль,
        # сохранённый прежней версией или импортированным JSON, может держать
        # значение вне допустимых (`literary.rhythm`='' и подобное); строгий
        # `model_validate` ронял ВЕСЬ список английским дампом pydantic, и экран
        # мастера не открывался вовсе. Теперь запись отдаётся как есть, а `repair`
        # по-русски называет поле, которое надо выбрать заново.
        rows=[]
        for p in store.profiles():
            try:master=Master.model_validate(p['master']).model_dump()
            except ValueError as error:
                reasons=[]
                for detail in list(getattr(error,'errors',lambda:[])())[:3]:
                    loc='.'.join(['master',*[str(part) for part in detail.get('loc',())]])
                    named=_FIELD_TITLES.get(loc) or _FIELD_TITLES.get(loc.split('.')[0]) or loc
                    reasons.append(named+' — '+_VALIDATION_TEXTS.get(detail.get('type'),detail.get('msg') or 'значение не принято'))
                rows.append({**p,'master':p['master'],'repair':'; '.join(reasons)})
                continue
            rows.append({**p,'master':master})
        return rows

    @app.post('/api/master/profiles')
    async def add_profile(body:ProfileRequest):
        async with game.operation:return {'id':store.create_profile(body.name,body.master)}

    @app.put('/api/master/profiles/{profile}')
    async def edit_profile(profile:str,body:ProfileRequest):
        async with game.operation:store.change_profile(profile,body.name,body.master)
        return {'id':profile}

    @app.delete('/api/master/profiles/{profile}')
    async def delete_profile(profile:str):
        async with game.operation:store.change_profile(profile,delete=True)
        return {'deleted':profile}

    @app.get('/api/master/profiles/{profile}/history')
    def profile_history(profile:str):return store.profile_history(profile)

    @app.post('/api/campaigns/{campaign}/undo')
    async def undo(campaign:str):
        async with game.operation:
            from .combat_view import public_campaign
            return public_campaign(store.undo(campaign))

    @app.post('/api/campaigns/{campaign}/reroll-last')
    async def reroll_last(campaign:str):
        async with game.operation:
            cur = store.campaign(campaign)
            hist = [h for h in store.history(campaign, limit=25) if not h.get('undone')]
            if not hist:
                raise HTTPException(400, 'Нет ходов для пересказа.')
            last = hist[-1]
            ev_id = last.get('id')
            prev_text = str(last.get('narrative') or '')
            player_input = str(last.get('input') or last.get('original') or '')
            if not ev_id:
                raise HTTPException(400, 'Последний ход не поддерживает пересказ.')
            from .master_behavior import build_master_directive
            m_cfg = cur.get('master') if isinstance(cur.get('master'), dict) else {}
            directive = build_master_directive(m_cfg)
            system = (
                'Ты живой Мастер настольной RPG (D&D 2024) на русском языке. '
                'Перескажи сцену последнего хода свежими, другими словами и образами, СТРОГО сохраняя все произошедшие факты, '
                'результаты бросков, урон, хиты и действия игрока. Не выдумывай новых бросков и не меняй исход.\n\n'
                + directive
            )
            user_prompt = (
                f'Действие игрока: {player_input}\n'
                f'Предыдущий вариант описания (перепиши свежо и иначе, сохранив факты):\n{prev_text}'
            )
            if hasattr(game.llm, 'narrate_with_duo'):
                res = await game.llm.narrate_with_duo(
                    system, user_prompt, master=m_cfg, player_text=player_input,
                    max_tokens=min(520, int(m_cfg.get('max_tokens') or 360)),
                    temperature=min(1.1, float(m_cfg.get('temperature') or 0.75) + 0.12),
                )
                new_nar = str(res.get('text') or '').strip()
            else:
                new_nar = prev_text
            if not new_nar or len(new_nar) < 8:
                raise HTTPException(502, 'Мастер не вернул новый вариант описания.')
            with store.connection(True) as db:
                db.execute('UPDATE events SET narrative=?, narrative_status=? WHERE id=?', (new_nar, 'complete', ev_id))
            return dict(status='ok', event_id=ev_id, narrative=new_nar)

    @app.post('/api/campaigns/{campaign}/combat/potion')
    async def combat_potion(campaign: str):
        async with game.operation:
            from .combat_narrative import consume_combat_healing_potion, narrate_combat_action
            from .command_backend import command_backend
            try:
                res = await asyncio.to_thread(consume_combat_healing_potion, store, campaign)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            cur = store.campaign(campaign)
            nar = await narrate_combat_action(
                game, cur, 'Зелье лечения',
                [f"Выпито зелье лечения: восстановлено {res['heal']} HP ({res['before']} → {res['after']})."],
                rolls=[], damages=[], player_text='Пью зелье лечения',
            )
            ev = store.record_scenario(campaign, f"potion-{int(__import__('time').time()*1000)}", 'Пью зелье лечения', lambda _st: [dict(type='scripted', text=nar, roll=res['roll'])])
            with store.connection(True) as db:
                db.execute('UPDATE events SET narrative=?, narrative_status=? WHERE id=?', (nar, 'complete', ev['id']))
            cur = store.campaign(campaign)
            backend = command_backend(store, cur)
            return dict(
                status='resolved',
                state_version=cur['version'],
                rolls=[res['roll']],
                damages=[dict(target='hero', amount=res['heal'], heal=True)],
                narrative=nar,
                snapshot=backend.visible(backend.snapshot(cur)),
            )
    @app.post('/api/campaigns/{campaign}/combat/spell')
    async def combat_spell(campaign: str, body: dict):
        async with game.operation:
            from .combat_spells import cast_combat_spell
            from .combat_narrative import narrate_combat_action
            from .command_backend import command_backend
            spell_id = str((body or {}).get('spell_id') or '').strip()
            target_id = (body or {}).get('target') or None
            slot_level = (body or {}).get('slot_level')
            if not spell_id:
                raise HTTPException(400, 'Не указано заклинание.')
            try:
                sres = await asyncio.to_thread(cast_combat_spell, store, campaign, spell_id, target_id, slot_level)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            cur = store.campaign(campaign)
            nar = await narrate_combat_action(
                game,
                cur,
                f"Заклинание: {sres['spell_name']}",
                sres['summary_lines'],
                rolls=sres['rolls'],
                damages=sres['damages'],
                player_text=f"Применяю заклинание «{sres['spell_name']}»",
                target_id=sres.get('target_id'),
            )
            ev = store.record_scenario(
                campaign,
                f"spell-{int(__import__('time').time()*1000)}",
                f"Заклинание: {sres['spell_name']}",
                lambda _st: [dict(type='scripted', text=nar, rolls=sres['rolls'])],
            )
            with store.connection(True) as db:
                db.execute('UPDATE events SET narrative=?, narrative_status=? WHERE id=?', (nar, 'complete', ev['id']))
            cur = store.campaign(campaign)
            backend = command_backend(store, cur)
            return dict(
                status='resolved',
                state_version=cur['version'],
                rolls=sres['rolls'],
                damages=sres['damages'],
                narrative=nar,
                snapshot=backend.visible(backend.snapshot(cur)),
            )

    @app.get('/api/campaigns/{campaign}/journal')
    def campaign_journal(campaign: str):
        from .scene_journal import build_scene_journal
        try:
            return build_scene_journal(store, campaign)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/journal/notes')
    def campaign_journal_notes(campaign: str, body: dict):
        from .scene_journal import mutate_player_note
        try:
            return mutate_player_note(
                store,
                campaign,
                action=str((body or {}).get('action') or ''),
                text=str((body or {}).get('text') or ''),
                note_id=str((body or {}).get('note_id') or ''),
            )
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/combat/map')
    def campaign_combat_map(campaign: str, body: dict):
        from .scene_journal import set_combat_map
        try:
            active_map = set_combat_map(store, campaign, str((body or {}).get('map_url') or ''))
            return dict(status='ok', active_map=active_map)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/prototype/wizard/portrait/generate')
    async def generate_wizard_hero_portrait_api(request: Request, body: dict):
        from .portrait_gen import generate_wizard_portrait
        from .saas import bind_asset_owner, check_and_consume_quota, QuotaExceededError
        import secrets as _sec
        _u = getattr(request.state, 'user', None)
        if _u:
            try:
                check_and_consume_quota(store, int(_u['id']), 'image', cost_rub=7.16)
            except QuotaExceededError as exc:
                raise HTTPException(429, {'code': 'quota_exceeded', 'message': str(exc)}) from exc
        b = body if isinstance(body, dict) else {}
        owner_id = str(b.get('owner_id') or '').strip() or ('wb-wiz-' + _sec.token_hex(6))
        if _u:
            bind_asset_owner(store, owner_id, int(_u['id']))
        try:
            return await generate_wizard_portrait(
                store,
                cloud_settings,
                owner_id=owner_id,
                name=str(b.get('name') or ''),
                species_slug=str(b.get('species_slug') or 'human'),
                class_slug=str(b.get('class_slug') or 'fighter'),
                gender=str(b.get('gender') or 'm'),
                backstory=str(b.get('backstory') or ''),
                equipment=list(b.get('equipment') or []) if isinstance(b.get('equipment'), list) else [],
            )
        except ValueError as exc:  # r367-wiz-portrait-err
            raise HTTPException(400, str(exc)) from exc
        except KeyVaultError as exc:
            raise HTTPException(400, f'Ошибка ключа API: {exc}') from exc
        except Exception as exc:
            raise HTTPException(502, f'Не удалось сгенерировать портрет: {exc}') from exc

    @app.put('/api/campaigns/{campaign}/hero-portrait')
    def set_campaign_hero_portrait(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        url = str(b.get('url') or '').strip()
        gender = str(b.get('gender') or '').strip()
        if url and not (url.startswith('/api/assets-media/') or url.startswith('/api/assets/') or url.startswith('/static/assets/portraits/')):
            raise HTTPException(400, 'Недопустимый адрес портрета.')
        try:
            with store.connection(True) as db:
                camp = store.campaign(campaign, db)
                st = camp['state']
                hero = st.setdefault('hero', {})
                hero['custom_portrait_url'] = url
                if gender:
                    hero['gender'] = gender
                db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign))
            return {'status': 'ok', 'url': url, 'gender': gender}
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/hero-portrait/generate')
    async def generate_campaign_hero_portrait(request: Request, campaign: str, body: dict):
        from .portrait_gen import generate_hero_portrait
        from .saas import check_and_consume_quota, QuotaExceededError
        _u = getattr(request.state, 'user', None)
        if _u:
            try:
                check_and_consume_quota(store, int(_u['id']), 'image', cost_rub=7.16)
            except QuotaExceededError as exc:
                raise HTTPException(429, {'code': 'quota_exceeded', 'message': str(exc)}) from exc
        b = body if isinstance(body, dict) else {}
        try:
            return await generate_hero_portrait(
                store,
                cloud_settings,
                campaign,
                gender=str(b.get('gender') or ''),
                custom_hint=str(b.get('hint') or ''),
            )
        except KeyError as exc:  # r367-camp-portrait-err
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyVaultError as exc:
            raise HTTPException(400, f'Ошибка ключа API: {exc}') from exc
        except Exception as exc:
            raise HTTPException(502, f'Не удалось сгенерировать портрет: {exc}') from exc

    @app.get('/api/campaigns/{campaign}/director')
    def get_campaign_director(campaign: str):
        from .director import director_public_snapshot
        try:
            return director_public_snapshot(store, campaign)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/director/settings')
    def post_campaign_director_settings(campaign: str, body: dict):
        from .director import update_director_settings
        try:
            return update_director_settings(store, campaign, body if isinstance(body, dict) else {})
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/director/backdrop')
    async def post_campaign_director_backdrop(request: Request, campaign: str, body: dict):
        from .visual_director import generate_scene_backdrop
        from .saas import check_and_consume_quota, QuotaExceededError
        _u = getattr(request.state, 'user', None)
        b = body if isinstance(body, dict) else {}
        if _u and bool(b.get('force', False)):
            try:
                check_and_consume_quota(store, int(_u['id']), 'image', cost_rub=7.16)
            except QuotaExceededError as exc:
                raise HTTPException(429, {'code': 'quota_exceeded', 'message': str(exc)}) from exc
        try:
            camp = store.campaign(campaign)
            st = camp.get('state') or {}
            sc = ((st.get('director') or {}).get('scene') or {})
            loc = str(b.get('location') or sc.get('location') or st.get('location') or camp.get('name') or '').strip()
            res = await generate_scene_backdrop(
                store, cloud_settings, campaign,
                location=loc,
                mood=str(sc.get('mood') or ''),
                weather=str(sc.get('weather') or ''),
                time_of_day=str(sc.get('time_of_day') or ''),
                force=bool(b.get('force', False)),
            )
            if _u and res and not res.get('cached') and not bool(b.get('force', False)):
                try:
                    check_and_consume_quota(store, int(_u['id']), 'image', cost_rub=7.16)
                except QuotaExceededError:
                    pass
            return res or {'url': '', 'cached': False, 'source': 'unavailable'}
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/director/npc/{npc_id}/portrait')
    async def post_campaign_npc_portrait(request: Request, campaign: str, npc_id: str, body: dict):
        from .visual_director import generate_npc_portrait
        from .saas import check_and_consume_quota, QuotaExceededError
        _u = getattr(request.state, 'user', None)
        b = body if isinstance(body, dict) else {}
        if _u:
            try:
                check_and_consume_quota(store, int(_u['id']), 'image', cost_rub=7.16)
            except QuotaExceededError as exc:
                raise HTTPException(429, {'code': 'quota_exceeded', 'message': str(exc)}) from exc
        try:
            res = await generate_npc_portrait(
                store, cloud_settings, campaign, npc_id,
                name=str(b.get('name') or ''),
                role=str(b.get('role') or ''),
                force=bool(b.get('force', False)),
            )
            return res or {'url': '', 'cached': False, 'source': 'unavailable'}
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/director/companion/{member_id}/tactic')
    def post_campaign_companion_tactic(campaign: str, member_id: str, body: dict):
        from .director import set_companion_tactic
        try:
            return set_companion_tactic(store, campaign, member_id, str((body or {}).get('tactic') or 'support'))
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/recap')
    async def post_campaign_recap(campaign: str, body: dict):
        from .chronicle_export import generate_campaign_recap
        b = body if isinstance(body, dict) else {}
        try:
            return await generate_campaign_recap(store, game, campaign, force=bool(b.get('force', False)))
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.get('/api/campaigns/{campaign}/chronicle/export')
    def export_campaign_chronicle(campaign: str, format: str = 'html'):
        from .chronicle_export import build_chronicle_data, render_chronicle_html, render_chronicle_pdf
        from urllib.parse import quote
        try:
            data = build_chronicle_data(store, campaign)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        safe_title = re.sub(r'[^\wа-яёА-ЯЁ0-9_-]+', '_', data['title']).strip('_') or 'chronicle'
        fmt = str(format or 'html').strip().lower()
        if fmt == 'pdf':
            pdf_bytes = render_chronicle_pdf(data, store, campaign)
            fname = quote(f'{safe_title}_chronicle.pdf')
            return Response(
                content=pdf_bytes,
                media_type='application/pdf',
                headers={'Content-Disposition': f"attachment; filename*=UTF-8''{fname}"},
            )
        html_doc = render_chronicle_html(data, store, campaign)
        fname = quote(f'{safe_title}_chronicle.html')
        return Response(
            content=html_doc.encode('utf-8'),
            media_type='text/html; charset=utf-8',
            headers={
                'Content-Disposition': f"attachment; filename*=UTF-8''{fname}",
                'X-Content-Type-Options': 'nosniff',
            },
        )

    @app.put('/api/campaigns/{campaign}/hero-background')
    def update_hero_background(campaign: str, body: dict):
        from .storage import dump
        text = str((body or {}).get('background') or '').strip()
        if len(text) > 16000:
            raise HTTPException(400, 'Предыстория не должна превышать 16 000 символов.')
        try:
            with store.connection(True) as db:
                camp = store.campaign(campaign, db)
                st = camp['state']
                hero = st.setdefault('hero', {})
                hero['background'] = text
                db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign))
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        return dict(status='ok', background=text)

    @app.post('/api/campaigns/{campaign}/saves')
    async def save(campaign:str,body:SaveRequest):
        async with game.operation:
            return {'id':store.save(campaign,body.name)}
    @app.post('/api/campaigns/{campaign}/restore/{checkpoint}')
    async def restore(campaign:str,checkpoint:str):
        async with game.operation:
            store.backup()
            from .combat_view import public_campaign
            return public_campaign(store.restore(campaign,checkpoint))

    @app.get('/api/campaigns/{campaign}/master/history')
    def master_history(campaign:str):
        return store.master_history(campaign)
    @app.put('/api/campaigns/{campaign}/master')
    async def master(campaign:str,body:Master):
        async with game.operation:
            store.master(campaign,body)
            return body

    @app.get('/api/assets-media/{owner_id}/{filename}')
    def get_asset_media(owner_id: str, filename: str):
        from .campaign_assets import owner_dir, _safe_segment
        try:
            fp = owner_dir(store, owner_id) / _safe_segment(filename)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not fp.exists() or not fp.is_file():
            raise HTTPException(404, 'Файл не найден.')
        return FileResponse(fp, media_type='image/jpeg')

    @app.get('/api/world-builder/{owner_id}/assets')
    def wb_list_assets(owner_id: str):
        from .campaign_assets import list_assets
        try:
            return list_assets(store, owner_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/world-builder/{owner_id}/assets')
    async def wb_upload_asset(
        owner_id: str,
        file: UploadFile = File(...),
        kind: str = Form('handout'),
        title: str = Form(''),
        description: str = Form(''),
    ):
        from .campaign_assets import save_uploaded_image
        raw = await file.read()
        try:
            item = await asyncio.to_thread(
                save_uploaded_image, store, owner_id, raw, file.filename or 'map.jpg',
                kind=kind, title=title, description=description, source='upload',
            )
            return dict(status='ok', asset=item)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete('/api/world-builder/{owner_id}/assets/{asset_id}')
    def wb_delete_asset(owner_id: str, asset_id: str):
        from .campaign_assets import delete_asset
        ok = delete_asset(store, owner_id, asset_id)
        if not ok:
            raise HTTPException(404, 'Материал не найден.')
        return dict(status='deleted', id=asset_id)

    @app.post('/api/world-builder/{owner_id}/analyze-pdf')
    async def wb_analyze_pdf(
        owner_id: str,
        file: UploadFile = File(...),
        title: str = Form(''),
        description: str = Form(''),
        gm_notes: str = Form(''),
        run_vision: str = Form('1'),
        run_bible: str = Form('1'),
    ):
        from .campaign_assets import process_pdf_upload
        raw = await file.read()
        if not raw or len(raw) > 80 * 1024 * 1024:
            raise HTTPException(400, 'Файл пуст или превышает 80 МБ.')
        fname = (file.filename or 'adventure.pdf').lower()
        if not fname.endswith('.pdf'):
            # Plain text / markdown fallback -> build campaign bible directly
            from .campaign_assets import build_campaign_bible, list_assets, load_manifest, save_manifest
            txt = raw.decode('utf-8', errors='replace')
            cur_a = list_assets(store, owner_id)
            bible = await build_campaign_bible(game, title, description, gm_notes, txt, cur_a['assets']) if run_bible != '0' else None
            if bible:
                m = load_manifest(store, owner_id)
                m['bible'] = bible
                save_manifest(store, owner_id, m)
            from .campaign_assets import detect_starting_level
            sl = detect_starting_level(txt) or (int(bible.get('starting_level')) if isinstance(bible, dict) and str(bible.get('starting_level') or '').isdigit() else 1)
            m = load_manifest(store, owner_id)
            m['starting_level'] = max(1, min(20, int(sl or 1)))
            save_manifest(store, owner_id, m)
            return dict(pages=1, text_chars=len(txt), extracted_count=len(cur_a['assets']), assets=cur_a['assets'], bible=bible, starting_level=m['starting_level'])
        return await process_pdf_upload(
            store, cloud_settings, game, owner_id, raw, file.filename or 'adventure.pdf',
            title=title, description=description, gm_notes=gm_notes,
            run_vision=(run_vision != '0'), run_bible=(run_bible != '0'),
        )

    @app.post('/api/world-builder/{owner_id}/build-bible')
    async def wb_build_bible(owner_id: str, body: dict):
        from .campaign_assets import build_campaign_bible, list_assets, load_manifest, save_manifest
        cur_a = list_assets(store, owner_id)
        bible = await build_campaign_bible(
            game,
            str(body.get('title') or ''),
            str(body.get('description') or ''),
            str(body.get('gm_notes') or ''),
            '',
            cur_a['assets'],
        )
        if bible:
            m = load_manifest(store, owner_id)
            m['bible'] = bible
            save_manifest(store, owner_id, m)
        return dict(status='ok', bible=bible, assets=cur_a['assets'])

    @app.post('/api/world-builder/{from_owner}/transfer/{to_owner}')
    def wb_transfer(from_owner: str, to_owner: str):
        from .campaign_assets import transfer_assets
        from .storage import dump
        data = transfer_assets(store, from_owner, to_owner)
        # Also persist bible & asset summaries into campaign state for instant GM access
        try:
            with store.connection(True) as db:
                camp = store.campaign(to_owner, db)
                st = camp['state']
                if data.get('bible'):
                    st['campaign_bible'] = data['bible']
                st['campaign_assets'] = data.get('assets') or []
                db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), to_owner))
        except Exception:
            pass
        return data

    @app.get('/api/master/presets')
    def master_presets():
        from .master_behavior import MASTER_PRESETS, PREVIEW_SCENES
        return dict(presets=MASTER_PRESETS, preview_scenes=PREVIEW_SCENES)

    @app.post('/api/master/preview')
    async def master_preview(body: dict):
        from .master_behavior import PREVIEW_SCENES, build_master_directive
        scene_id = str(body.get('scene') or 'tavern')
        scene = PREVIEW_SCENES.get(scene_id) or PREVIEW_SCENES['tavern']
        m_raw = body.get('master') if isinstance(body.get('master'), dict) else {}
        m_valid = Master.model_validate({k: v for k, v in m_raw.items() if k in Master.model_fields})
        m_dict = m_valid.model_dump()
        directive = build_master_directive(m_dict)
        system = (
            'Ты живой, выразительный Мастер настольной RPG (D&D 2024) на русском языке. '
            'Напиши короткую пробу голоса (1–2 абзаца) для заданной сцены, строго соблюдая характер, тон и акценты ниже.\n\n'
            + directive
        )
        if not hasattr(game.llm, 'narrate_with_duo'):
            return dict(text='[Офлайн-режим: предпросмотр голоса доступен при подключённом ИИ]', role='primary', model='offline', latency_ms=0, fallback_triggered=False)
        res = await game.llm.narrate_with_duo(
            system, scene['prompt'], master=m_dict, player_text=scene['prompt'],
            max_tokens=min(360, int(m_dict.get('max_tokens') or 320)),
            temperature=float(m_dict.get('temperature') or 0.75),
        )
        return dict(scene=scene_id, **res)

    @app.post('/api/master/probe-duo')
    async def master_probe_duo():
        import time as _time
        p_cfg = cloud_settings.profile(cloud_settings.active) if cloud_settings.active else None
        out = dict(primary=dict(ok=False), secondary=dict(ok=False))
        if not p_cfg or not hasattr(game.llm, 'stream'):
            return out
        for role_key, cfg in (('primary', p_cfg.narrator), ('secondary', p_cfg.secondary_narrator)):
            if not cfg or not getattr(cfg, 'model', None):
                out[role_key] = dict(ok=False, model=None, error='Модель не настроена')
                continue
            t0 = _time.monotonic()
            try:
                chunks = [c async for c in game.llm.stream(
                    'Ответь одним коротким предложением на русском.',
                    'Проверка связи: факел вспыхивает в темноте подземелья.',
                    mode='narrator', max_tokens=48, force_narrator=role_key,
                )]
                dt = int((_time.monotonic() - t0) * 1000)
                out[role_key] = dict(ok=True, model=cfg.model, latency_ms=dt, sample=''.join(chunks).strip()[:120])
            except Exception as exc:
                dt = int((_time.monotonic() - t0) * 1000)
                out[role_key] = dict(ok=False, model=cfg.model, latency_ms=dt, error=str(exc)[:160])
        return out
    @app.get('/api/events/{event}/prompt')
    def prompt(event:str):
        e=store.event(event)
        c=store.campaign(e['campaign'])
        c['state']=e['after_state']
        c['version']='event:'+event
        system,packet,master=game.compiler.narrator(c,e)
        return dict(system=system,packet=json.loads(packet),master=master.model_dump())

    @app.get('/api/performance')
    async def performance():
        process=psutil.Process()
        result=dict(cpu_percent=psutil.cpu_percent(),ram_available_mb=round(psutil.virtual_memory().available/1048576),
                    app_ram_mb=round(process.memory_info().rss/1048576),llm_calls=game.llm.metrics[-30:],
                    map_fps=None)
        result['runtime_ram_mb']=None;result['gpu']=None;result['cloud_only']=True
        result['costs']=costs.summary(session=getattr(game.llm,'session',None))['session']
        return result

    from .rules_api import register_rules_api
    register_rules_api(app,store,game)
    from .hybrid_rules_api import register_hybrid_rules_api
    register_hybrid_rules_api(app,store,game)
    from .combat_api import register_combat_api
    register_combat_api(app,store,game)
    from .inventory_api import register_inventory_api
    register_inventory_api(app,store,game)
    from .world_api import register_world_api
    register_world_api(app,store,game)
    from .visual_assets import register_visual_api
    register_visual_api(app,ROOT)
    from .data_management import register_data_api
    register_data_api(app,store,game)
    from .preparation import register_preparation_api
    register_preparation_api(app,store,game)
    from .adventure_api import register_adventure_api
    register_adventure_api(app,store,game)
    from .creation import register_creation_api
    register_creation_api(app,store,game)
    # Второй редактор (solo/character_creation.py) отключён по заданию
    # «единый путь»: у героя ровно один источник правил — мастер Nat20
    # (/api/prototype/options). Код сохранён намеренно, чтобы отключение было
    # обратимым; удаление файлов остаётся за владельцем.
    from .chronicles import register_chronicles_api
    register_chronicles_api(app,store)
    @app.get('/api/rules/knowledge')
    def rule_sources():return dict(sources=game.compiler.rule_knowledge.catalog(),private_index=True,model_calls=0)
    @app.get('/api/rules/knowledge/search')
    def rule_search(query:str,ruleset:str='dnd2024'):
        return game.compiler.rule_knowledge.search(query,ruleset)
    from .play_screen import register_play_screen_api
    register_play_screen_api(app,store,game)
    # L02: сверка уровня героя с книгой на старте кампании — чтение, «играем
    # так» и пересборка героя. Своё состояние (balance_override) переживает
    # перезапуск, потому что живёт в кампании, а не в экране.
    from .level_gate import register_level_gate_api
    register_level_gate_api(app,store,game,preparation=getattr(app.state,'preparation',None))
    # L02: кампании, начатые до этой правки, не имеют записанного требования
    # книги — сверка на старте молчала бы именно в них. Требование
    # восстанавливается из того же черновика книги одним журнальным событием
    # (без модели и без хода); нет черновика — кампания остаётся как была.
    try:
        from .level_gate import backfill_requirements
        restored=backfill_requirements(store,getattr(app.state,'preparation',None))
        if restored:logger.info('L02: требование книги восстановлено у %s кампаний',len(restored))
    except Exception as exc:logger.warning('L02: восстановление требования книги не удалось: %s',exc)
    # A02: старая кампания открывается всегда — чтение, проверка базы,
    # обновление на копии профиля и выгрузка истории. Своих чисел экран не считает.
    from .nat20_compat import register_nat20_compat_api
    register_nat20_compat_api(app,store,game)
    from .playable_ui import register_playable_ui_api
    register_playable_ui_api(app,store,game)
    if experimental:
        from importlib import import_module, util
        components={}
        for module_name, registration in (('solo.prototype_ui','register_prototype_ui_api'),
                                           ('solo.game','register_prototype_gm_api')):
            if util.find_spec(module_name) is None:
                components[registration]='pending'
                continue
            register=getattr(import_module(module_name),registration,None)
            if not callable(register):
                components[registration]='pending'
                continue
            if registration=='register_prototype_gm_api':
                register(app,store,game,preparation=getattr(app.state,'preparation',None))
            else:register(app,store,game)
            components[registration]='registered'
        app.state.prototype_components=components
        @app.get('/api/prototype/status')
        def prototype_status():
            return dict(experimental=True,offline_mock=offline_mock,components=components,
                        preserved_data_incident='open',live_ai_tested=False)
    from .upload_limit import UploadSizeMiddleware
    app.add_middleware(UploadSizeMiddleware)
    return app

# Imports without an explicitly selected profile must never open ROOT/data.
app = create_app() if os.environ.get('SOLO_TEST')!='1' and os.environ.get('SOLO_DATA_DIR') else None
