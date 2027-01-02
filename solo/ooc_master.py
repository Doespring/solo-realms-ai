"""OOC 'Мастер, ...' trigger: answers metagame/rules/inventory/settings questions without spoilers or spending a turn."""
from __future__ import annotations

import json
import re
from typing import Any

# Matches direct OOC addressing to the GM ("Мастер, ...", "Мастер: ...", "Эй, мастер ...", "OOC: ...")
# Carefully avoids in-world titles like "Мастер кузницы", "Мастер гильдии", "мастер клинка".
OOC_PREFIX_RE = re.compile(
    r'^\s*(?:'
    r'(?:эй|слушай|подожди|стой|извини),?\s+мастер(?:[\s,:!?—–-]+|$)'
    r'|мастер\s*[,:!?—–-]\s*'
    r'|мастер\s+(?!(?:кузниц|гильди|клинк|меча|орден|башн|церемон|дела|рук|своего)\w*)(?:подскажи|напомни|скажи|сколько|какой|какие|какая|какое|можно|объясни|покажи|проверь|расскажи|что\s+у\s+меня|где\s+мы|кто\s+так|помоги|а\s+|у\s+меня|как\s+работа)'
    r'|(?:ooc|ооц|метагейм|вне\s+роли)\s*[:,-]\s*'
    r')',
    re.I,
)


def match_ooc_master(text: str) -> str | None:
    """Return the cleaned question for the GM if the player explicitly addressed 'Мастер', else None."""
    s = str(text or '').strip()
    if not s or len(s) > 1000:
        return None
    if not OOC_PREFIX_RE.match(s):
        return None
    cleaned = OOC_PREFIX_RE.sub('', s, count=1).strip()
    return cleaned or s


def _strip_hidden_tags(text: str) -> str:
    try:
        from .director import strip_director_tags
        return strip_director_tags(text or '')
    except Exception:
        return re.sub(r'\[\[[A-Z_]+(?::[^\]]*)?\]\]', '', str(text or '')).strip()


def _collect_recent_public_story(current: dict[str, Any], store=None, limit: int = 8) -> list[dict[str, str]]:
    """Return strictly public, non-undone, non-OOC recent turns already seen by the player."""
    rows: list[dict[str, str]] = []
    cid = str(current.get('id') or '').strip()
    if store is not None and cid:
        try:
            with store.connection(False) as db:
                raw_rows = db.execute(
                    '''
                    SELECT e.narrative, e.results, a.original AS player_text
                    FROM events e
                    LEFT JOIN actions a ON a.id = e.action
                    WHERE e.campaign = ? AND COALESCE(e.undone, 0) = 0
                    ORDER BY e.seq DESC
                    LIMIT ?
                    ''',
                    (cid, limit * 3),
                ).fetchall()
            for r in raw_rows:
                try:
                    res_list = json.loads(r['results'] or '[]')
                except Exception:
                    res_list = []
                if isinstance(res_list, list) and any(isinstance(x, dict) and x.get('ooc') for x in res_list):
                    continue
                narr = _strip_hidden_tags(str(r['narrative'] or '')).strip()
                ptxt = str(r['player_text'] or '').strip()
                if not narr and not ptxt:
                    continue
                rows.append({'player': ptxt[:260], 'gm': narr})
                if len(rows) >= limit:
                    break
            rows.reverse()
        except Exception:
            rows = []

    if not rows:
        for h in (current.get('history') or []):
            if not isinstance(h, dict) or h.get('undone'):
                continue
            res_list = h.get('results') or []
            if isinstance(res_list, list) and any(isinstance(x, dict) and x.get('ooc') for x in res_list):
                continue
            narr = _strip_hidden_tags(str(h.get('narrative') or '')).strip()
            ptxt = str(h.get('action_text') or h.get('original') or h.get('prompt') or '').strip()
            if narr or ptxt:
                rows.append({'player': ptxt[:260], 'gm': narr})
        rows = rows[-limit:]

    # Keep fuller narrative for the 3 most recent scenes, concise for earlier ones
    total = len(rows)
    out: list[dict[str, str]] = []
    for idx, item in enumerate(rows):
        cap = 1200 if (total - idx) <= 3 else 650
        gm_text = item['gm']
        if len(gm_text) > cap:
            gm_text = gm_text[:cap].rstrip() + '…'
        entry: dict[str, str] = {}
        if item['player']:
            entry['player'] = item['player']
        if gm_text:
            entry['gm'] = gm_text
        if entry:
            out.append(entry)
    return out


