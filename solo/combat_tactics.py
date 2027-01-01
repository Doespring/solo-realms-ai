"""Project 3 (r361): BG3 / Foundry 2.0 tactical layer properly integrated with Nat20 combat & InventoryEngine.

- Peaceful combat exit cleanly closes nat20['combat'] = None (matching combat_spells.py) so replay() never conflicts.
- Shield (+5 AC) writes into nat20['combat']['python_ac_overrides'] with python_overrides_at_cmd, hero.ac, initiative, and spends a 1st-level slot if available.
- Explosive barrels & traps apply real HP damage to Nat20 actors (tracked_hp + python_hp_overrides + dead_ids).
- Auto-loot & Merchant Shop mutate real state['economy'] (InventoryEngine: items + wallet_cp) and sync hero.gold_gp.
- NEVER modifies vendor/nat20/.
"""
from __future__ import annotations

import random
import secrets
import time
import uuid
from typing import Any

from .inventory import CATALOG, InventoryEngine, Item
from .storage import dump

GRID_W = 16
GRID_H = 12

SPELL_ZONE_SPECS: dict[str, dict[str, Any]] = {
    'web': {'name': 'Паутина', 'radius_ft': 10, 'difficult': True, 'obscured': False, 'damage': '', 'duration': 10, 'color': 'web'},
    'grease': {'name': 'Жир', 'radius_ft': 5, 'difficult': True, 'obscured': False, 'damage': '', 'duration': 10, 'color': 'grease'},
    'fog-cloud': {'name': 'Туманное облако', 'radius_ft': 10, 'difficult': False, 'obscured': True, 'damage': '', 'duration': 10, 'color': 'fog'},
    'darkness': {'name': 'Тьма', 'radius_ft': 10, 'difficult': False, 'obscured': True, 'damage': '', 'duration': 10, 'color': 'darkness'},
    'spirit-guardians': {'name': 'Духовные стражи', 'radius_ft': 15, 'difficult': True, 'obscured': False, 'damage': '3d8', 'duration': 10, 'color': 'radiant'},
}

BIOME_PROPS: dict[str, list[dict[str, Any]]] = {
    'tavern': [
        {'id': 'pillar-1', 'kind': 'pillar', 'label': 'Дубовый столб', 'x': 5, 'y': 4, 'blocks_los': True, 'cover': 'half'},
        {'id': 'pillar-2', 'kind': 'pillar', 'label': 'Дубовый столб', 'x': 10, 'y': 7, 'blocks_los': True, 'cover': 'half'},
        {'id': 'barrel-1', 'kind': 'barrel', 'label': 'Бочка крепкого эля', 'x': 8, 'y': 4, 'hp': 5, 'explodes': True},
        {'id': 'barrel-2', 'kind': 'barrel', 'label': 'Бочка масла', 'x': 9, 'y': 4, 'hp': 5, 'explodes': True},
        {'id': 'fire-1', 'kind': 'fire', 'label': 'Очаг', 'x': 13, 'y': 2, 'damage': '1d6'},
        {'id': 'diff-1', 'kind': 'difficult', 'label': 'Разбитые столы', 'x': 7, 'y': 7},
        {'id': 'chest-1', 'kind': 'chest', 'label': 'Касса трактира', 'x': 14, 'y': 5, 'loot_gp': 18},
    ],
    'dungeon': [
        {'id': 'pillar-1', 'kind': 'pillar', 'label': 'Каменная колонна', 'x': 4, 'y': 3, 'blocks_los': True, 'cover': 'three_quarters'},
        {'id': 'pillar-2', 'kind': 'pillar', 'label': 'Каменная колонна', 'x': 11, 'y': 8, 'blocks_los': True, 'cover': 'three_quarters'},
        {'id': 'barrel-1', 'kind': 'barrel', 'label': 'Бочка смолы', 'x': 7, 'y': 5, 'hp': 5, 'explodes': True},
        {'id': 'trap-1', 'kind': 'trap', 'label': 'Нажимная плита', 'x': 9, 'y': 6, 'dc': 13, 'damage': '2d6'},
        {'id': 'door-1', 'kind': 'door', 'label': 'Тяжёлая дверь', 'x': 14, 'y': 6, 'closed': True, 'blocks_los': True},
        {'id': 'chest-1', 'kind': 'chest', 'label': 'Сундук стража', 'x': 13, 'y': 2, 'loot_gp': 35},
    ],
    'forest': [
        {'id': 'pillar-1', 'kind': 'pillar', 'label': 'Вековой дуб', 'x': 6, 'y': 3, 'blocks_los': True, 'cover': 'three_quarters'},
        {'id': 'pillar-2', 'kind': 'pillar', 'label': 'Валун во мху', 'x': 10, 'y': 6, 'blocks_los': True, 'cover': 'half'},
        {'id': 'fire-1', 'kind': 'fire', 'label': 'Походный костёр', 'x': 7, 'y': 6, 'damage': '1d6'},
        {'id': 'barrel-1', 'kind': 'barrel', 'label': 'Бочка с маслом у обоза', 'x': 8, 'y': 6, 'hp': 5, 'explodes': True},
        {'id': 'diff-1', 'kind': 'difficult', 'label': 'Топь и корни', 'x': 5, 'y': 8},
        {'id': 'diff-2', 'kind': 'difficult', 'label': 'Густой кустарник', 'x': 11, 'y': 4},
    ],
    'default': [
        {'id': 'pillar-1', 'kind': 'pillar', 'label': 'Каменное укрытие', 'x': 5, 'y': 5, 'blocks_los': True, 'cover': 'half'},
        {'id': 'pillar-2', 'kind': 'pillar', 'label': 'Обломок стены', 'x': 10, 'y': 6, 'blocks_los': True, 'cover': 'three_quarters'},
        {'id': 'barrel-1', 'kind': 'barrel', 'label': 'Бочка масла', 'x': 8, 'y': 5, 'hp': 5, 'explodes': True},
        {'id': 'diff-1', 'kind': 'difficult', 'label': 'Обломки', 'x': 7, 'y': 8},
        {'id': 'chest-1', 'kind': 'chest', 'label': 'Тайник', 'x': 13, 'y': 3, 'loot_gp': 22},
    ],
}

