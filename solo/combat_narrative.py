"""Narrative-to-Nat20 combat bridge: 16x12 tactical grid, roll/damage extraction, and live GM combat narration."""
from __future__ import annotations

import re
import time
from typing import Any

MONSTER_STEMS: list[tuple[str, str, str, int]] = [
    (r'кобольд', 'kobold-warrior', 'Кобольд-воин', 25),
    (r'культист', 'cultist', 'Культист', 25),
    (r'фанатик', 'cultist-fanatic', 'Фанатик культа', 450),
    (r'гоблин', 'goblin-warrior', 'Гоблин-воин', 50),
    (r'бандит|разбойник|грабител|головорез|мародёр|мародер', 'bandit', 'Разбойник', 25),
    (r'волк|пёс|пес|собак', 'wolf', 'Волк', 50),
    (r'скелет', 'skeleton', 'Скелет', 50),
    (r'зомби|мертвец', 'zombie', 'Зомби', 50),
    (r'упыр|гул', 'ghoul', 'Упырь', 200),
    (r'страж|охранник|солдат|наёмник|наемник', 'guard', 'Стражник', 25),
    (r'паук', 'giant-wolf-spider', 'Гигантский паук', 50),
    (r'крыс', 'giant-rat', 'Гигантская крыса', 25),
    (r'медвед', 'black-bear', 'Чёрный медведь', 100),
    (r'багбир|хобгоблин', 'bugbear-stalker', 'Багбир', 200),
    (r'огр', 'ogre', 'Огр', 450),
    (r'дракон|драконид', 'kobold-warrior', 'Драконий прислужник', 25),
]

COMBAT_TRIGGER_RE = re.compile(
    r'(?:^|\b)('
    r'атаку[юей]|напада[юей]|бью|ударя[юей]|рубл[юи]|кол[юе]|стреля[юей]|выстрел|'
    r'вступа[юей]\s+в\s+бой|начина[юей]\s+бой|начать\s+бой|в\s+бой|'
    r'бросаюсь\s+на|кидаюсь\s+на|атаковать|напасть|ударить|'
    r'attack|start\s+combat|engage'
    r')(?:\b|$)',
    re.I,
)

COUNT_TWO_RE = re.compile(
    r'\b(дв[аоеу]|пару|нескольк|групп|отряд|двух|обоих|кобольдов|культистов|гоблинов|разбойников|волков|скелетов)\b',
    re.I,
)


def match_combat_intent(text: str) -> bool:
    s = str(text or '').strip()
    if not s or len(s) > 300:
        return False
    if s.endswith('?') and not re.search(r'\b(начинаю|атакую|нападаю|в бой)\b', s, re.I):
        return False
    return bool(COMBAT_TRIGGER_RE.search(s))


def pick_encounter_monsters(text: str, scene_text: str = '', hero_level: int = 1) -> list[dict[str, Any]]:
    from .nat20_canonical import BundledAssetLoader
    ld = BundledAssetLoader()
    chosen = None
    for blob in (str(text or ''), str(scene_text or '')):
        for pat, slug, ru_name, xp in MONSTER_STEMS:
            if re.search(pat, blob, re.I):
                if ld.get_monster(slug) is not None:
                    chosen = (slug, ru_name, xp)
                    break
        if chosen:
            break
    if not chosen:
        chosen = ('bandit', 'Разбойник', 25)
    slug, ru_name, xp = chosen
    want_two = bool(COUNT_TWO_RE.search(str(text or ''))) and xp <= 50 and hero_level >= 1
    count = 2 if want_two else 1
    # 16x12 Foundry-scale spacing: hero at (5,6), enemies at (9,5) and (9,7) (20 ft away)
    positions = [dict(x=9, y=5, z=0), dict(x=9, y=7, z=0)]
    mon_doc = ld.get_monster(slug)
    atk_bonus = 3
    if mon_doc is not None:
        for act in getattr(mon_doc, 'actions', None) or []:
            ab = getattr(act, 'attack_bonus', None)
            if isinstance(ab, int):
                atk_bonus = ab
                break
    actors = []
    for idx in range(count):
        actors.append(dict(
            id=f'{slug}-{idx + 1}',
            monster=slug,
            position=positions[idx],
            xp_value=xp,
            attack_bonus=atk_bonus,
            attack_bonus_source=dict(
                kind='authored_scenario',
                id='srd-narrative-encounter',
                version='1',
                note=f'SRD 5.2 {slug} (+{atk_bonus})',
            ),
        ))
    return actors


def build_tactical_grid(scene_text: str = '') -> dict[str, Any]:
    from dnd5e_engine import GridScene
    low = str(scene_text or '').lower()
    if any(k in low for k in ('лес', 'дорог', 'троп', 'поля', 'рощ')):
        raw = dict(
            width=16, height=12,
            blocked_cells=['3,2', '3,9', '7,2', '11,3', '12,8'],
            difficult_terrain_cells=['6,8', '6,9', '10,2', '10,3'],
            cover_cells={'6,4': 'half', '8,8': 'half', '11,6': 'half'},
        )
    elif any(k in low for k in ('таверн', 'зал', 'комнат', 'дом', 'трактир', 'крепост', 'подвал')):
        raw = dict(
            width=16, height=12,
            blocked_cells=['4,3', '4,8', '11,3', '11,8'],
            difficult_terrain_cells=['7,9', '8,9'],
            cover_cells={'6,4': 'half', '8,7': 'half', '10,5': 'half'},
        )
    else:
        raw = dict(
            width=16, height=12,
            blocked_cells=['4,3', '4,8', '11,3', '11,8'],
            difficult_terrain_cells=['7,3', '8,8'],
            cover_cells={'6,5': 'half', '8,4': 'half', '10,7': 'half'},
        )
    return GridScene.model_validate(raw).model_dump(mode='json')


