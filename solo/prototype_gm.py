"""Presentation and preparation adapters for the existing GM; no mechanical rules."""
import json
import hashlib
import re

from . import public_scene, scene_intents
from .narrative_grounding import CanonViolation, fallback, narrative_mode_of, render, verify, verify_live, sentences
from .prompts import NARRATOR_ROLE


def dialogue_memories(records, query=''):
    """Typed knowledge from an already ACL-scoped builder, never state audit rows.

    npc_state (goals, beliefs, etc.) describes storage transitions, not something
    an NPC said or knows about the player's topic. Do not make it quotable merely
    because its truth is fact. Keep original evidence metadata for verification.
    """
    terms = {w for w in re.findall(r'[^\W\d_]+', query.casefold()) if len(w) >= 3}
    def relevance(text):
        words = re.findall(r'[^\W\d_]+', text.casefold())
        return sum(any(word.startswith(term) or term.startswith(word) for word in words) for term in terms)
    selected = []
    for row in records:
        if row.get('truth') != 'fact' or row.get('kind') not in ('npc_knowledge', 'knowledge', 'fact'):
            continue
        # Only remove explicit authoring labels; all remaining claims are literal
        # source sentences. Never summarize JSON/state transitions into knowledge.
        content = re.sub(r'(?m)^\s*(?:Описание|Знание)\s*:\s*', '', row.get('content', ''))
        parts = sorted(sentences(content), key=relevance, reverse=True)
        if parts:
            selected.append(dict(row, content=' '.join(parts)))
    return sorted(selected, key=lambda row: relevance(sentences(row['content'])[0]), reverse=True)