SHOP_CATALOG_DEFAULT = [
    {'id': 'healing_potion', 'catalog': 'healing_potion', 'name': 'Лечебное зелье (2d4+2)', 'kind': 'consumable', 'price_gp': 50, 'desc': 'Восстанавливает 2d4+2 хитов.'},
    {'id': 'greater_healing_potion', 'catalog': '', 'name': 'Большое лечебное зелье (4d4+4)', 'kind': 'consumable', 'price_gp': 150, 'desc': 'Восстанавливает 4d4+4 хитов.'},
    {'id': 'antitoxin', 'catalog': '', 'name': 'Противоядие', 'kind': 'consumable', 'price_gp': 50, 'desc': 'Преимущество на спасброски от яда на 1 час.'},
    {'id': 'scroll_shield', 'catalog': '', 'name': 'Свиток «Щит»', 'kind': 'consumable', 'price_gp': 75, 'desc': 'Одноразовая реакция +5 к КД.'},
    {'id': 'scroll_magic_missile', 'catalog': '', 'name': 'Свиток «Волшебная стрела»', 'kind': 'consumable', 'price_gp': 85, 'desc': '3 гарантированные стрелы по 1d4+1.'},
    {'id': 'rations', 'catalog': 'rations', 'name': 'Дорожный паёк', 'kind': 'consumable', 'price_gp': 1, 'desc': 'Суточный рацион для отдыха.'},
    {'id': 'rope', 'catalog': 'rope', 'name': 'Верёвка 50 футов', 'kind': 'gear', 'price_gp': 1, 'desc': 'Крепкая пеньковая верёвка.'},
    {'id': 'dagger', 'catalog': 'dagger', 'name': 'Кинжал', 'kind': 'weapon', 'price_gp': 2, 'desc': 'Лёгкое фехтовальное оружие (1d4).'},
    {'id': 'shield', 'catalog': 'shield', 'name': 'Щит (+2 КД)', 'kind': 'armor', 'price_gp': 10, 'desc': 'Добавляет +2 к Классу Доспеха.'},
]

# Accept legacy dashed ids gracefully
_SHOP_ALIAS = {
    'healing-potion': 'healing_potion',
    'greater-healing-potion': 'greater_healing_potion',
    'scroll-shield': 'scroll_shield',
    'scroll-magic-missile': 'scroll_magic_missile',
}

_MINDLESS_KW = ('skeleton', 'zombie', 'ghoul', 'spider', 'rat', 'wolf', 'bear', 'ooze', 'golem', 'скелет', 'зомби', 'упырь', 'паук', 'крыс', 'волк', 'медвед')


def _roll_d(count: int, sides: int) -> tuple[list[int], int]:
    rolls = [random.randint(1, sides) for _ in range(max(1, count))]
    return rolls, sum(rolls)


def _biome_key_for_map(map_url: str) -> str:
    m = str(map_url or '').lower()
    if 'tavern' in m or 'inn' in m:
        return 'tavern'
    if any(k in m for k in ('dungeon', 'crypt', 'cave', 'ruins')):
        return 'dungeon'
    if any(k in m for k in ('forest', 'bridge', 'road')):
        return 'forest'
    return 'default'


def generate_biome_props(map_url: str = '') -> list[dict[str, Any]]:
    key = _biome_key_for_map(map_url)
    base = BIOME_PROPS.get(key) or BIOME_PROPS['default']
    return [dict(item, active=True) for item in base]