def register_narrative_encounter(store, campaign_id: str, text: str) -> dict[str, Any]:
    from .storage import dump
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        nat = st.get('nat20')
        if not isinstance(nat, dict):
            raise ValueError('Кампания не привязана к боевому движку Nat20.')
        defn = nat.get('definition')
        if not isinstance(defn, dict):
            raise ValueError('В кампании отсутствует определение Nat20.')
        hero_level = max(1, int(((nat.get('hero') or {}).get('level')) or ((st.get('hero') or {}).get('level')) or 1))
        loc_name = st.get('location') or ''
        loc = next((p for p in st.get('locations', []) if p.get('name') == loc_name), {}) or {}
        scene_text = ' '.join([str(loc_name), str(loc.get('description') or ''), str(loc.get('public_scene') or '')])
        actors = pick_encounter_monsters(text, scene_text, hero_level=hero_level)
        grid = build_tactical_grid(scene_text)
        enc_id = f'narrative-{int(time.time())}'
        encs = defn.setdefault('encounters', {})
        from .nat20_prototype import PrototypeEncounter
        from .nat20_content import digest as nat20_digest
        enc_typed = PrototypeEncounter.model_validate(dict(
            grid=grid,
            hero_position=dict(x=5, y=6, z=0),
            actors=actors,
        )).model_dump(mode='json')
        encs[enc_id] = enc_typed
        if defn.get('schema_version') == 'nat20-experimental-v1':
            defn['definition_sha256'] = nat20_digest({k: v for k, v in defn.items() if k != 'definition_sha256'})
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
        return dict(encounter_id=enc_id, actors=actors, grid=grid)