def build_safe_ooc_context(current: dict[str, Any], store=None, *, query: str = '') -> dict[str, Any]:
    """Collect strictly public, spoiler-free campaign facts for OOC answers."""
    st = current.get('state') or {}
    hero = st.get('hero') or {}
    nat = st.get('nat20') or {}
    defn = nat.get('definition') or {}
    build = defn.get('build') or {}

    # Collect inventory items from all active sources (v2 inventory + economy + build equipment)
    items: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for src in (
        (st.get('inventory') or {}).get('items') or [],
        ((st.get('economy') or {}).get('items') or []),
    ):
        for it in src:
            if not isinstance(it, dict):
                continue
            if it.get('owner') and it.get('owner') != 'hero':
                continue
            name = str(it.get('name') or it.get('catalog') or it.get('slug') or it.get('id') or '').strip()
            if not name:
                continue
            qty = int(it.get('qty') or it.get('quantity') or 1)
            items.append(dict(name=name, qty=qty, slot=it.get('slot') or ''))
            seen_names.add(name.lower())

    for eq in (build.get('equipment') or []):
        eq_s = str(eq or '').strip()
        if eq_s and eq_s.lower() not in seen_names:
            items.append(dict(name=eq_s, qty=1, slot='equipment'))
            seen_names.add(eq_s.lower())

    # Public location info only (NO private_facts, NO source_text!)
    loc_name = str(st.get('location') or '')
    loc_obj = next((p for p in (st.get('locations') or []) if p.get('name') == loc_name), {}) or {}
    from .scene_journal import _npc_introduced
    _vis_parts = [str(loc_obj.get('public_scene') or loc_obj.get('description') or '')]
    for _h in (current.get('history') or []):
        if isinstance(_h, dict) and not _h.get('undone') and _h.get('narrative'):
            _vis_parts.append(str(_h['narrative']))
    _vis_blob = '\n'.join(_vis_parts).lower()
    public_npcs = [
        str(n.get('name'))
        for n in (loc_obj.get('npc') or [])
        if isinstance(n, dict) and n.get('present', True) and n.get('name')
        and (bool(n.get('met', False)) or _npc_introduced(str(n.get('name')), _vis_blob))
    ]
    public_facts = [str(f) for f in (loc_obj.get('facts') or [])[:12] if f]

    # Combat summary (visible state only)
    combat = nat.get('combat') or {}
    view = combat.get('view') or {}
    combat_info: dict[str, Any] = {'active': False}
    if view and not view.get('ended'):
        init = view.get('initiative') or []
        idx = int(view.get('current_turn_index') or 0)
        turn_actor = init[idx].get('entity_id') if 0 <= idx < len(init) else None
        combat_info = {
            'active': True,
            'round': view.get('round_number') or 1,
            'current_turn': turn_actor,
            'actors': [
                {'id': a.get('entity_id'), 'name': a.get('name'), 'hp': (view.get('tracked_hp') or {}).get(a.get('entity_id'), a.get('hp_current'))}
                for a in init if isinstance(a, dict)
            ],
        }

    master_cfg = current.get('master') if isinstance(current.get('master'), dict) else {}
    prog = defn.get('progression') or {}

    # Public recent turns & already-introduced Director NPCs (strictly NO campaign_bible / NO private_facts)
    recent_story = _collect_recent_public_story(current, store=store, limit=8)
    recalled_history: list[dict[str, Any]] = []
    recalled_memories: list[str] = []
    if store and current.get('id') and query:
        try:
            from .director import search_campaign_history, retrieve_director_memories
            recalled_history = search_campaign_history(store, str(current['id']), query, limit=6, exclude_last_n=0)
            recalled_memories = retrieve_director_memories(store, str(current['id']), query=query, limit=6)
        except Exception:
            pass
    director = st.get('director') if isinstance(st.get('director'), dict) else {}
    dir_scene = director.get('scene') if isinstance(director.get('scene'), dict) else {}
    known_npcs: list[dict[str, Any]] = []
    seen_npc_keys: set[str] = set()
    for _k, _n in ((director.get('npcs') or {}).items() if isinstance(director.get('npcs'), dict) else []):
        if not isinstance(_n, dict) or not _n.get('name'):
            continue
        nm = str(_n.get('name')).strip()
        seen_npc_keys.add(nm.lower())
        known_npcs.append({
            'name': nm,
            'role': str(_n.get('role') or '')[:220],
            'location': str(_n.get('location') or ''),
            'status': str(_n.get('status') or 'жив'),
            'relation': _n.get('relation', 0),
            'last_reason': str(_n.get('last_reason') or '')[:160],
            'facts': [str(f)[:160] for f in (_n.get('facts') or [])[:6] if f],
        })
    for nm in public_npcs:
        if nm.lower() not in seen_npc_keys:
            known_npcs.append({'name': nm, 'location': loc_name})

    state_facts = [str(f)[:200] for f in (st.get('facts') or [])[:12] if f]
    all_public_facts = list(dict.fromkeys(public_facts + state_facts))[:15]

    active_quests = []
    for _qk, _q in ((director.get('quests') or {}).items() if isinstance(director.get('quests'), dict) else []):
        if isinstance(_q, dict) and _q.get('title'):
            active_quests.append({'title': str(_q.get('title')), 'status': str(_q.get('status') or 'active'), 'note': str(_q.get('note') or '')[:180]})

    player_notes_txt = ''
    cid = str(current.get('id') or '').strip()
    if store is not None and cid:
        try:
            with store.connection(False) as db:
                pn = db.execute('SELECT text FROM player_notes WHERE campaign=?', (cid,)).fetchone()
                if pn and pn['text']:
                    player_notes_txt = str(pn['text']).strip()[:600]
        except Exception:
            player_notes_txt = ''

    hero_bg = str(hero.get('background') or '').strip()[:900]

    skill_bonuses: dict[str, str] = {}
    try:
        from .skill_checks import hero_skill_modifier
        for slug, ru, ab in (
            ('persuasion', 'Убеждение', 'charisma'),
            ('deception', 'Обман', 'charisma'),
            ('intimidation', 'Запугивание', 'charisma'),
            ('performance', 'Выступление', 'charisma'),
            ('insight', 'Проницательность', 'wisdom'),
            ('perception', 'Внимательность', 'wisdom'),
            ('stealth', 'Скрытность', 'dexterity'),
            ('investigation', 'Расследование', 'intelligence'),
        ):
            mod = hero_skill_modifier(current, slug, ab)
            skill_bonuses[ru] = f'{mod:+d}'
    except Exception:
        skill_bonuses = {}

    return {
        'hero': {
            'name': hero.get('name') or 'Герой',
            'species': hero.get('species') or hero.get('race') or build.get('species_slug') or '',
            'class': hero.get('class_name') or hero.get('klass') or build.get('class_slug') or '',
            'level': hero.get('level') or build.get('level') or 1,
            'hp': hero.get('hp'),
            'max_hp': hero.get('max_hp'),
            'ac': hero.get('ac'),
            'gold_gp': hero.get('gold_gp', 0),
            'xp': hero.get('xp', 0),
            'progression': prog.get('mode') or prog.get('model') or 'milestone',
            'abilities': hero.get('abilities') or build.get('ability_scores') or {},
            'skills': hero.get('skills') or build.get('skills') or [],
            'skill_bonuses': skill_bonuses,
            'attack_weapon': defn.get('attack_weapon') or '',
            'backstory': hero_bg,
        },
        'hero_inventory_items': items,
        'inventory_items': items,
        'location': {
            'name': loc_name or str(dir_scene.get('location') or ''),
            'time_of_day': str(dir_scene.get('time_of_day') or ''),
            'weather': str(dir_scene.get('weather') or ''),
            'public_scene': str(loc_obj.get('public_scene') or loc_obj.get('description') or '')[:600],
            'visible_npcs': [n['name'] for n in known_npcs] or public_npcs,
            'known_facts': all_public_facts,
        },
        'known_npcs': known_npcs,
        'active_quests': active_quests,
        'player_notes': player_notes_txt,
        'story_ledger': __import__('solo.chronicler', fromlist=['format_story_ledger_text']).format_story_ledger_text(st, max_chars=2800),
        'recent_story': recent_story,
        'recalled_history': recalled_history,
        'recalled_memories': recalled_memories,
        'combat': combat_info,
        'gm_settings': {
            'tone': master_cfg.get('tone', 'classic'),
            'focus': master_cfg.get('focus', 'balanced'),
            'model_routing': master_cfg.get('model_routing', 'hybrid'),
            'lethal_risk': bool(master_cfg.get('declared_lethal_risk')),
            'hide_mechanics': bool(master_cfg.get('hide_mechanics')),
        },
    }


