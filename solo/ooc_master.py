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


def build_safe_ooc_context(current: dict[str, Any]) -> dict[str, Any]:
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
            'attack_weapon': defn.get('attack_weapon') or '',
        },
        'inventory_items': items,
        'location': {
            'name': loc_name,
            'public_scene': str(loc_obj.get('public_scene') or loc_obj.get('description') or '')[:600],
            'visible_npcs': public_npcs,
            'known_facts': public_facts,
        },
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
    ctx = build_safe_ooc_context(current)
    system = (
        'Ты лаконичный Ведущий (Мастер D&D 2024), отвечающий игроку ВНЕ РОЛИ (OOC) по прямому обращению «Мастер». '
        'ГЛАВНОЕ ПРАВИЛО: отвечай СТРОГО на конкретный вопрос или просьбу игрока — кратко, в 1–3 предложениях. '
        'КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО пересказывать сводку по герою, перечислять HP, КД, характеристики, инвентарь, локацию, NPC или настройки, '
        'если игрок ПРЯМО об этом не спросил! Если игрок просто попросил перейти на «ты» или дал короткое пожелание — коротко подтверди это в 1 предложении и ничего лишнего не добавляй. '
        'Используй JSON-контекст ниже ТОЛЬКО когда вопрос игрока касается конкретных чисел, предметов, правил или открытой сцены. '
        'ЗАПРЕЩЕНО раскрывать спойлеры, тайны, будущие события или выдумывать предметы вне inventory_items. '
        'Не двигай сюжет и не описывай действия героя.'
    )
    user_msg = (
        f'Вопрос игрока Мастеру (вне роли): {raw_text}\n\n'
        f'Открытые факты кампании (JSON):\n{json.dumps(ctx, ensure_ascii=False)}'
    )
    try:
        if hasattr(game.llm, 'stream'):
            chunks = [
                c if isinstance(c, str) else str(c.get('text', '') if isinstance(c, dict) else c)
                async for c in game.llm.stream(system, user_msg, mode='narrator', max_tokens=220, temperature=0.3, force_narrator='primary')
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