def extract_combat_feedback(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract structured d20 rolls and damage popups from Nat20 event effects."""
    rolls: list[dict[str, Any]] = []
    damages: list[dict[str, Any]] = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        payload = ev.get('payload') or {}
        if not isinstance(payload, dict):
            continue
        effects = payload.get('effects') or []
        ev_damages: list[dict[str, Any]] = []
        ev_rolls: list[dict[str, Any]] = []
        for eff in effects:
            if not isinstance(eff, dict):
                continue
            etype = str(eff.get('type') or '').lower()
            ep = eff.get('payload') or {}
            if not isinstance(ep, dict):
                continue
            if etype == 'damage':
                amt = ep.get('amount')
                if isinstance(amt, (int, float)):
                    item = dict(
                        target=str(ep.get('target') or ''),
                        amount=int(amt),
                        before=ep.get('before'),
                        after=ep.get('after'),
                    )
                    ev_damages.append(item)
                    damages.append(item)
            elif etype == 'roll':
                dice = ep.get('dice') or []
                d20_val = int(dice[0]) if dice and isinstance(dice[0], (int, float)) else None
                total = ep.get('total')
                mod = ep.get('modifier')
                if d20_val is None and isinstance(total, (int, float)):
                    d20_val = max(1, min(20, int(total)))
                if d20_val is not None:
                    tot_val = int(total) if isinstance(total, (int, float)) else d20_val
                    mod_val = int(mod) if isinstance(mod, (int, float)) else (tot_val - d20_val)
                    kind = str(ep.get('kind') or 'attack')
                    lbl = 'Бросок атаки' if kind == 'attack' else ('Спасбросок' if 'save' in kind else 'Бросок в бою')
                    ev_rolls.append(dict(
                        label=lbl,
                        d20=d20_val,
                        modifier=mod_val,
                        total=tot_val,
                        target_ac=ep.get('dc'),
                        hit=ep.get('success'),
                        crit=(d20_val == 20),
                        fumble=(d20_val == 1),
                        damage=None,
                    ))
        # Pair damage onto the attack roll
        if ev_rolls and ev_damages:
            ev_rolls[0]['damage'] = sum(d['amount'] for d in ev_damages)
        elif ev_rolls and ev_rolls[0].get('hit') is False:
            # Also add a MISS popup for target if known
            subjects = ev.get('subjects') or []
            actor_id = str(ev.get('actor') or '')
            if actor_id and actor_id != 'hero' and 'hero' in subjects:
                tgt = 'hero'
            else:
                tgt = next((s for s in subjects if s != 'hero'), '')
            if tgt:
                damages.append(dict(target=str(tgt), amount=0, miss=True))
        rolls.extend(ev_rolls)
    return rolls[:4], damages[:6]


def extract_combat_rolls(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rolls, _ = extract_combat_feedback(events)
    return rolls


def _mechanical_summary_ru(action_label: str, rolls: list[dict[str, Any]], damages: list[dict[str, Any]], display_lines: list[str]) -> str:
    parts: list[str] = []
    if rolls:
        r = rolls[0]
        mod_s = f"+{r['modifier']}" if r['modifier'] >= 0 else str(r['modifier'])
        if r.get('crit'):
            parts.append(f"Критический удар! (d20: 20 {mod_s} = {r['total']})")
        elif r.get('fumble'):
            parts.append(f"Критический промах! (d20: 1 {mod_s} = {r['total']})")
        elif r.get('hit') is True:
            parts.append(f"Попадание! (d20: {r['d20']} {mod_s} = {r['total']})")
        elif r.get('hit') is False:
            parts.append(f"Промах (d20: {r['d20']} {mod_s} = {r['total']}).")
    for d in damages:
        if d.get('miss'):
            continue
        amt = d.get('amount', 0)
        if isinstance(amt, (int, float)) and amt > 0:
            if d.get('heal'):
                parts.append(f"Восстановлено {amt} HP.")
            else:
                rem = f" (у цели осталось {d['after']} HP)" if d.get('after') is not None else ""
                parts.append(f"Нанесено {amt} ед. урона{rem}.")
        elif isinstance(amt, str) and amt.strip():
            parts.append(f"Эффект: {amt.strip()}.")
    if parts:
        return ' '.join(parts)
    return ' '.join(x.strip() for x in display_lines if str(x or '').strip()) or f'{action_label} выполнено.'



WEAPON_RU_DESC: dict[str, tuple[str, bool]] = {
    'shortbow': ('Короткий лук (выстрел стрелой)', True),
    'longbow': ('Длинный лук (выстрел стрелой)', True),
    'light-crossbow': ('Лёгкий арбалет (выстрел болтом)', True),
    'hand-crossbow': ('Ручной арбалет (выстрел болтом)', True),
    'heavy-crossbow': ('Тяжёлый арбалет (выстрел болтом)', True),
    'sling': ('Праща (выстрел камнем)', True),
    'javelin': ('Метательное копьё (бросок)', True),
    'dart': ('Дротик (бросок)', True),
    'longsword': ('Длинный меч (ближний бой)', False),
    'shortsword': ('Короткий меч (ближний бой)', False),
    'greatsword': ('Двуручный меч (ближний бой)', False),
    'greataxe': ('Секира (ближний бой)', False),
    'handaxe': ('Ручной топор', False),
    'dagger': ('Кинжал', False),
    'rapier': ('Рапира (ближний бой)', False),
    'scimitar': ('Скимитар (ближний бой)', False),
    'mace': ('Булава (ближний бой)', False),
    'spear': ('Копьё', False),
    'quarterstaff': ('Боевой посох (ближний бой)', False),
    'warhammer': ('Боевой молот (ближний бой)', False),
    'battleaxe': ('Боевой топор (ближний бой)', False),
}

def _resolve_ru_target_name(current: dict[str, Any], target_id: str | None) -> str:
    if not target_id:
        return ''
    nat = (current.get('state') or {}).get('nat20') or {}
    view = (nat.get('combat') or {}).get('view') or {}
    raw_name = ''
    for a in (view.get('initiative') or []):
        if isinstance(a, dict) and a.get('entity_id') == target_id:
            raw_name = str(a.get('name') or '')
            break
    low = (raw_name or target_id).lower()
    ru_base = raw_name or target_id
    for _pat, slug, ru_name, _xp in MONSTER_STEMS:
        if slug.split('-')[0] in low:
            ru_base = ru_name
            break
    m_num = re.search(r'-(\d+)$', str(target_id))
    if m_num:
        roman = {'1': 'I', '2': 'II', '3': 'III', '4': 'IV'}.get(m_num.group(1), m_num.group(1))
        return f'{ru_base} {roman}'
    return ru_base


async def narrate_combat_action(
    game,
    current: dict[str, Any],
    action_label: str,
    display_lines: list[str],
    rolls: list[dict[str, Any]] | None = None,
    damages: list[dict[str, Any]] | None = None,
    player_text: str | None = None,
    weapon_id: str | None = None,
    target_id: str | None = None,
) -> str:
    """Short, vivid 1-2 sentence live GM narration over exact Nat20 combat facts."""
    from .narrative_grounding import narrative_mode_of
    rolls = rolls or []
    damages = damages or []
    mech = _mechanical_summary_ru(action_label, rolls, damages, display_lines)
    if narrative_mode_of(current) != 'live' or not getattr(game, 'llm', None):
        return mech
    _st = current.get('state') or {}
    _hero = _st.get('hero') or {}
    hero_name = _hero.get('name') or 'Герой'
    _sp = str(_hero.get('species') or '').strip()
    _cls = str(_hero.get('class_name') or '').strip()
    _lvl = _hero.get('level') or 1
    _g = 'женщина' if str(_hero.get('gender') or '').lower() in ('f', 'female') else ('мужчина' if str(_hero.get('gender') or '').lower() in ('m', 'male') else '')
    _hmeta = ', '.join(x for x in (_sp, f'{_cls} {_lvl} ур.' if _cls else '', _g) if x)
    hero_line = f'{hero_name} ({_hmeta})' if _hmeta else hero_name
    from .master_behavior import build_master_directive
    m_cfg = current.get('master') if isinstance(current.get('master'), dict) else {}
    m_dir = build_master_directive(m_cfg)
    system = (
        'Ты живой, яркий Мастер настольной D&D 2024. Опиши боевое действие в 1–2 динамичных предложениях на русском языке. '
        'Строго соблюдай факты движка (попадание/промах, урон, оставшиеся хиты), вид и пол героя (не путай расу героя в репликах врагов!) '
        'и текущие декорации сцены. Не выдумывай лишний урон или смерть врага, если HP > 0.'
    ) + (f'\n{m_dir}' if m_dir else '')
    nat_def = ((current.get('state') or {}).get('nat20') or {}).get('definition') or {}
    eff_wep = str(weapon_id or nat_def.get('attack_weapon') or '').lower()
    wep_desc, is_ranged = WEAPON_RU_DESC.get(eff_wep, (eff_wep, False))
    eff_tgt_id = target_id or next((str(d.get('target')) for d in damages if d.get('target') and d.get('target') != 'hero'), '')
    tgt_ru = _resolve_ru_target_name(current, eff_tgt_id)
    extra_lines = []
    if wep_desc and ('атак' in action_label.lower() or 'выстрел' in action_label.lower() or weapon_id):
        rule_hint = ' (СТРОГО описывай стрельбу/бросок, НЕ меч и НЕ клинок!)' if is_ranged else ''
        extra_lines.append(f'Оружие героя: {wep_desc}{rule_hint}')
    if tgt_ru:
        extra_lines.append(f'Цель: {tgt_ru} (СТРОГО называй этого врага, не придумывай гоблинов или других существ!)')
    if player_text and player_text.strip():
        extra_lines.append(f'Фраза игрока: {player_text.strip()}')
    extra_block = ('\n' + '\n'.join(extra_lines)) if extra_lines else ''
    scene_tail = ''
    try:
        cid = current.get('id')
        if cid and getattr(game, 'store', None):
            hist = [h for h in (game.store.history(cid) or []) if not h.get('undone') and str(h.get('narrative') or '').strip()]
            if hist:
                scene_tail = '\nКонтекст сцены: ' + ' | '.join(str(h['narrative']).strip()[:240] for h in hist[-2:])
    except Exception:
        pass
    user_msg = f'Герой: {hero_line}{scene_tail}\nДействие: {action_label}{extra_block}\nТочный результат движка: {mech}'
    try:
        if hasattr(game.llm, 'narrate_with_duo'):
            res_duo = await game.llm.narrate_with_duo(system, user_msg, master=m_cfg, player_text=player_text or action_label, max_tokens=220)
            out = str(res_duo.get('text') or '').strip()
            if len(out) >= 12:
                return f"{out}\n({mech})" if (rolls or damages) else out
        elif hasattr(game.llm, 'stream'):
            chunks: list[str] = []
            async for ch in game.llm.stream(system, user_msg, max_tokens=200):
                if isinstance(ch, str):
                    chunks.append(ch)
                elif isinstance(ch, dict) and ch.get('text'):
                    chunks.append(str(ch['text']))
            out = ''.join(chunks).strip()
            if len(out) >= 12:
                return f"{out}\n({mech})" if (rolls or damages) else out
    except Exception:
        pass
    return mech


# ── Unified Text <-> Map Combat Resolver (r326) ──────────────────────────────

RANGED_WEAPON_IDS = frozenset({
    'shortbow', 'longbow', 'light-crossbow', 'hand-crossbow', 'heavy-crossbow',
    'javelin', 'sling', 'dart',
})
KNOWN_WEAPON_IDS = RANGED_WEAPON_IDS | frozenset({
    'longsword', 'shortsword', 'greatsword', 'greataxe', 'handaxe', 'dagger',
    'rapier', 'scimitar', 'mace', 'spear', 'quarterstaff', 'warhammer',
    'battleaxe', 'club', 'flail', 'morningstar', 'pike', 'halberd', 'glaive',
    'trident', 'maul', 'whip', 'greatclub', 'sickle', 'light-hammer', 'war-pick',
})

END_TURN_RE = re.compile(
    r'(?:^|\b)(заканчива[юей]\s+ход|заверша[юей]\s+ход|конец\s+хода|переда[юей]\s+ход|'
    r'пропуска[юей]\s+ход|пас|дальше|end\s+turn|pass\s+turn)(?:\b|$)',
    re.I,
)
DASH_RE = re.compile(r'(?:^|\b)(рывок|дела[юей]\s+рывок|ускоря[юе]сь|бегу\s+быстрее|dash)(?:\b|$)', re.I)
DODGE_RE = re.compile(r'(?:^|\b)(уклоня[юе]сь|уклонение|глух\w*\s+оборон|dodge)(?:\b|$)', re.I)
DISENGAGE_RE = re.compile(r'(?:^|\b)(отход|выхожу\s+из\s+боя|отступа[юей]\s+осторожно|disengage)(?:\b|$)', re.I)
SECOND_WIND_RE = re.compile(r'(?:^|\b)(второе\s+дыхание|перевожу\s+дух|second\s+wind)(?:\b|$)', re.I)
GRAPPLE_RE = re.compile(r'(?:^|\b)(захват|хвата[юей]|схватит|grapple)(?:\b|$)', re.I)
SHOVE_RE = re.compile(r'(?:^|\b)(толка[юей]|толчок|сбива[юей]\s+с\s+ног|shove)(?:\b|$)', re.I)

RANGED_ATTACK_RE = re.compile(
    r'(?:^|\b)(стреля[юей]|выстрел\w*|пуска[юей]\s+стрел|выпуска[юей]\s+стрел|'
    r'из\s+лука|из\s+арбалета|мета[юей]|кида[юей]\s+(?:копь|кинжал|топор|дротик)|'
    r'shoot|fire\s+(?:an?\s+)?arrow)(?:\b|$)',
    re.I,
)
MELEE_ATTACK_RE = re.compile(
    r'(?:^|\b)(атаку[юей]|бью|ударя[юей]|рубл[юи]|кол[юе]|напада[юей]|замахива[юе]сь|'
    r'атаковать|ударить|рубить|нанести\s+удар|attack|strike|slash|hit)(?:\b|$)',
    re.I,
)
MELEE_HINT_RE = re.compile(r'(?:^|\b)(меч\w*|топор\w*|секир\w*|булав\w*|рапир\w*|вплотную|в\s+ближн)(?:\b|$)', re.I)
MOVE_APPROACH_RE = re.compile(
    r'(?:^|\b)(подхожу|подойд|иду\s+к|иду\s+на|сближа[юе]сь|подбега[юей]|перехожу\s+на|шага[юей]\s+к|move\s+to)(?:\b|$)',
    re.I,
)
MOVE_RETREAT_RE = re.compile(
    r'(?:^|\b)(отступа[юей]|отхожу|отбега[юей]|ухожу\s+назад|назад|retreat|back\s+away)(?:\b|$)',
    re.I,
)
COORD_RE = re.compile(r'\b(\d{1,2})\s*[,;:\s]\s*(\d{1,2})\b')


def _parse_cell(cell: str | list | tuple | None) -> tuple[int, int]:
    if isinstance(cell, (list, tuple)) and len(cell) >= 2:
        return int(cell[0]), int(cell[1])
    if isinstance(cell, str) and ',' in cell:
        a, b = cell.split(',', 1)
        return int(a), int(b)
    return (0, 0)


def _cheb_ft(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1])) * 5


def _bfs_costs(
    start: tuple[int, int],
    grid: dict[str, Any],
    occupied: set[tuple[int, int]],
) -> dict[tuple[int, int], int]:
    from collections import deque
    w = int(grid.get('width') or 16)
    h = int(grid.get('height') or 12)
    blocked = {_parse_cell(c) for c in (grid.get('blocked_cells') or grid.get('obstacles') or [])}
    difficult = {_parse_cell(c) for c in (grid.get('difficult_terrain_cells') or grid.get('difficult') or [])}
    dist: dict[tuple[int, int], int] = {start: 0}
    q = deque([start])
    while q:
        cx, cy = q.popleft()
        cd = dist[(cx, cy)]
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = cx + dx, cy + dy
                if nx < 0 or ny < 0 or nx >= w or ny >= h:
                    continue
                np = (nx, ny)
                if np in blocked or np in occupied:
                    continue
                step = 10 if np in difficult else 5
                nd = cd + step
                if nd < dist.get(np, 9999):
                    dist[np] = nd
                    q.append(np)
    return dist


def _pick_target(text: str, enemies: list[dict[str, Any]], selected_target: str | None) -> dict[str, Any] | None:
    if not enemies:
        return None
    low = str(text or '').lower()
    # 1. Explicit ordinal: "2" / "второй" / "второго" / "1" / "первый"
    ord_idx: int | None = None
    if re.search(r'(?:^|\b)(2|втор\w*)(?:\b|$)', low):
        ord_idx = 2
    elif re.search(r'(?:^|\b)(3|трет\w*)(?:\b|$)', low):
        ord_idx = 3
    elif re.search(r'(?:^|\b)(1|перв\w*)(?:\b|$)', low):
        ord_idx = 1

    # 2. Match by monster stem or English name
    matched: list[dict[str, Any]] = []
    for e in enemies:
        en_low = str(e.get('name') or '').lower()
        eid_low = str(e.get('id') or '').lower()
        if en_low and en_low in low:
            matched.append(e)
            continue
        for pat, slug, _ru, _xp in MONSTER_STEMS:
            if re.search(pat, low, re.I) and (slug.split('-')[0] in eid_low or slug.split('-')[0] in en_low):
                matched.append(e)
                break
    pool = matched if matched else enemies

    if ord_idx is not None:
        for e in pool:
            if str(e.get('id') or '').endswith(f'-{ord_idx}'):
                return e
        if 1 <= ord_idx <= len(pool):
            return pool[ord_idx - 1]

    if re.search(r'ближайш', low):
        return min(pool, key=lambda e: e['dist_ft'])
    if re.search(r'ранен|слаб|побит', low):
        return min(pool, key=lambda e: (e['hp'], e['dist_ft']))

    # 3. Respect target selected on the tactical map if it fits the pool
    if selected_target:
        for e in pool:
            if e['id'] == selected_target:
                return e

    return min(pool, key=lambda e: e['dist_ft'])


def _hero_owned_weapons(defn: dict[str, Any]) -> list[str]:
    out: list[str] = []
    primary = str(defn.get('attack_weapon') or '').lower()
    if primary:
        out.append(primary)
    for item in ((defn.get('build') or {}).get('equipment') or []):
        slug = str(item or '').lower()
        if slug in KNOWN_WEAPON_IDS and slug not in out:
            out.append(slug)
    return out


def resolve_in_combat_text(
    current: dict[str, Any],
    text: str,
    selected_target: str | None = None,
) -> dict[str, Any] | None:
    """Resolve natural-language combat phrases directly into Nat20 action plans.

    Returns None when the phrase is not a direct combat command (so the LLM GM
    can handle pure roleplay, questions, or custom spells).
    """
    s = str(text or '').strip()
    if not s or len(s) > 300:
        return None
    if s.endswith('?'):
        return None

    nat = (current.get('state') or {}).get('nat20') or {}
    combat = nat.get('combat') or {}
    view = combat.get('view') or {}
    if not view or view.get('ended'):
        return None

    init = view.get('initiative') or []
    idx = int(view.get('current_turn_index') or 0)
    cur_actor = init[idx].get('entity_id') if 0 <= idx < len(init) else None
    if cur_actor != 'hero':
        return None

    # End turn
    if END_TURN_RE.search(s):
        return dict(actions=[dict(kind='end_turn')], label='Закончить ход')

    # Healing potion in combat
    if POTION_RE.search(s):
        return dict(special='potion', label='Зелье лечения')

    # Second wind
    if SECOND_WIND_RE.search(s):
        return dict(actions=[dict(kind='use_feature', feature_id='second_wind')], label='Второе дыхание')

    # Dodge / Disengage
    if DODGE_RE.search(s):
        return dict(actions=[dict(kind='native_action', operation='dodge')], label='Уклонение')
    if DISENGAGE_RE.search(s):
        return dict(actions=[dict(kind='native_action', operation='disengage')], label='Отход')

    zones = view.get('actor_zone') or {}
    dead = set(view.get('dead_ids') or [])
    hp_map = {a['entity_id']: a.get('hp_current') for a in init if isinstance(a, dict) and a.get('entity_id')}
    hp_map.update(view.get('tracked_hp') or {})
    name_map = {a['entity_id']: (a.get('name') or a['entity_id']) for a in init if isinstance(a, dict) and a.get('entity_id')}
    hero_pos = _parse_cell(zones.get('hero') or '0,0')

    enemies: list[dict[str, Any]] = []
    occupied_enemies: set[tuple[int, int]] = set()
    for eid in (view.get('encounter_ids') or []):
        if eid in dead or (hp_map.get(eid) or 0) <= 0:
            continue
        pos = _parse_cell(zones.get(eid) or '0,0')
        occupied_enemies.add(pos)
        enemies.append(dict(
            id=eid,
            name=name_map.get(eid, eid),
            pos=pos,
            hp=int(hp_map.get(eid) or 1),
            dist_ft=_cheb_ft(hero_pos, pos),
        ))

    grid = (combat.get('initial') or {}).get('grid') or {}
    defn = nat.get('definition') or {}
    owned_weapons = _hero_owned_weapons(defn)
    primary_weapon = str(defn.get('attack_weapon') or '').lower()
    move_budget = 30  # standard turn speed; Nat20 enforces exact remaining movement

    # r337: Combat spells & cantrips in chat
    from .combat_spells import match_spell_in_text
    sp_match = match_spell_in_text(current.get('state') or {}, s)
    if sp_match:
        sp_meta = sp_match['spell']
        if sp_meta.get('target_type') == 'self':
            return dict(special='spell', spell_id=sp_match['spell_id'], target='hero', label=sp_meta['name'])
        tgt = _pick_target(s, enemies, selected_target)
        return dict(
            special='spell',
            spell_id=sp_match['spell_id'],
            target=(tgt['id'] if tgt else None),
            label=sp_meta['name'],
        )

    # Dash (only if not also attacking)
    if DASH_RE.search(s) and not (RANGED_ATTACK_RE.search(s) or MELEE_ATTACK_RE.search(s)):
        return dict(actions=[dict(kind='dash')], label='Рывок')

    # Grapple / Shove
    if GRAPPLE_RE.search(s) or SHOVE_RE.search(s):
        op = 'grapple' if GRAPPLE_RE.search(s) else 'shove'
        lbl = 'Захват' if op == 'grapple' else 'Толчок'
        tgt = _pick_target(s, enemies, selected_target)
        if not tgt:
            return None
        actions: list[dict[str, Any]] = []
        if tgt['dist_ft'] > 5:
            costs = _bfs_costs(hero_pos, grid, occupied_enemies)
            adj = [p for p, c in costs.items() if p != hero_pos and c <= move_budget and _cheb_ft(p, tgt['pos']) <= 5]
            if adj:
                best = min(adj, key=lambda p: costs[p])
                actions.append(dict(kind='move', position=dict(x=best[0], y=best[1], z=0)))
        actions.append(dict(kind='native_action', operation=op, target_id=tgt['id']))
        return dict(actions=actions, label=f"{lbl}: {tgt['name']}")

    # Ranged attack ("Стреляю в гоблина", "Выстрел из лука", etc.)
    if RANGED_ATTACK_RE.search(s):
        tgt = _pick_target(s, enemies, selected_target)
        if not tgt:
            return None
        if primary_weapon in RANGED_WEAPON_IDS:
            return dict(actions=[dict(kind='attack', target=tgt['id'])], label=f"Выстрел: {tgt['name']}")
        ranged_wep = next((w for w in owned_weapons if w in RANGED_WEAPON_IDS), None)
        if ranged_wep:
            return dict(
                actions=[dict(kind='native_action', operation='attack', target_id=tgt['id'], weapon_id=ranged_wep)],
                label=f"Выстрел: {tgt['name']}",
            )
        # Thrown fallback if hero carries dagger/handaxe/spear
        thrown_wep = next((w for w in owned_weapons if w in ('dagger', 'handaxe', 'spear', 'light-hammer')), None)
        if thrown_wep and tgt['dist_ft'] <= 60:
            if thrown_wep == primary_weapon:
                return dict(actions=[dict(kind='attack', target=tgt['id'])], label=f"Бросок оружия: {tgt['name']}")
            return dict(
                actions=[dict(kind='native_action', operation='attack', target_id=tgt['id'], weapon_id=thrown_wep)],
                label=f"Бросок оружия: {tgt['name']}",
            )
        return dict(
            clarification=(
                f"У героя сейчас нет лука или другого дальнобойного оружия (в руках: {primary_weapon or 'ближнее оружие'}). "
                "Можно сблизиться и атаковать в ближнем бою — например, написать «Подхожу и бью» — или экипировать лук в инвентаре."
            )
        )

    # Melee or general attack ("Атакую культиста", "Бью гоблина", "Подхожу и бью")
    if MELEE_ATTACK_RE.search(s):
        tgt = _pick_target(s, enemies, selected_target)
        if not tgt:
            return None
        # If primary weapon is ranged and player didn't ask for melee specifically, shoot directly
        if primary_weapon in RANGED_WEAPON_IDS and not MELEE_HINT_RE.search(s):
            return dict(actions=[dict(kind='attack', target=tgt['id'])], label=f"Атака: {tgt['name']}")
        # Melee attack: auto-close distance if target is > 5 ft away and reachable!
        actions = []
        if tgt['dist_ft'] > 5:
            costs = _bfs_costs(hero_pos, grid, occupied_enemies)
            adj = [p for p, c in costs.items() if p != hero_pos and c <= move_budget and _cheb_ft(p, tgt['pos']) <= 5]
            if adj:
                best = min(adj, key=lambda p: costs[p])
                actions.append(dict(kind='move', position=dict(x=best[0], y=best[1], z=0)))
                actions.append(dict(kind='attack', target=tgt['id']))
                return dict(actions=actions, label=f"Сближение и атака: {tgt['name']}")
            # Can't reach melee this turn — move as close as possible
            reachable = [p for p, c in costs.items() if p != hero_pos and c <= move_budget]
            if reachable:
                best = min(reachable, key=lambda p: (_cheb_ft(p, tgt['pos']), costs[p]))
                return dict(
                    actions=[dict(kind='move', position=dict(x=best[0], y=best[1], z=0))],
                    label=f"Сближение с {tgt['name']} (вне досягаемости удара)",
                )
        actions.append(dict(kind='attack', target=tgt['id']))
        return dict(actions=actions, label=f"Атака: {tgt['name']}")

    # Pure movement ("Подхожу к культисту", "Отступаю", "Иду на 7, 5")
    if MOVE_RETREAT_RE.search(s):
        costs = _bfs_costs(hero_pos, grid, occupied_enemies)
        reachable = [p for p, c in costs.items() if p != hero_pos and c <= move_budget]
        if not reachable or not enemies:
            return None
        best = max(reachable, key=lambda p: (min(_cheb_ft(p, e['pos']) for e in enemies), -costs[p]))
        return dict(actions=[dict(kind='move', position=dict(x=best[0], y=best[1], z=0))], label='Отступление')

    if MOVE_APPROACH_RE.search(s):
        m_xy = COORD_RE.search(s)
        if m_xy:
            tx, ty = int(m_xy.group(1)) - 1, int(m_xy.group(2)) - 1
            w = int(grid.get('width') or 16)
            h = int(grid.get('height') or 12)
            if 0 <= tx < w and 0 <= ty < h:
                return dict(actions=[dict(kind='move', position=dict(x=tx, y=ty, z=0))], label=f'Перемещение: {tx + 1}, {ty + 1}')
        tgt = _pick_target(s, enemies, selected_target)
        if tgt:
            costs = _bfs_costs(hero_pos, grid, occupied_enemies)
            reachable = [p for p, c in costs.items() if p != hero_pos and c <= move_budget]
            if reachable:
                best = min(reachable, key=lambda p: (_cheb_ft(p, tgt['pos']), costs[p]))
                return dict(actions=[dict(kind='move', position=dict(x=best[0], y=best[1], z=0))], label=f"Сближение с {tgt['name']}")

    return None


POTION_RE = re.compile(
    r'(?:^|\b)(пью\s+зель\w*|выпива\w*\s+зель\w*|зель\w*\s+лечен\w*|исцел\w*\s+зель\w*|drink\s+potion|healing\s+potion)(?:\b|$)',
    re.I,
)


def count_healing_potions(state: dict[str, Any]) -> int:
    _raw_inv = state.get('inventory'); inv = (_raw_inv.get('items') if isinstance(_raw_inv, dict) else (_raw_inv if isinstance(_raw_inv, list) else [])) or []
    total = 0
    for it in inv:
        if not isinstance(it, dict):
            continue
        blob = f"{it.get('id', '')} {it.get('slug', '')} {it.get('name', '')}".lower()
        if any(k in blob for k in ('healing', 'зелье лечения', 'зелье исцеления', 'лечебн')):
            total += max(1, int(it.get('qty') or it.get('quantity') or 1))
    return total


def consume_combat_healing_potion(store, campaign_id: str) -> dict[str, Any]:
    """Drink a healing potion from inventory during combat: rolls 2d4+2, heals hero in both state & Nat20."""
    import secrets
    from .storage import dump

    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        inv = (st.get('inventory') or {}).get('items') or []
        pot_idx = None
        for idx, it in enumerate(inv):
            if not isinstance(it, dict):
                continue
            blob = f"{it.get('id', '')} {it.get('slug', '')} {it.get('name', '')}".lower()
            if any(k in blob for k in ('healing', 'зелье лечения', 'зелье исцеления', 'лечебн')):
                pot_idx = idx
                break
        if pot_idx is None:
            raise ValueError('В инвентаре нет зелья лечения.')

        r1 = secrets.randbelow(4) + 1
        r2 = secrets.randbelow(4) + 1
        raw_heal = r1 + r2 + 2

        hero = st.setdefault('hero', {})
        nat = st.get('nat20') or {}
        combat = nat.get('combat') or {}
        view = combat.get('view') or {}
        tracked = view.get('tracked_hp') if isinstance(view.get('tracked_hp'), dict) else None

        max_hp = max(1, int(hero.get('max_hp') or 10))
        before = int(tracked.get('hero') if (tracked and tracked.get('hero') is not None) else (hero.get('hp') or max_hp))
        after = min(max_hp, before + raw_heal)
        actual_heal = max(0, after - before)

        hero['hp'] = after
        if tracked is not None:
            tracked['hero'] = after
            _cl = len(combat.get('commands') or [])
            if combat.get('python_overrides_at_cmd') != _cl:
                combat['python_hp_overrides'] = {}
                combat['python_ac_overrides'] = {}
            combat.setdefault('python_hp_overrides', {})['hero'] = after
            combat['python_overrides_at_cmd'] = _cl
        for row in (view.get('initiative') or []):
            if isinstance(row, dict) and row.get('entity_id') == 'hero':
                row['hp_current'] = after

        # Consume 1 potion
        pot_item = inv[pot_idx]
        q_key = 'qty' if 'qty' in pot_item else ('quantity' if 'quantity' in pot_item else None)
        if q_key and int(pot_item.get(q_key) or 1) > 1:
            pot_item[q_key] = int(pot_item[q_key]) - 1
        else:
            inv.pop(pot_idx)

        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
        rem = count_healing_potions(st)
        roll_obj = dict(
            type='check',
            label='Зелье лечения',
            sides=4,
            dice=[r1, r2],
            dice_list=[dict(sides=4, value=r1), dict(sides=4, value=r2)],
            formula_label='2d4 + 2',
            modifier=2,
            total=raw_heal,
            success=True,
            outcome_title=f'+{actual_heal} HP',
            detail=f'Хиты героя: {before} → {after} из {max_hp}',
        )
        return dict(
            roll=roll_obj,
            heal=actual_heal,
            raw_heal=raw_heal,
            before=before,
            after=after,
            max_hp=max_hp,
            remaining_potions=rem,
        )


def apply_victory_rewards(store, campaign_id: str) -> dict[str, Any] | None:
    """When all enemies in active combat are defeated, grant gold loot and XP (if experience mode)."""
    import secrets
    from .storage import dump

    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        nat = st.get('nat20') or {}
        combat = nat.get('combat') or {}
        view = combat.get('view') or {}
        if not view or combat.get('rewards_granted'):
            return None
        enc_ids = list(view.get('encounter_ids') or [])
        if not enc_ids:
            return None
        dead = set(view.get('dead_ids') or [])
        hp_map = {a['entity_id']: a.get('hp_current') for a in (view.get('initiative') or []) if isinstance(a, dict)}
        hp_map.update(view.get('tracked_hp') or {})
        alive_foes = [eid for eid in enc_ids if eid not in dead and (hp_map.get(eid) or 0) > 0]
        if alive_foes:
            return None

        # Victory! Compute gold + XP
        defn = nat.get('definition') or {}
        prog = defn.get('progression') or {}
        prog_mode = str(prog.get('mode') or prog.get('model') or 'milestone').lower()
        total_xp = 0
        for enc_data in (defn.get('encounters') or {}).values():
            if not isinstance(enc_data, dict):
                continue
            for actor in (enc_data.get('actors') or []):
                if isinstance(actor, dict) and actor.get('id') in enc_ids:
                    total_xp += int(actor.get('xp_value') or 25)
        if total_xp <= 0:
            total_xp = 25 * len(enc_ids)
        gold_found = sum(secrets.randbelow(7) + 2 for _ in enc_ids)

        hero = st.setdefault('hero', {})
        hero['gold_gp'] = round(float(hero.get('gold_gp') or 0) + gold_found, 2)
        if prog_mode == 'experience':
            hero['xp'] = int(hero.get('xp') or 0) + total_xp
        combat['rewards_granted'] = True
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
        return dict(
            defeated=len(enc_ids),
            gold_gp=gold_found,
            xp=total_xp if prog_mode == 'experience' else 0,
            progression=prog_mode,
        )