def _bresenham(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    cells: list[tuple[int, int]] = []
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    x, y = x0, y0
    while True:
        cells.append((x, y))
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy
    return cells


def compute_cover_between(props: list[dict[str, Any]], a: tuple[int, int], b: tuple[int, int]) -> dict[str, Any]:
    line = _bresenham(int(a[0]), int(a[1]), int(b[0]), int(b[1]))
    inner = line[1:-1]
    best = 'none'
    ac_bonus = 0
    blockers: list[str] = []
    rank = {'none': 0, 'half': 1, 'three_quarters': 2, 'total': 3}
    for cx, cy in inner:
        for pr in props:
            if not pr.get('active', True):
                continue
            if int(pr.get('x', -1)) != cx or int(pr.get('y', -1)) != cy:
                continue
            if pr.get('kind') == 'door' and pr.get('closed'):
                best = 'total'
                ac_bonus = 99
                blockers.append(str(pr.get('label') or 'Дверь'))
            elif pr.get('blocks_los'):
                cov = str(pr.get('cover') or 'half')
                if rank.get(cov, 0) > rank.get(best, 0):
                    best = cov
                    ac_bonus = 5 if cov == 'three_quarters' else 2
                blockers.append(str(pr.get('label') or 'Укрытие'))
    return {'cover': best, 'ac_bonus': ac_bonus, 'blocked_by': blockers, 'cells': line}


def classify_enemy_archetype(name: str) -> str:
    n = str(name or '').lower()
    if any(k in n for k in ('captain', 'boss', 'leader', 'lord', 'главар', 'босс', 'капитан', 'архивар')):
        return 'boss'
    if any(k in n for k in ('mage', 'wizard', 'cultist fanatic', 'shaman', 'фанатик', 'маг', 'жрец', 'шаман')):
        return 'caster'
    if any(k in n for k in ('archer', 'ranger', 'scout', 'лучник', 'арбалет', 'стрелок')):
        return 'archer'
    if any(k in n for k in ('goblin', 'kobold', 'rogue', 'assassin', 'гоблин', 'кобольд', 'убийц', 'плут')):
        return 'skirmisher'
    return 'brute'


def _combat_actors(st: dict[str, Any]) -> list[dict[str, Any]]:
    nat = st.get('nat20') or {}
    combat = nat.get('combat') if isinstance(nat.get('combat'), dict) else None
    if not combat:
        return []
    view = combat.get('view') if isinstance(combat.get('view'), dict) else {}
    tracked = view.get('tracked_hp') if isinstance(view.get('tracked_hp'), dict) else {}
    dead = set(view.get('dead_ids') or [])
    enc_ids = set(view.get('encounter_ids') or [])
    init = view.get('initiative') if isinstance(view.get('initiative'), list) else []
    actors: list[dict[str, Any]] = []
    if init:
        for row in init:
            if not isinstance(row, dict):
                continue
            eid = str(row.get('entity_id') or row.get('id') or '')
            if not eid:
                continue
            hp_cur = int(tracked.get(eid) if eid in tracked else (row.get('hp_current') or 0))
            if eid in dead:
                hp_cur = 0
            hp_max = int(row.get('hp_max') or max(1, hp_cur))
            pos = row.get('position') or [0, 0, 0]
            if isinstance(pos, dict):
                pos = [int(pos.get('x', 0)), int(pos.get('y', 0)), int(pos.get('z', 0))]
            actors.append({
                'id': eid,
                'kind': 'enemy' if (eid in enc_ids or eid != 'hero') else 'hero',
                'name': str(row.get('name') or eid),
                'hp': {'current': hp_cur, 'max': hp_max},
                'position': pos,
            })
        return actors
    # Fallback for test fixtures that seed runtime.actors directly
    return list(((nat.get('runtime') or {}).get('actors')) or combat.get('actors') or [])


def _is_combat_active(st: dict[str, Any]) -> bool:
    nat = st.get('nat20') or {}
    combat = nat.get('combat')
    if not isinstance(combat, dict) or not combat:
        return False
    if combat.get('active') is False:
        return False
    view = combat.get('view')
    if isinstance(view, dict) and view.get('ended'):
        return False
    return True


def evaluate_enemy_morale(actors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for a in actors:
        if not isinstance(a, dict) or a.get('kind') not in ('enemy', 'monster', 'hostile'):
            continue
        hp = int(((a.get('hp') or {}).get('current')) if isinstance(a.get('hp'), dict) else (a.get('hp_current') or 0))
        max_hp = int(((a.get('hp') or {}).get('max')) if isinstance(a.get('hp'), dict) else (a.get('hp_max') or 1))
        if hp <= 0 or max_hp <= 0:
            continue
        name = str(a.get('name') or a.get('id') or '')
        if any(kw in name.lower() for kw in _MINDLESS_KW):
            continue
        ratio = hp / float(max_hp)
        if ratio <= 0.30:
            out.append({
                'id': str(a.get('id') or ''),
                'name': name,
                'hp': hp,
                'max_hp': max_hp,
                'archetype': classify_enemy_archetype(name),
                'morale': 'broken' if ratio <= 0.25 else 'shaken',
                'hint': 'Готов сдаться или бежать — можно попробовать мирный выход!',
            })
    return out


def _sync_wallet_cp(st: dict[str, Any]) -> InventoryEngine:
    """Load real InventoryEngine (state['economy']) and keep wallet_cp synced with hero.gold_gp."""
    eng = InventoryEngine(st)
    hero = st.setdefault('hero', {})
    hero_cp = int(round(float(hero.get('gold_gp') or 0) * 100))
    if eng.data.wallet_cp == 0 and hero_cp > 0:
        eng.data.wallet_cp = hero_cp
    return eng


def _flush_economy(eng: InventoryEngine, st: dict[str, Any]) -> float:
    eng.flush()
    gp = round(eng.data.wallet_cp / 100.0, 2)
    st.setdefault('hero', {})['gold_gp'] = gp
    return gp


def _grant_economy_item(eng: InventoryEngine, *, item_id: str, name: str, kind: str, qty: int, price_gp: float, source: str) -> None:
    cat_key = item_id if item_id in CATALOG else ''
    item_type = kind if kind in ('weapon', 'armor', 'consumable', 'ammunition', 'gear') else 'gear'
    # Stack into an existing matching hero item if possible
    for existing in eng.data.items:
        if existing.owner == 'hero' and (
            (cat_key and existing.catalog == cat_key)
            or (not cat_key and existing.name == name and existing.type == item_type)
        ):
            existing.quantity += qty
            return
    if cat_key:
        meta = dict(CATALOG[cat_key])
        eng.data.items.append(Item(
            id=str(uuid.uuid4()),
            catalog=cat_key,
            quantity=qty,
            owner='hero',
            source=source,
            **meta,
        ))
    else:
        eng.data.items.append(Item(
            id=str(uuid.uuid4()),
            catalog=item_id[:80],
            name=name[:120],
            type=item_type,
            quantity=qty,
            weight_centilb=50,
            value_cp=max(1, int(round(float(price_gp or 1) * 100))),
            owner='hero',
            source=source,
        ))


def ensure_tactics_state(st: dict[str, Any]) -> dict[str, Any]:
    tac = st.get('tactics')
    if not isinstance(tac, dict):
        tac = {}
        st['tactics'] = tac
    if not isinstance(tac.get('props'), list):
        tac['props'] = generate_biome_props(str(st.get('active_combat_map') or ''))
    if not isinstance(tac.get('spell_zones'), list):
        tac['spell_zones'] = []
    tac.setdefault('reaction_used', False)
    if not isinstance(tac.get('pending_loot'), list):
        tac['pending_loot'] = []
    if not isinstance(tac.get('shop'), dict):
        tac['shop'] = {
            'active': False,
            'merchant_name': '',
            'location': '',
            'discount_pct': 0,
            'haggled': False,
            'stock': [dict(item) for item in SHOP_CATALOG_DEFAULT],
        }
    else:
        tac['shop'].setdefault('stock', [dict(item) for item in SHOP_CATALOG_DEFAULT])
        tac['shop'].setdefault('discount_pct', 0)
        tac['shop'].setdefault('haggled', False)
    return tac


def _is_shop_available(st: dict[str, Any]) -> tuple[bool, str]:
    """Trading is ONLY allowed outside combat when a real merchant is present in the current scene."""
    if _is_combat_active(st):
        return False, ''
    cur_loc = str(((st.get('director') or {}).get('scene') or {}).get('location') or st.get('location') or '').strip().lower()
    tac_shop = ((st.get('tactics') or {}).get('shop')) if isinstance((st.get('tactics') or {}).get('shop'), dict) else {}
    if tac_shop.get('active'):
        sh_loc = str(tac_shop.get('location') or '').strip().lower()
        if not sh_loc or not cur_loc or sh_loc == cur_loc:
            return True, str(tac_shop.get('merchant_name') or 'Торговец')
    # Also check real InventoryEngine merchants registered in this location
    for m in ((st.get('economy') or {}).get('merchants') or []):
        if isinstance(m, dict) and m.get('available', True):
            mloc = str(m.get('location') or '').strip().lower()
            if not cur_loc or not mloc or mloc == cur_loc:
                return True, str(m.get('name') or 'Торговец')
    return False, ''


def get_tactics_snapshot(store, campaign_id: str) -> dict[str, Any]:
    with store.connection(False) as db:
        camp = store.campaign(campaign_id, db)
        st = camp.get('state') or {}
    st_copy = dict(st)
    tac = ensure_tactics_state(st_copy)
    in_combat = _is_combat_active(st)
    actors = _combat_actors(st) if in_combat else []
    morale = evaluate_enemy_morale(actors) if in_combat else []
    eng = _sync_wallet_cp(st_copy)
    gold_gp = round(eng.data.wallet_cp / 100.0, 2)
    shop_ok, shop_merchant = _is_shop_available(st)
    available_reactions = []
    if in_combat and not tac.get('reaction_used'):
        available_reactions.append({'id': 'shield', 'name': 'Щит (+5 КД)', 'desc': 'До начала следующего хода (+5 КД в Nat20).'})
        available_reactions.append({'id': 'opportunity_attack', 'name': 'Атака по возможности', 'desc': 'Удар по отходящему врагу.'})
        available_reactions.append({'id': 'counterspell', 'name': 'Контрзаклинание', 'desc': 'Прервать заклинание врага.'})
    return {
        'in_combat': in_combat,
        'props': tac['props'],
        'spell_zones': tac['spell_zones'],
        'reaction_used': bool(tac.get('reaction_used')),
        'available_reactions': available_reactions,
        'morale_alerts': morale,
        'pending_loot': tac['pending_loot'],
        'gold_gp': gold_gp,
        'shop_available': shop_ok,
        'shop': dict(tac['shop'], merchant_name=shop_merchant or tac['shop'].get('merchant_name') or ''),
    }


def _apply_combat_hp_delta(st: dict[str, Any], entity_id: str, delta: int) -> tuple[int, int] | None:
    """Apply real HP change to Nat20 combat tracked_hp + python_hp_overrides (replay-safe)."""
    nat = st.get('nat20')
    if not isinstance(nat, dict):
        return None
    combat = nat.get('combat')
    if not isinstance(combat, dict):
        return None
    view = combat.setdefault('view', {})
    tracked = view.setdefault('tracked_hp', {})
    init = view.get('initiative') if isinstance(view.get('initiative'), list) else []
    dead = list(view.get('dead_ids') or [])

    cur_hp = tracked.get(entity_id)
    if cur_hp is None:
        for row in init:
            if isinstance(row, dict) and row.get('entity_id') == entity_id:
                cur_hp = row.get('hp_current')
                break
    if cur_hp is None and entity_id == 'hero':
        cur_hp = (st.get('hero') or {}).get('hp', 10)
    if cur_hp is None:
        return None

    before = int(cur_hp)
    after = max(0, before + int(delta))
    tracked[entity_id] = after
    if after == 0 and entity_id not in dead:
        dead.append(entity_id)
        view['dead_ids'] = dead
    for row in init:
        if isinstance(row, dict) and row.get('entity_id') == entity_id:
            row['hp_current'] = after
    if entity_id == 'hero' and isinstance(st.get('hero'), dict):
        st['hero']['hp'] = after
        if isinstance(nat.get('hero'), dict):
            nat['hero']['hp_current'] = after

    _cl = len(combat.get('commands') or [])
    if combat.get('python_overrides_at_cmd') != _cl:
        combat['python_hp_overrides'] = {}
        combat['python_ac_overrides'] = {}
    combat.setdefault('python_hp_overrides', {})[entity_id] = after
    combat['python_overrides_at_cmd'] = _cl
    return before, after


def interact_prop(store, campaign_id: str, prop_id: str, action: str = 'use') -> dict[str, Any]:
    """Interact with a tactical prop; barrels and traps apply real HP damage in Nat20 combat."""
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        tac = ensure_tactics_state(st)
        props = tac['props']
        target = next((p for p in props if p.get('id') == prop_id), None)
        if not target:
            raise KeyError('Объект на карте не найден.')

        kind = target.get('kind')
        result: dict[str, Any] = {'prop_id': prop_id, 'kind': kind, 'summary': '', 'chain': [], 'affected': []}

        if kind == 'door':
            closed = not bool(target.get('closed', True))
            target['closed'] = closed
            target['blocks_los'] = closed
            result['summary'] = f"{target.get('label')}: {'закрыта' if closed else 'открыта'}."
        elif kind == 'chest':
            if not target.get('active', True):
                result['summary'] = 'Сундук уже пуст.'
            else:
                target['active'] = False
                gp = int(target.get('loot_gp') or 20)
                eng = _sync_wallet_cp(st)
                eng.data.wallet_cp += gp * 100
                new_gp = _flush_economy(eng, st)
                result['summary'] = f"Вскрыт «{target.get('label')}»: найдено {gp} зм (кошелёк: {new_gp:g} зм)!"
                result['gold_gained'] = gp
        elif kind == 'trap':
            if not target.get('active', True):
                result['summary'] = 'Ловушка уже обезврежена.'
            else:
                d20 = random.randint(1, 20)
                dc = int(target.get('dc') or 13)
                target['active'] = False
                if d20 + 2 >= dc:
                    result['summary'] = f"Ловушка обезврежена (d20={d20}+2 против Сл {dc})!"
                    result['success'] = True
                else:
                    rolls, dmg = _roll_d(2, 6)
                    hp_ch = _apply_combat_hp_delta(st, 'hero', -dmg)
                    if hp_ch is None and isinstance(st.get('hero'), dict):
                        cur = int(st['hero'].get('hp') or 10)
                        st['hero']['hp'] = max(0, cur - dmg)
                        hp_ch = (cur, st['hero']['hp'])
                    result['summary'] = f"Ловушка сработала (d20={d20}+2 против Сл {dc})! Урон герою: {dmg} ({rolls})."
                    result['damage'] = dmg
                    result['success'] = False
                    if hp_ch:
                        result['affected'].append({'id': 'hero', 'before_hp': hp_ch[0], 'after_hp': hp_ch[1], 'damage': dmg})
        elif kind == 'barrel' or action == 'detonate':
            queue = [target]
            exploded_ids: set[str] = set()
            total_dmg = 0
            while queue:
                cur = queue.pop(0)
                if cur['id'] in exploded_ids or not cur.get('active', True):
                    continue
                exploded_ids.add(cur['id'])
                cur['active'] = False
                rolls, dmg = _roll_d(3, 6)
                total_dmg += dmg
                result['chain'].append({'id': cur['id'], 'label': cur.get('label'), 'x': cur['x'], 'y': cur['y'], 'damage': dmg, 'rolls': rolls})
                # Apply real fire damage to actors within 10 ft (<= 2 cells)
                for actor in _combat_actors(st):
                    pos = actor.get('position') or [0, 0, 0]
                    ax, ay = int(pos[0]), int(pos[1])
                    if max(abs(ax - int(cur['x'])), abs(ay - int(cur['y']))) <= 2 and actor['hp']['current'] > 0:
                        hp_ch = _apply_combat_hp_delta(st, actor['id'], -dmg)
                        if hp_ch:
                            result['affected'].append({'id': actor['id'], 'name': actor['name'], 'before_hp': hp_ch[0], 'after_hp': hp_ch[1], 'damage': dmg})
                for other in props:
                    if other.get('active', True) and other.get('explodes') and other['id'] not in exploded_ids:
                        dist = max(abs(int(other['x']) - int(cur['x'])), abs(int(other['y']) - int(cur['y'])))
                        if dist <= 2:
                            queue.append(other)
            result['damage'] = total_dmg
            hit_str = (
                ' Задеты: ' + ', '.join(f"{a['name']} ({a['before_hp']}→{a['after_hp']} HP)" for a in result['affected']) + '.'
                if result['affected'] else ''
            )
            result['summary'] = (
                f"Взрыв! Сдетонировало бочек: {len(result['chain'])}, урон огнём в радиусе 10 фт: {total_dmg}!{hit_str}"
                if result['chain'] else 'Бочка уже уничтожена.'
            )
        else:
            result['summary'] = f"Взаимодействие с объектом «{target.get('label')}»."

        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
        return result


def place_spell_zone(store, campaign_id: str, spell_id: str, x: int, y: int) -> dict[str, Any]:
    spec = SPELL_ZONE_SPECS.get(str(spell_id or '').lower())
    if not spec:
        raise ValueError('Неизвестная зона заклинания.')
    cx = max(0, min(GRID_W - 1, int(x)))
    cy = max(0, min(GRID_H - 1, int(y)))
    zone = {
        'id': 'zone-' + secrets.token_hex(4),
        'spell_id': str(spell_id).lower(),
        'name': spec['name'],
        'x': cx,
        'y': cy,
        'radius_ft': spec['radius_ft'],
        'difficult': spec['difficult'],
        'obscured': spec['obscured'],
        'damage': spec['damage'],
        'rounds_left': spec['duration'],
        'color': spec['color'],
    }
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        tac = ensure_tactics_state(st)
        tac['spell_zones'] = (tac['spell_zones'] + [zone])[-6:]
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return zone


def activate_reaction(store, campaign_id: str, reaction_id: str) -> dict[str, Any]:
    """Activate a combat reaction; Shield writes directly into nat20.combat.python_ac_overrides (replay-safe)."""
    rid = str(reaction_id or '').strip().lower()
    if rid == 'reset':
        with store.connection(True) as db:
            camp = store.campaign(campaign_id, db)
            st = camp['state']
            tac = ensure_tactics_state(st)
            tac['reaction_used'] = False
            db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
        return {'reaction_used': False, 'summary': 'Реакция восстановлена.'}

    allowed = {
        'shield': ('Щит (+5 КД)', 'Магический барьер вспыхивает вокруг героя: +5 к КД до следующего хода.'),
        'opportunity_attack': ('Атака по возможности', 'Молниеносный удар вдогонку отходящему противнику!'),
        'counterspell': ('Контрзаклинание', 'Заклинание противника рассеивается в воздухе.'),
    }
    if rid not in allowed:
        raise ValueError('Неизвестная реакция.')
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        tac = ensure_tactics_state(st)
        if tac.get('reaction_used'):
            raise ValueError('Реакция уже использована в этом раунде.')
        tac['reaction_used'] = True
        new_ac = None
        if rid == 'shield':
            hero = st.setdefault('hero', {})
            buffs = st.setdefault('combat_spell_buffs', {})
            prev_bonus = int(buffs.get('shield') or 0)
            delta = max(0, 5 - prev_bonus)
            buffs['shield'] = 5
            new_ac = int(hero.get('ac') or 10) + delta
            hero['ac'] = new_ac
            combat = (st.get('nat20') or {}).get('combat')
            if isinstance(combat, dict):
                _cl = len(combat.get('commands') or [])
                if combat.get('python_overrides_at_cmd') != _cl:
                    combat['python_hp_overrides'] = {}
                    combat['python_ac_overrides'] = {}
                combat.setdefault('python_ac_overrides', {})['hero'] = new_ac
                combat['python_overrides_at_cmd'] = _cl
                for row in ((combat.get('view') or {}).get('initiative') or []):
                    if isinstance(row, dict) and row.get('entity_id') == 'hero' and row.get('ac') is not None:
                        row['ac'] = int(row['ac']) + delta
            # Spend 1st-level slot if caster has slots
            from .combat_spells import get_hero_spellcasting
            sc = get_hero_spellcasting(st)
            rem1 = int(((sc.get('slots_remaining') or {}).get('1')) or 0)
            if rem1 > 0:
                used = st.setdefault('spell_slots_used', {})
                used['1'] = int(used.get('1') or 0) + 1
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    title, desc = allowed[rid]
    if new_ac is not None:
        desc += f' (текущий КД: {new_ac}).'
    return {'reaction_used': True, 'reaction': rid, 'title': title, 'ac': new_ac, 'summary': desc}


def generate_combat_loot(store, campaign_id: str, enemies_count: int = 1) -> list[dict[str, Any]]:
    cnt = max(1, min(8, int(enemies_count or 1)))
    loot = [
        {'id': 'loot-gp-' + secrets.token_hex(3), 'kind': 'gold', 'name': f'Кошель монет ({cnt * 12} зм)', 'amount': cnt * 12},
        {'id': 'loot-pot-' + secrets.token_hex(3), 'kind': 'item', 'item_id': 'healing_potion', 'name': 'Лечебное зелье', 'qty': 1, 'price_gp': 50},
    ]
    if cnt >= 2:
        loot.append({'id': 'loot-scr-' + secrets.token_hex(3), 'kind': 'item', 'item_id': 'scroll_shield', 'name': 'Свиток «Щит»', 'qty': 1, 'price_gp': 75})
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        tac = ensure_tactics_state(st)
        tac['pending_loot'] = loot
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return loot


def claim_combat_loot(store, campaign_id: str, *, loot_id: str = '', claim_all: bool = False) -> dict[str, Any]:
    """Transfer claimed loot directly into real InventoryEngine (state['economy']) + hero.gold_gp."""
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        tac = ensure_tactics_state(st)
        pending = list(tac.get('pending_loot') or [])
        eng = _sync_wallet_cp(st)
        if not pending:
            return {'claimed': [], 'remaining': [], 'gold_gp': round(eng.data.wallet_cp / 100.0, 2)}

        claimed = []
        remaining = []
        for entry in pending:
            if claim_all or entry.get('id') == loot_id:
                claimed.append(entry)
                if entry.get('kind') == 'gold':
                    eng.data.wallet_cp += int(round(float(entry.get('amount') or 0) * 100))
                else:
                    iid = _SHOP_ALIAS.get(str(entry.get('item_id') or ''), str(entry.get('item_id') or 'loot_item'))
                    _grant_economy_item(
                        eng,
                        item_id=iid,
                        name=str(entry.get('name') or 'Трофей'),
                        kind='consumable',
                        qty=int(entry.get('qty') or 1),
                        price_gp=float(entry.get('price_gp') or 10),
                        source='Трофей боя',
                    )
            else:
                remaining.append(entry)
        new_gp = _flush_economy(eng, st)
        tac['pending_loot'] = remaining
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return {'claimed': claimed, 'remaining': remaining, 'gold_gp': new_gp}


def resolve_peaceful_combat_exit(
    store,
    campaign_id: str,
    method: str,
    *,
    bribe_gp: int = 25,
) -> dict[str, Any]:
    """Trusted procedure closing Nat20 combat cleanly (nat20['combat'] = None, matching combat_spells.py)."""
    m = str(method or '').strip().lower()
    if m not in ('flight', 'parley', 'intimidate', 'bribe', 'surrender'):
        raise ValueError('Неизвестный способ мирного выхода из боя.')

    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        nat = st.setdefault('nat20', {})
        tac = ensure_tactics_state(st)
        eng = _sync_wallet_cp(st)
        cur_gp = round(eng.data.wallet_cp / 100.0, 2)

        success = False
        roll_info = None
        summary = ''

        if m == 'bribe':
            cost = max(5, int(bribe_gp or 25))
            cost_cp = cost * 100
            if eng.data.wallet_cp < cost_cp:
                raise ValueError(f'Недостаточно золота для подкупа (нужно {cost} зм, есть {cur_gp:g} зм).')
            eng.data.wallet_cp -= cost_cp
            _flush_economy(eng, st)
            success = True
            summary = f'Вы бросаете кошель с {cost} зм. Враги переглядываются, хватают монеты и расступаются — бой окончен без крови.'
        elif m == 'surrender':
            success = True
            summary = 'Враги опускают оружие и сдаются! Бой завершён — можно допросить пленных или отпустить их.'
        else:
            d20 = random.randint(1, 20)
            mod = 2
            dc = 12 if m == 'flight' else 13
            actors = _combat_actors(st)
            if m == 'intimidate' and evaluate_enemy_morale(actors):
                mod += 3
            total = d20 + mod
            success = total >= dc
            labels = {'flight': 'Бегство', 'parley': 'Переговоры', 'intimidate': 'Запугивание'}
            roll_info = {'label': labels[m], 'd20': d20, 'mod': mod, 'total': total, 'dc': dc, 'success': success}
            if success:
                outcomes = {
                    'flight': f'Успех ({d20}+{mod}={total} vs Сл {dc})! Вы отрываетесь от преследователей и выходите из боя.',
                    'parley': f'Успех ({d20}+{mod}={total} vs Сл {dc})! Противники выслушивают ваш довод и опускают оружие.',
                    'intimidate': f'Успех ({d20}+{mod}={total} vs Сл {dc})! Враги пугаются и отступают с поля боя.',
                }
                summary = outcomes[m]
            else:
                summary = f'Провал ({d20}+{mod}={total} vs Сл {dc}): враги не поддаются — бой продолжается!'

        if success:
            # Close Nat20 combat cleanly (identical contract to combat_spells.py:1043-1047)
            if isinstance(nat.get('hero'), dict) and isinstance(st.get('hero'), dict):
                nat['hero']['hp_current'] = int(st['hero'].get('hp') or nat['hero'].get('hp_current') or 1)
            nat['combat'] = None
            st.pop('combat_spell_buffs', None)
            tac['spell_zones'] = []
            tac['reaction_used'] = False
            tac['last_combat_exit'] = {'method': m, 'at': round(time.time(), 1)}
            from .director import ensure_director_state, save_director_memory
            d = ensure_director_state(st)
            if d['scene'].get('mood') == 'battle':
                d['scene']['mood'] = 'tension'
            save_director_memory(
                db, campaign_id,
                entity_name='Бой',
                summary=f'Схватка завершена мирно ({m}): {summary[:140]}',
                location=str(d['scene'].get('location') or st.get('location') or ''),
                kind='director_fact',
                importance=7,
            )

        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return {'status': 'exited' if success else 'failed', 'method': m, 'success': success, 'roll': roll_info, 'summary': summary}


def _require_merchant(st: dict[str, Any]) -> None:
    ok, _ = _is_shop_available(st)
    if not ok:
        raise ValueError('Рядом нет торговца. Сначала найдите лавку или обратитесь к купцу в сцене.')


def haggle_shop(store, campaign_id: str) -> dict[str, Any]:
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        _require_merchant(st)
        tac = ensure_tactics_state(st)
        shop = tac['shop']
        if shop.get('haggled'):
            return {'already': True, 'discount_pct': shop.get('discount_pct', 0), 'summary': 'Вы уже торговались с этим лавочником.'}
        d20 = random.randint(1, 20)
        mod = 2
        total = d20 + mod
        shop['haggled'] = True
        if total >= 13:
            shop['discount_pct'] = 15
            summary = f'Удачный торг (d20={d20}+{mod}={total} vs Сл 13)! Скидка 15% на весь ассортимент.'
            ok = True
        else:
            shop['discount_pct'] = 0
            summary = f'Торговец качает головой (d20={d20}+{mod}={total} vs Сл 13). Цены остаются прежними.'
            ok = False
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return {'success': ok, 'discount_pct': shop['discount_pct'], 'd20': d20, 'total': total, 'summary': summary}


def shop_buy_item(store, campaign_id: str, item_id: str, qty: int = 1) -> dict[str, Any]:
    """Purchase an item into real InventoryEngine (state['economy']) with trade_offers audit log."""
    count = max(1, min(20, int(qty or 1)))
    norm_id = _SHOP_ALIAS.get(str(item_id or ''), str(item_id or ''))
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        _require_merchant(st)
        tac = ensure_tactics_state(st)
        shop = tac['shop']
        row = next((x for x in shop['stock'] if x['id'] == norm_id or _SHOP_ALIAS.get(x['id']) == norm_id), None)
        if not row:
            raise KeyError('Товар не найден.')
        disc = float(shop.get('discount_pct') or 0) / 100.0
        unit_price = max(0.5, round(float(row['price_gp']) * (1.0 - disc), 2))
        total_price = round(unit_price * count, 2)
        total_cp = int(round(total_price * 100))

        eng = _sync_wallet_cp(st)
        if eng.data.wallet_cp < total_cp:
            gp = round(eng.data.wallet_cp / 100.0, 2)
            raise ValueError(f'Недостаточно золота: нужно {total_price:g} зм, у вас {gp:g} зм.')
        eng.data.wallet_cp -= total_cp
        _grant_economy_item(
            eng,
            item_id=row['id'],
            name=row['name'],
            kind=row.get('kind') or 'gear',
            qty=count,
            price_gp=row['price_gp'],
            source=f"Покупка у торговца ({shop.get('merchant_name') or 'Лавка'})",
        )
        new_gp = _flush_economy(eng, st)

        db.execute(
            'INSERT INTO trade_offers(id,campaign,request_id,payload,status,expires,created) VALUES(?,?,?,?,?,?,?)',
            (
                'tr-' + secrets.token_hex(6),
                campaign_id,
                'buy-' + secrets.token_hex(6),
                dump({'op': 'buy', 'item_id': row['id'], 'qty': count, 'price_gp': total_price}),
                'applied',
                time.time() + 3600,
                time.time(),
            ),
        )
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return {'bought': row['name'], 'qty': count, 'paid_gp': total_price, 'gold_gp': new_gp}


def shop_sell_item(store, campaign_id: str, item_id: str, qty: int = 1) -> dict[str, Any]:
    """Sell an item from real InventoryEngine (state['economy']) with 50% payout + trade_offers audit."""
    count = max(1, min(20, int(qty or 1)))
    norm_id = _SHOP_ALIAS.get(str(item_id or ''), str(item_id or ''))
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        _require_merchant(st)
        eng = _sync_wallet_cp(st)
        idx = next(
            (i for i, it in enumerate(eng.data.items)
             if it.owner == 'hero' and it.quantity > 0 and (it.id == item_id or it.catalog == norm_id or it.catalog == item_id)),
            -1,
        )
        if idx < 0:
            raise KeyError('Предмет не найден в инвентаре.')
        it = eng.data.items[idx]
        sell_qty = min(it.quantity, count)
        payout_cp = max(50, int(round(it.value_cp * 0.5))) * sell_qty
        sold_name = it.name
        if it.quantity <= sell_qty:
            # Unequip if currently equipped
            for slot, eq_id in list(eng.data.equipment.items()):
                if eq_id == it.id:
                    del eng.data.equipment[slot]
            eng.data.items.pop(idx)
        else:
            it.quantity -= sell_qty
        eng.data.wallet_cp += payout_cp
        new_gp = _flush_economy(eng, st)
        payout_gp = round(payout_cp / 100.0, 2)

        db.execute(
            'INSERT INTO trade_offers(id,campaign,request_id,payload,status,expires,created) VALUES(?,?,?,?,?,?,?)',
            (
                'tr-' + secrets.token_hex(6),
                campaign_id,
                'sell-' + secrets.token_hex(6),
                dump({'op': 'sell', 'item_id': norm_id, 'qty': sell_qty, 'payout_gp': payout_gp}),
                'applied',
                time.time() + 3600,
                time.time(),
            ),
        )
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return {'sold': sold_name, 'qty': sell_qty, 'payout_gp': payout_gp, 'gold_gp': new_gp}