async def answer_ooc_master(game, current: dict[str, Any], raw_text: str) -> str:
    ctx = build_safe_ooc_context(current, store=getattr(game, 'store', None), query=raw_text)
    hero_name = str((ctx.get('hero') or {}).get('name') or 'Герой')
    # r368-actionable-ooc-prompt
    system = (
        'Ты живой, внимательный и практичный Ведущий (Мастер D&D 2024), отвечающий игроку ВНЕ РОЛИ (OOC) по прямому обращению «Мастер». '
        'Отвечай по-человечески, конкретно и с полной опорой на ТЕКУЩУЮ сцену — без сухих учебниковых отписок! '
        'Правила под тип обращения:\n'
        '1) Короткое пожелание по стилю («перейди на ты», «пиши короче») — подтверди в 1 предложении без лишних сводок.\n'
        '2) Вопрос о предметах/инвентаре («что у меня в рюкзаке?») — перечисли только hero_inventory_items.\n'
        f'3) ВАЖНО: hero_inventory_items — это ТОЛЬКО вещи героя ({hero_name}). НИКОГДА не приписывай их другим персонажам! '
        'Если игрок спрашивает о прошлых событиях, заданиях, NPC или деньгах («какое задание дал Ноль?», «помнишь 50 монет?», «что я знаю о <имя>?») — ОБЯЗАТЕЛЬНО проверь story_ledger (полную хронику всей кампании с 1-го хода!), recalled_history и recalled_memories (архив прошлых ходов всей кампании!), а также recent_story, known_npcs, active_quests, player_notes и hero.backstory. НИКОГДА не говори «такого не было», если это есть в recalled_history или recalled_memories!\n'
        '4) Просьба о помощи, разборе сцены или намерение («что она от меня хочет?», «что мне делать?», «помоги», «я хочу соблазнить/убедить/обмануть её»):\n'
        '   — Сначала в 1–2 предложениях точно привяжись к текущей сцене из recent_story и known_npcs (кто перед героем, какое у неё сейчас настроение/relation, на какой реплике остановился диалог).\n'
        '   — Назови реальный навык и бонус героя из hero.skill_bonuses (например: Убеждение +3, Проницательность +2), чтобы игрок понимал свои шансы.\n'
        '   — Предложи 2–3 конкретных, применимых прямо сейчас варианта хода (с примерами коротких фраз/действий под характер этой собеседницы) и напомни, что для совершения хода достаточно написать действие в чат без слова «Мастер».\n'
        '5) ЗАПРЕЩЕНО раскрывать спойлеры, нераскрытые тайны, будущие главы или выдумывать предметы вне hero_inventory_items. Не проигрывай сам ход за игрока.'
    )
    user_msg = (
        f'Обращение игрока к Мастеру (вне роли): {raw_text}\n\n'
        f'Открытые факты кампании и последние сцены (JSON):\n{json.dumps(ctx, ensure_ascii=False)}'
    )
    try:
        if hasattr(game.llm, 'stream'):
            chunks = [
                c if isinstance(c, str) else str(c.get('text', '') if isinstance(c, dict) else c)
                async for c in game.llm.stream(system, user_msg, mode='narrator', max_tokens=480, temperature=0.35, force_narrator='primary')
            ]
            out = ''.join(chunks).strip()
            if out:
                return out
    except Exception:
        pass
    inv_cnt = len(ctx['inventory_items'])
    return f"[Вне роли] Герой: {ctx['hero']['name']}, HP {ctx['hero']['hp']}/{ctx['hero']['max_hp']}, КД {ctx['hero']['ac']}, предметов в инвентаре: {inv_cnt}."


