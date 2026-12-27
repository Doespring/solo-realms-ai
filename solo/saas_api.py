"""HTTP routes, public landing (/welcome), CSP-safe shareable chronicle (/share/{token}),
BYOK ContextVar injection, and comprehensive IDOR/admin isolation middleware (r361).
"""
from __future__ import annotations

import html
import os
import re
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .saas import (
    BYOK_OVERRIDE,
    admin_overview,
    admin_update_user_quota,
    bind_asset_owner,
    check_asset_access,
    check_campaign_access,
    create_invite,
    create_shared_chronicle,
    delete_invite,
    delete_user_byok,
    ensure_saas_schema,
    get_saas_settings,
    get_shared_chronicle,
    get_user_byok_decrypted,
    get_user_byok_masked,
    get_user_quota_summary,
    is_admin_user,
    list_shared_chronicles,
    probe_byok_key,
    revoke_shared_chronicle,
    save_user_byok,
    update_saas_settings,
)
from .srd_adventures import launch_adventure, list_adventures


def _req_user(request: Request) -> dict | None:
    return getattr(request.state, 'user', None)


def _render_landing_html() -> str:
    esc = html.escape
    cards = []
    for adv in list_adventures():
        cards.append(
            f'<article class="adv-card">'
            f'<div class="adv-tag">{esc(adv["tagline"])}</div>'
            f'<h3>{esc(adv["title"])}</h3>'
            f'<p>{esc(adv["summary"])}</p>'
            f'<div class="adv-meta">{esc(adv["duration"])} · {esc(adv["license"])}</div>'
            f'</article>'
        )
    return f"""<!doctype html>
<html lang="ru" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Solo Realms AI — Одиночная настольная RPG с живым Мастером</title>
  <link rel="stylesheet" href="/static/v2/app.css?v=r361" />
  <link rel="stylesheet" href="/static/v2/saas.css?v=r361" />
</head>
<body class="landing-body">
  <main class="landing-wrap">
    <header class="landing-hero">
      <div class="landing-eyebrow">Solo Realms AI · SRD 5.2 (CC-BY-4.0)</div>
      <h1 class="font-book">Одиночная D&amp;D, где Мастер помнит каждый ваш выбор</h1>
      <p class="landing-lead">
        Тактическая сетка 16×12, честные 3D-броски d20, живой граф NPC и квестов, процедурный
        эмбиент сцены, пересказ «В предыдущей серии…» и экспорт иллюстрированной Книги Хроники.
      </p>
      <div class="landing-cta-row">
        <a href="/auth/login" class="btn-primary landing-cta">Войти в игру</a>
        <a href="/auth/setup" class="btn-secondary landing-cta">Начать по инвайту</a>
      </div>
    </header>

    <section class="landing-sec">
      <h2 class="font-book">Старт в 1 клик — без загрузки PDF</h2>
      <div class="landing-grid">{''.join(cards)}</div>
    </section>

    <section class="landing-sec landing-features">
      <div class="lf-item"><strong>Честный движок Nat20</strong><span>Кубики, HP, КД, ячейки и слоты считает движок, а не галлюцинации модели.</span></div>
      <div class="lf-item"><strong>Живой Режиссёр</strong><span>Смена локаций, портреты NPC, отношения, квесты, авто-вехи и память FTS5.</span></div>
      <div class="lf-item"><strong>Атмосфера стола</strong><span>Процедурный Web Audio эмбиент (камин, дождь, лес, подземелье, бой) и тёмная/светлая темы.</span></div>
      <div class="lf-item"><strong>Своя книга или BYOK</strong><span>Загружайте собственные приключения PDF и подключайте личный API-ключ без лимитов.</span></div>
    </section>

    <footer class="landing-foot">Solo Realms AI · Прозрачная приватность · Каждая кампания изолирована по аккаунту</footer>
  </main>
</body>
</html>"""


def _campaign_for_action(store, action_id: str) -> str | None:
    try:
        return str(store.action(action_id)['campaign'])
    except Exception:
        return None


def _campaign_for_event(store, event_id: str) -> str | None:
    try:
        return str(store.event(event_id)['campaign'])
    except Exception:
        return None


def _campaign_for_gm(store, msg_id: str) -> str | None:
    try:
        with store.connection(False) as db:
            row = db.execute('SELECT campaign FROM gm_messages WHERE id=?', (msg_id,)).fetchone()
            return str(row['campaign']) if row else None
    except Exception:
        return None