async def present_intent(game, current, request_id, text, intent, context, *, utterance=None):
    """Narrate a public scene or one NPC's evidence. No state/HP/action mutation."""
    from .command_backend import command_backend
    utterance = utterance or text
    place = context['scene']
    people = place.get('npc', [])
    # A04/F07: в сцену игрока идут только открытые факты места. Страница книги
    # (source_text) и половина Мастера (private_facts) остаются в контракте, но в
    # пакет рассказчика не попадают: иначе «Осматриваюсь» пересказывает книгу —
    # заголовок эпизода, обзор приключения и планы ведущего.
    contract = place if place.get('public_scene') is not None else public_scene.scene_contract(place)
    scene_text = str(contract.get('public_scene') or '')
    confirmed = [fact for fact in place.get('facts', []) if not public_scene.is_service(fact)]
    target = intent.target.casefold().strip()
    selected = [n for n in people if target in (str(n.get('id', '')).casefold(), n['name'].casefold())] if target else people
    # A04/F08: реплика разбирается на части. Осмотр и вопрос о самой сцене — не
    # разговор, собеседник им не нужен; разговор — обращение к названному
    # человеку; вопрос Мастеру — ни то, ни другое. Одна часть не отменяет другие.
    plan = scene_intents.plan(utterance, people)
    # Названный собеседник — это разговор, даже если в реплике есть «осматриваюсь».
    # Осмотр перевешивает только тогда, когда человек не назван и не выбран: ровно
    # случай F08, где один стоящий рядом NPC делал из вопроса о сцене разговор.
    named = bool(target) and len(selected) == 1
    observing = intent.status == 'observe' or (bool(scene_intents.kinds(plan, 'observe')) and not named)
    conversation = intent.status == 'conversation' and not observing
    if conversation and len(selected) != 1:
        if not people:
            # Собеседника в сцене нет. Это не отказ хода: герой всё равно видит
            # место, и ответ на осмотр не отменяется пустым разговором.
            conversation, observing = False, True
        else:
            message = 'С кем вы хотите поговорить? ' + ', '.join(n['name'] for n in people)
            game.store.converse(current['id'], request_id, text, message, 'clarification',
                                dict(command_cycle=True, command_status='clarification', intent_text=text, expected_version=current['version']))
            return dict(status='clarification', command=None, events=[], state_version=current['version'],
                        snapshot=context['game_snapshot'], narrative=message)
    # The interpreter says 'observe'; the reply contract says 'observation'.
    # Passing the raw value through made every look-around answer 500.
    status = 'conversation' if conversation else 'observation'
    packet = dict(packet_version=2, place=place['name'], atmosphere=scene_text or str(place.get('description') or ''),
                  confirmed=confirmed, npc=[], memory=context['memory_context']['memories'],
                  # A look-around that changes nothing must not replay the scene.
                  observation=not conversation)
    if conversation:
        person = selected[0]
        packet['npc'] = [dict(name=person['name'], confirmed_knowledge=person.get('known', ''), id=person.get('id'))]
        packet['player_words'] = [dict(to=person['name'], words=utterance)]
        if person.get('id'):
            snapshot = command_backend(game.store, current).snapshot(current)
            own = game.compiler.engine_context(current['id'], npc_id=person['id'], query=utterance,
                                               current_snapshot=snapshot.model_dump(mode='json'))
            # NPC knowledge is scoped by the existing builder; other NPCs' memories never merge.
            packet['npc'][0]['memory'] = dialogue_memories(own['memories'], utterance)
            packet['memory'] = []
    live_mode = narrative_mode_of(current) == 'live'
    if live_mode:
        packet['player_action'] = text
        hero_obj = (current.get('state') or {}).get('hero') or {}
        packet['hero'] = {
            'name': str(hero_obj.get('name') or 'Герой'),
            'background': str(hero_obj.get('background') or '')[:4500],
        }
        prog_obj = (((current.get('state') or {}).get('nat20') or {}).get('definition') or {}).get('progression') or {}
        prog_mode = str(prog_obj.get('mode') or 'milestone')
        packet['progression'] = {'mode': prog_mode, 'note': str(prog_obj.get('note') or '')[:200]}
        try:
            hist = game.store.history(current['id'], limit=6)
            packet['recent_turns'] = [
                {
                    'player': str(ev.get('original') or '')[:220],
                    'master': str(ev.get('narrative') or '')[:500],
                }
                for ev in hist
                if (ev.get('original') or ev.get('narrative'))
            ]
            # Drop stale opening atmosphere once the story has moved forward (>=3 turns)
            # so an old tavern intro cannot override a new scene like a manor/ball.
            if len(packet['recent_turns']) >= 3:
                packet['atmosphere'] = ''
        except Exception:
            packet['recent_turns'] = []
        _dir_loc = str((((current.get('state') or {}).get('director') or {}).get('scene') or {}).get('location') or '').strip()
        if _dir_loc:
            packet['place'] = _dir_loc
        system = (
            'Ты живой, атмосферный Мастер одиночной настольной RPG (D&D 2024) на русском языке. '
            'Всегда отыгрывай конкретное действие игрока из player_action и двигай сцену вперёд. '
            'НИКОГДА не пересказывай и не повторяй вступительный текст из atmosphere или прошлые ходы из recent_turns. '
            'СТРОГАЯ НЕПРЕРЫВНОСТЬ СЦЕНЫ: реальное местоположение героя и присутствующие рядом NPC определяются в первую очередь последними ходами recent_turns, а НЕ устаревшими записями из memory или поля place. '
            'НИКОГДА не телепортируй старых NPC из прошлых локаций (например, хозяйку таверны) в новую локацию (особняк, улицу, зал бала) из-за совпадения слова («хозяйка» в особняке — это хозяйка особняка, а не трактирщица!). '
            'Если герой перешёл в новое место, обязательно добавь в конце ответа скрытый тег [[SET_SCENE:название новой локации|настроение|время суток|погода]]. '
            'Не выдумывай числа, монеты, броски кубиков, урон, хиты или действия за героя. proposals=[].'
        )
        if prog_mode == 'experience':
            system += '\nСистема развития кампании: опыт XP (D&D 5e). Не придумывай произвольные уровни — опыт начисляет движок.'
        else:
            system += '\nСистема развития кампании: сюжетные вехи (нарративный рост). Никогда не упоминай и не начисляй числовые очки XP; повышение уровня происходит сюжетно в конце важных глав и эпизодов.'
        if conversation:
            system += (
                '\nСейчас герой обращается к ' + selected[0]['name'] + '. '
                'Опиши реакцию в 1–2 предложениях (description) и дай живую реплику NPC в dialogue по его confirmed_knowledge и memory; '
                'если он не знает ответа — пусть честно скажет об этом.'
            )
        else:
            system += (
                '\nОпиши результат действия игрока (player_action) в 1–2 живых абзацах в поле description, '
                'оставляя dialogue=[]. Покажи, как меняется обстановка, что герой видит, слышит или находит по ходу своего действия, '
                'и закончи короткой зацепкой для следующего хода.'
            )
        from .master_behavior import build_master_directive
        m_dir = build_master_directive(current.get('master'))
        if m_dir:
            system += '\n\nНастройки поведения Мастера:\n' + m_dir
        from .director import build_director_prompt_block
        _dir_block = build_director_prompt_block(game.store, current, query=utterance)
        if _dir_block:
            system += '\n\n' + _dir_block
        bible = (current.get('state') or {}).get('campaign_bible')
        if isinstance(bible, dict) and bible:
            system += '\n\nСкрытый план кампании (ТОЛЬКО для Мастера, не спойлери игроку напрямую):\n' + json.dumps(bible, ensure_ascii=False)[:3200]
        c_assets = [a for a in ((current.get('state') or {}).get('campaign_assets') or []) if isinstance(a, dict) and a.get('id') and a.get('kind') != 'decor']
        if c_assets:
            a_lines = [f"- {a['id']}: {a.get('title') or 'Материал'} ({a.get('kind_label') or a.get('kind') or ''})" for a in c_assets[:14]]
            system += (
                '\n\nИллюстрации, портреты NPC и карты кампании (можно показать игроку в подходящий момент):\n'
                + '\n'.join(a_lines)
                + '\nЕсли в этой сцене герой впервые встречает этого NPC, видит эту локацию, карту или раздатку — добавь в самом конце ответа на отдельной строке маркер [[SHOW_ASSET:id]] (не более 1 маркера за ход; используй ТОЛЬКО id из списка выше).'
            )
    else:
        system = NARRATOR_ROLE + '\nТолько подтверждённая видимая сцена и знания выбранного NPC. Не меняй ресурсы, мир или действия героя. Не добавляй новые факты. proposals=[].'
        if conversation:
            system += ('\nСейчас герой говорит; собеседник — ' + selected[0]['name'] + '. description — одно предложение из atmosphere или confirmed слово в слово. '
                       'Реплика — строка из confirmed_knowledge (или memory) этого NPC слово в слово; ответа, которого нет в пакете, не существует.')
        else:
            system += '\nСейчас герой осматривается. Ответ — пересказ предложений из atmosphere и confirmed: одно-три предложения, теми же словами, без единого нового утверждения о мире, погоде, звуках или людях.'
    # One catch-all used to report a provider outage, a malformed reply and a
    # narrator inventing a fact as the same 'engine_fallback'. Those need
    # different answers: an outage is worth retrying, a rejected claim is not,
    # and a broken format is a bug in the transport. The reason is recorded
    # beside the policy so the diagnostics can tell them apart.
    reason = ''
    try:
        from .master_behavior import choose_narrator_route, is_refusal_text
        m_cfg = current.get('master') if isinstance(current.get('master'), dict) else {}
        route_pref = choose_narrator_route(m_cfg, text, scene_text) if live_mode else None
        extra_kw = {'force_narrator': route_pref} if route_pref else {}
        with game.model_scope(current['id'], request_id):
            try:
                async for _ in game.llm.narrate_scene(system, json.dumps(packet, ensure_ascii=False), narrative_format='structured', grounded=True, live_narrative=live_mode, **extra_kw):
                    pass
            except TypeError:
                async for _ in game.llm.narrate_scene(system, json.dumps(packet, ensure_ascii=False), narrative_format='structured', grounded=True, live_narrative=live_mode):
                    pass
            if live_mode and route_pref == 'primary' and str(m_cfg.get('model_routing') or 'hybrid') == 'hybrid':
                rendered_check = render(game.llm.last_narrative) if getattr(game.llm, 'last_narrative', None) else ''
                if is_refusal_text(rendered_check):
                    try:
                        async for _ in game.llm.narrate_scene(system, json.dumps(packet, ensure_ascii=False), narrative_format='structured', grounded=True, live_narrative=True, force_narrator='secondary'):
                            pass
                    except Exception:
                        pass
        _raw_last = game.llm.last_narrative
        _pre_dir_directives = None
        if live_mode and isinstance(_raw_last, dict) and isinstance(_raw_last.get('description'), str):
            from .director import extract_director_directives as _pre_extract
            _clean_desc, _pre_dir_directives = _pre_extract(_raw_last['description'])
            _raw_last = dict(_raw_last, description=_clean_desc)
        structure = (verify_live if live_mode else verify)(_raw_last, packet)
        policy = 'engine_fallback' if getattr(game.llm,'last_narrative_policy','').startswith('engine_') else 'engine_verified'
        if policy == 'engine_fallback':reason = 'provider'
    except CanonViolation:
        # The narrator said something the confirmed scene does not support.
        # Retrying the same request would only ask it again to invent.
        structure, policy, reason = fallback(packet), 'engine_rejected', 'rejected_claim'
    except (ConnectionError, TimeoutError, OSError) as error:
        structure, policy, reason = fallback(packet), 'engine_fallback', 'provider:' + type(error).__name__
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        # A malformed structured reply: a transport/format fault, not a claim.
        structure, policy, reason = fallback(packet), 'engine_fallback', 'format:' + type(error).__name__
    narrative = render(structure)
    # Sanitise where the text is born, before it is stored: this value becomes
    # record_scenario(), store.narrative() and the HTTP reply, and the renderer
    # below is not the only reader. The rules layer names counters such as
    # 'attacks_remaining: 0' that must never reach the table or the log.
    if not narrative.strip():
        # An empty narration would show the player a silent GM bubble while the
        # event still claims 'complete'. Say that nothing was produced instead.
        narrative = 'Мастер не смог описать сцену. Попробуйте иначе.'
    # player_text is a MODULE function (solo.game.player_text), not a method of
    # Game. An earlier getattr(game, ...) guard silently evaluated to False and
    # made this line a no-op, so narrator text kept leaking engine counters.
    from .game import player_text
    from .director import extract_director_directives, has_any_directives, apply_director_directives, director_public_snapshot
    narrative = player_text(narrative)
    narrative, _post_dir = extract_director_directives(narrative)
    _dir_directives = _pre_dir_directives if ('_pre_dir_directives' in locals() and _pre_dir_directives is not None) else _post_dir
    if not conversation:
        # A04/F07: служебные фразы книги не проходят в сцену даже тогда, когда
        # рассказчик повторил их из воспоминаний кампании, а не из пакета.
        narrative = public_scene.for_player(narrative, fallback=scene_text)
    # r397: in live narrative mode the GM handles dialogue naturally across dynamic/Director NPCs;
    # never append stale static-scene 'Не выполнено: ... — здесь не с кем говорить.' notices.
    unmet = [] if live_mode else scene_intents.unmet(plan, people, conversation=conversation)
    if unmet:
        # A04/F08: составная реплика. Выполненная часть остаётся, невыполненная
        # называется по-русски — вместо отказа всему ходу.
        narrative = narrative.rstrip() + '\n\n' + '\n'.join(unmet)
    latest = game.store.campaign(current['id'])
    if latest['version'] != current['version']:
        return dict(status='state_version_error', command=None, events=[], state_version=latest['version'],
                    snapshot=command_backend(game.store, latest).visible(command_backend(game.store, latest).snapshot(latest)),
                    narrative='Сцена изменилась. Повторите намерение в обновлённой сцене.')
    def record(state):
        if game.store.campaign(current['id'])['version'] != current['version']:
            raise ValueError('Сцена изменилась. Повторите намерение.')
        evidence = [dict(text=row['text'], known_by=['hero', selected[0]['name']],
                         source_ref='conversation:' + request_id, provenance='npc_statement', truth='statement',
                         scope='private', kind='conversation') for row in structure['dialogue']] if conversation else []
        # 'status' was never a local name here: the value lives on the intent.
        # The line had never run, so every observation of a scene answered 500.
        return [dict(type='scripted', kind=status, text=narrative, memory_evidence=evidence)]
    journal = game.store.record_scenario(current['id'], 'social-' + hashlib.sha256(request_id.encode()).hexdigest()[:32], text, record)
    game.store.narrative(journal['id'], narrative, 'complete', structure=structure)
    after = game.store.campaign(current['id'])
    # Already sanitised at birth (see 'narrative = player_text' above), so every
    # store on this path receives the same clean text.
    message = game.store.converse(current['id'], request_id, text, narrative, 'notice',
                                 dict(command_cycle=True, command_status=status, expected_version=after['version'], journal_id=journal['id']))
    # Use existing Memory.put/ACL and statement provenance, never world facts from prose.
    with game.store.connection(True) as db:
        latest = game.store.campaign(current['id'], db)
        if latest['version'] != after['version']:
            return dict(status='state_version_error', command=None, events=[], state_version=latest['version'],
                        snapshot=command_backend(game.store, latest).visible(command_backend(game.store, latest).snapshot(latest)),
                        narrative='Сцена изменилась. Повторите намерение в обновлённой сцене.')
        ids = game.store.memory.identities(current['id'], current['state'])
        recipients = [ids['hero']]
        if conversation and ids['npc'].get(selected[0]['name']):
            recipients.append(ids['npc'][selected[0]['name']])
        if conversation:
            game.store.memory.put(db, key='conversation:' + message['id'], campaign=current['id'], event=journal['id'],
                                  kind='conversation', provenance='player_statement', truth='statement', scope='private',
                                  location=ids['location'], text=utterance, importance=4, minutes=int(current['state'].get('elapsed_minutes', 0)),
                                  recipients=recipients, subjects=recipients, source_ref='conversations:' + message['id'])
    _dir_changes = []
    try:
        _dir_res = apply_director_directives(
            game.store, current['id'], _dir_directives,
            event_id=journal['id'], turn_num=int(after['version']),
            fallback_location=str((after.get('state') or {}).get('location') or ''),
            fallback_text=narrative,
        )
        _dir_changes = _dir_res.get('changes') or []
        # Auto image generation disabled (user-initiated only, ~7-15 RUB/image)
    except Exception:
        pass
    try:
        from .chronicler import schedule_ledger_update
        schedule_ledger_update(game, current['id'])
    except Exception:
        pass
    return dict(status=status, command=None, events=[], state_version=after['version'],
                snapshot=command_backend(game.store, after).visible(command_backend(game.store, after).snapshot(after)),
                narrative=narrative, narrative_policy=policy, narrative_reason=reason, journal_id=journal['id'],
                director_changes=_dir_changes, director=director_public_snapshot(game.store, current['id']))