_STYLE_PREF_PATTERNS = [
    (re.compile(r'(?:давай|перейд[иё]м|обращайся|говори|пиши)\s+(?:ко\s+мне\s+)?на\s+[«"]?ты[»"]?', re.I), 'Обращайся к игроку на «ты».'),
    (re.compile(r'(?:давай|перейд[иё]м|обращайся|говори|пиши)\s+(?:ко\s+мне\s+)?на\s+[«"]?вы[»"]?', re.I), 'Обращайся к игроку на «вы».'),
    (re.compile(r'(?:пиши|отвечай)\s+(?:чуть\s+|немного\s+)?короч', re.I), 'Пиши более кратко и лаконично.'),
    (re.compile(r'(?:пиши|отвечай)\s+(?:чуть\s+|немного\s+)?подробн', re.I), 'Пиши более подробно и атмосферно.'),
    (re.compile(r'больше\s+диалог', re.I), 'Добавляй больше живых диалогов с NPC.'),
    (re.compile(r'меньше\s+(?:воды|описан)', re.I), 'Избегай лишних длинных описаний, держи динамичный темп.'),
]


def extract_style_preference(text: str) -> str | None:
    """Detect a persistent GM style/addressing request inside an OOC message."""
    s = str(text or '').strip()
    if not s:
        return None
    for pat, canonical in _STYLE_PREF_PATTERNS:
        if pat.search(s):
            return canonical
    m_call = re.search(r'(?:называй|зови)\s+меня\s+[«"]?([А-ЯЁA-Zа-яёa-z0-9\s-]{2,32})[»"]?', s, re.I)
    if m_call:
        who = m_call.group(1).strip(' .,!?')
        if who:
            return f'Называй героя/игрока: {who}.'
    return None


def persist_style_preference(store, campaign_id: str, pref: str) -> bool:
    """Append a remembered style preference into campaign's master.instructions."""
    if not pref:
        return False
    from .storage import dump
    with store.connection(True) as db:
        row = db.execute('SELECT master FROM campaigns WHERE id=?', (campaign_id,)).fetchone()
        if not row:
            return False
        m = json.loads(row['master'] or '{}')
        if not isinstance(m, dict):
            m = {}
        cur = str(m.get('instructions') or '').strip()
        # Avoid duplicates and replace conflicting ты/вы
        lines = [ln.strip() for ln in cur.splitlines() if ln.strip()]
        if 'на «ты»' in pref:
            lines = [ln for ln in lines if 'на «вы»' not in ln]
        elif 'на «вы»' in pref:
            lines = [ln for ln in lines if 'на «ты»' not in ln]
        if pref in lines:
            return False
        lines.append(pref)
        merged = '\n'.join(lines)[-600:]
        m['instructions'] = merged
        db.execute('UPDATE campaigns SET master=? WHERE id=?', (dump(m), campaign_id))
    return True