def register_saas_api(app, store, *, auth_enabled: bool = False) -> None:
    """Install additive schema, BYOK request context, full IDOR/admin isolation, and SaaS routes."""
    ensure_saas_schema(store)

    def _guard_enabled() -> bool:
        return bool(auth_enabled or getattr(app.state, 'web_auth_enabled', False))

    def _require_user(request: Request) -> dict:
        u = _req_user(request)
        if u is None:
            raise HTTPException(401, {'code': 'auth_required', 'message': 'Требуется вход в Solo Realms AI.'})
        return u

    def _require_admin(request: Request) -> dict:
        u = _require_user(request)
        if not is_admin_user(store, u):
            raise HTTPException(403, {'code': 'admin_required', 'message': 'Доступ только для администратора.'})
        return u

    def _forbid(msg: str) -> JSONResponse:
        return JSONResponse({'detail': {'code': 'forbidden', 'message': msg}}, status_code=403)

    @app.middleware('http')
    async def saas_isolation_guard(request: Request, call_next):
        byok_tok = None
        user = _req_user(request)
        if user is not None:
            byok = get_user_byok_decrypted(store, int(user['id']))
            if byok is not None:
                byok_tok = BYOK_OVERRIDE.set(byok)
        try:
            if _guard_enabled() and user is not None:
                path = request.url.path
                admin = is_admin_user(store, user)

                # 1. Global AI keys/profiles/costs/budgets -> admin-only
                if path.startswith('/api/ai/') and path not in ('/api/ai/groq-preset', '/api/ai/routerai-preset'):
                    if not admin:
                        return _forbid('Настройки серверного ИИ доступны только администратору. Вы можете указать личный ключ (BYOK) в разделе «Аккаунт».')

                # 2. Global Master profiles mutations -> admin-only
                if path.startswith('/api/master/profiles') and request.method in ('POST', 'PUT', 'DELETE'):
                    if not admin:
                        return _forbid('Изменение глобальных профилей Мастера доступно только администратору.')

                # 3. Campaign-scoped routes
                m_camp = re.match(r'^/api/campaigns/([^/]+)(?:/|$)', path)
                if m_camp and not check_campaign_access(store, m_camp.group(1), user, require_owner=True):
                    return _forbid('Нет доступа к чужой кампании.')

                # 4. Action / Event / GM message IDOR protection
                m_act = re.match(r'^/api/actions/([^/]+)(?:/|$)', path)
                if m_act:
                    cid = _campaign_for_action(store, m_act.group(1))
                    if cid and not check_campaign_access(store, cid, user, require_owner=True):
                        return _forbid('Нет доступа к чужому действию.')

                m_ev = re.match(r'^/api/events/([^/]+)(?:/|$)', path)
                if m_ev:
                    cid = _campaign_for_event(store, m_ev.group(1))
                    if cid and not check_campaign_access(store, cid, user, require_owner=True):
                        return _forbid('Нет доступа к чужому событию.')

                m_gm = re.match(r'^/api/gm/([^/]+)(?:/|$)', path)
                if m_gm:
                    cid = _campaign_for_gm(store, m_gm.group(1))
                    if cid and not check_campaign_access(store, cid, user, require_owner=True):
                        return _forbid('Нет доступа к чужому диалогу с Мастером.')

                # 5. Assets media IDOR protection
                m_media = re.match(r'^/api/assets-media/([^/]+)/', path)
                if m_media and not check_asset_access(store, m_media.group(1), user, require_owner=True):
                    return _forbid('Нет доступа к чужим материалам.')

                # 6. World-builder draft assets: auto-claim brand-new draft IDs on first GET/POST, block foreign owners
                m_wb = re.match(r'^/api/world-builder/([^/]+)(?:/|$)', path)
                if m_wb:
                    oid = m_wb.group(1)
                    if not check_asset_access(store, oid, user, require_owner=True):
                        # Only claim if completely unclaimed (not a campaign and not owned by anyone else)
                        with store.connection(False) as db:
                            is_camp = db.execute('SELECT 1 FROM campaigns WHERE id=?', (oid,)).fetchone()
                            is_owned = db.execute('SELECT 1 FROM asset_owners WHERE owner_id=?', (oid,)).fetchone()
                        if not is_camp and not is_owned:
                            bind_asset_owner(store, oid, int(user['id']))
                        else:
                            return _forbid('Нет доступа к чужому черновику мира.')

            return await call_next(request)
        finally:
            if byok_tok is not None:
                BYOK_OVERRIDE.reset(byok_tok)

    @app.get('/welcome', response_class=HTMLResponse)
    def public_landing():
        return HTMLResponse(_render_landing_html())

    @app.get('/share/{token}', response_class=HTMLResponse)
    def public_shared_chronicle(token: str):
        row = get_shared_chronicle(store, token)
        if not row:
            return HTMLResponse(
                '<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>Ссылка недоступна</title>'
                '<link rel="stylesheet" href="/static/v2/chronicle-share.css?v=r361" /></head>'
                '<body><div class="wrap"><h1>Хроника не найдена или отозвана</h1><p><a href="/welcome">На главную Solo Realms AI</a></p></div></body></html>',
                status_code=404,
            )
        return HTMLResponse(
            str(row['html_snapshot']),
            headers={'X-Content-Type-Options': 'nosniff'},
        )

    @app.get('/api/saas/me')
    def saas_me(request: Request):
        user = _req_user(request)
        if user is None:
            if not _guard_enabled():
                return {
                    'auth_enabled': False,
                    'user': {'id': 1, 'name': 'Владелец', 'email': 'local'},
                    'quota': get_user_quota_summary(store, 1),
                    'registration': get_saas_settings(store),
                }
            raise HTTPException(401, {'code': 'auth_required', 'message': 'Требуется вход.'})
        return {
            'auth_enabled': True,
            'user': user,
            'quota': get_user_quota_summary(store, int(user['id'])),
            'registration': get_saas_settings(store),
        }

    @app.post('/api/saas/byok')
    async def saas_byok_save(request: Request, body: dict):
        uid = int(_req_user(request)['id']) if _req_user(request) else (1 if not _guard_enabled() else _require_user(request)['id'])
        b = body if isinstance(body, dict) else {}
        raw_key = str(b.get('api_key') or '').strip()
        base_url = str(b.get('base_url') or 'https://routerai.ru/api/v1').strip().rstrip('/')
        try:
            if not os.environ.get('SOLO_TEST'):
                await probe_byok_key(base_url, raw_key)
            return save_user_byok(store, uid, api_key=raw_key, base_url=base_url, verified=not bool(os.environ.get('SOLO_TEST')))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete('/api/saas/byok')
    def saas_byok_delete(request: Request):
        uid = int(_req_user(request)['id']) if _req_user(request) else (1 if not _guard_enabled() else _require_user(request)['id'])
        return {'deleted': delete_user_byok(store, uid), 'byok': get_user_byok_masked(store, uid)}

    @app.get('/api/adventures')
    def api_list_adventures():
        return {'adventures': list_adventures()}

    @app.post('/api/adventures/{slug}/launch')
    def api_launch_adventure(request: Request, slug: str, body: dict):
        user = _req_user(request)
        if _guard_enabled() and user is None:
            raise HTTPException(401, {'code': 'auth_required', 'message': 'Войдите, чтобы начать приключение.'})
        uid = int(user['id']) if user else 1
        b = body if isinstance(body, dict) else {}
        try:
            return launch_adventure(
                store,
                slug,
                user_id=uid,
                hero_name=str(b.get('hero_name') or ''),
                pregen_id=str(b.get('pregen_id') or ''),
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get('/api/campaigns/{campaign}/shares')
    def api_list_shares(request: Request, campaign: str):
        return {'shares': list_shared_chronicles(store, campaign)}

    @app.post('/api/campaigns/{campaign}/share')
    def api_create_share(request: Request, campaign: str):
        from .chronicle_export import build_chronicle_data, render_chronicle_html
        user = _req_user(request)
        uid = int(user['id']) if user else 1
        try:
            data = build_chronicle_data(store, campaign)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        # standalone=False links external /static/v2/chronicle-share.css (100% CSP style-src 'self' compliant!)
        doc_html = render_chronicle_html(data, store, campaign, standalone=False)
        return create_shared_chronicle(store, campaign, uid, data['title'], doc_html)

    @app.delete('/api/campaigns/{campaign}/share/{token}')
    def api_revoke_share(campaign: str, token: str):
        return {'revoked': revoke_shared_chronicle(store, campaign, token)}

    @app.get('/api/admin/overview')
    def api_admin_overview(request: Request):
        if _guard_enabled():
            _require_admin(request)
        return admin_overview(store, getattr(app.state, 'auth_store', None))

    @app.post('/api/admin/settings')
    def api_admin_settings(request: Request, body: dict):
        if _guard_enabled():
            _require_admin(request)
        return update_saas_settings(store, body if isinstance(body, dict) else {})

    @app.post('/api/admin/users/{uid}/quota')
    def api_admin_user_quota(request: Request, uid: int, body: dict):
        if _guard_enabled():
            _require_admin(request)
        return admin_update_user_quota(store, uid, body if isinstance(body, dict) else {})

    @app.post('/api/admin/invites')
    def api_admin_create_invite(request: Request, body: dict):
        if _guard_enabled():
            u = _require_admin(request)
            by = int(u['id'])
        else:
            by = 1
        b = body if isinstance(body, dict) else {}
        return create_invite(store, max_uses=int(b.get('max_uses') or 1), note=str(b.get('note') or ''), created_by=by)

    @app.delete('/api/admin/invites/{code}')
    def api_admin_delete_invite(request: Request, code: str):
        if _guard_enabled():
            _require_admin(request)
        return {'deleted': delete_invite(store, code)}
