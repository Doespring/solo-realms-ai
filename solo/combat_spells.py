"""Combat spells and cantrips engine for Solo Realms AI (r337).

Provides:
- Curated catalog of D&D 5e (2024) combat cantrips & spells (levels 0-3).
- Hero spellcasting extraction (ability, attack bonus, save DC, spell slots, known/prepared combat spells).
- Slot consumption & rest recovery (long rest + Warlock pact short rest).
- Honest combat spell resolution with 3D-dice payloads, map floating damage/heal, and victory rewards.
- Russian natural-language matcher for unified chat <-> tactical map combat.
"""
from __future__ import annotations

import re
import secrets
from typing import Any

# Full-caster spell slots by hero level (1..10)
FULL_CASTER_SLOTS: dict[int, dict[int, int]] = {
    1: {1: 2},
    2: {1: 3},
    3: {1: 4, 2: 2},
    4: {1: 4, 2: 3},
    5: {1: 4, 2: 3, 3: 2},
    6: {1: 4, 2: 3, 3: 3},
    7: {1: 4, 2: 3, 3: 3, 4: 1},
    8: {1: 4, 2: 3, 3: 3, 4: 2},
    9: {1: 4, 2: 3, 3: 3, 4: 3, 5: 1},
    10: {1: 4, 2: 3, 3: 3, 4: 3, 5: 2},
}

HALF_CASTER_SLOTS: dict[int, dict[int, int]] = {
    1: {1: 2},
    2: {1: 2},
    3: {1: 3},
    4: {1: 3},
    5: {1: 4, 2: 2},
    6: {1: 4, 2: 2},
    7: {1: 4, 2: 3},
    8: {1: 4, 2: 3},
    9: {1: 4, 2: 3, 3: 2},
    10: {1: 4, 2: 3, 3: 2},
}

PACT_CASTER_SLOTS: dict[int, dict[int, int]] = {
    1: {1: 1},
    2: {1: 2},
    3: {2: 2},
    4: {2: 2},
    5: {3: 2},
    6: {3: 2},
    7: {4: 2},
    8: {4: 2},
    9: {5: 2},
    10: {5: 2},
}

CLASS_SPELLCASTING: dict[str, tuple[str, str]] = {
    'wizard': ('intelligence', 'full'),
    'cleric': ('wisdom', 'full'),
    'druid': ('wisdom', 'full'),
    'bard': ('charisma', 'full'),
    'sorcerer': ('charisma', 'full'),
    'warlock': ('charisma', 'pact'),
    'paladin': ('charisma', 'half'),
    'ranger': ('wisdom', 'half'),
    'artificer': ('intelligence', 'half'),
}

# Fallback starter combat spells if a caster build has no explicit spells listed
DEFAULT_CLASS_COMBAT_SPELLS: dict[str, list[str]] = {
    'wizard': ['fire_bolt', 'ray_of_frost', 'magic_missile', 'shield'],
    'sorcerer': ['fire_bolt', 'ray_of_frost', 'chromatic_orb', 'shield'],
    'warlock': ['eldritch_blast', 'chill_touch', 'burning_hands'],
    'cleric': ['sacred_flame', 'toll_the_dead', 'guiding_bolt', 'cure_wounds', 'healing_word'],
    'druid': ['produce_flame', 'poison_spray', 'cure_wounds', 'healing_word', 'thunderwave'],
    'bard': ['vicious_mockery', 'healing_word', 'thunderwave'],
    'paladin': ['cure_wounds', 'bless'],
    'ranger': ['cure_wounds'],
    'artificer': ['fire_bolt', 'cure_wounds'],
}

ABILITY_SAVE_RU: dict[str, str] = {
    'strength': 'Сила',
    'dexterity': 'Ловкость',
    'constitution': 'Телосложение',
    'intelligence': 'Интеллект',
    'wisdom': 'Мудрость',
    'charisma': 'Харизма',
}

COMBAT_SPELLS: dict[str, dict[str, Any]] = {
    # --- Cantrips (Level 0) ---
    'sorcerous_burst': {
        'name': 'Чародейская вспышка',
        'level': 0,
        'mode': 'attack',
        'range_ft': 120,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 8,
        'damage_type': 'стихия',
        'classes': ['sorcerer'],
        'aliases': [r'чародейск\w*\s+вспышк\w*', r'sorcerous\s+burst'],
    },
    'fire_bolt': {
        'name': 'Огненный снаряд',
        'level': 0,
        'mode': 'attack',
        'range_ft': 120,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 10,
        'damage_type': 'огонь',
        'classes': ['wizard', 'sorcerer', 'artificer'],
        'aliases': [r'огненн\w*\s+снаряд\w*', r'фаерболт\w*', r'fire\s*bolt'],
    },
    'ray_of_frost': {
        'name': 'Луч холода',
        'level': 0,
        'mode': 'attack',
        'range_ft': 60,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 8,
        'damage_type': 'холод',
        'classes': ['wizard', 'sorcerer', 'artificer'],
        'aliases': [r'луч\w*\s+холод\w*', r'ray\s+of\s+frost'],
    },
    'eldritch_blast': {
        'name': 'Мистический заряд',
        'level': 0,
        'mode': 'attack',
        'range_ft': 120,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 10,
        'damage_type': 'силовое поле',
        'classes': ['warlock'],
        'aliases': [r'мистическ\w*\s+заряд\w*', r'потусторонн\w*\s+разряд\w*', r'eldritch\s+blast'],
    },
    'chill_touch': {
        'name': 'Леденящее прикосновение',
        'level': 0,
        'mode': 'attack',
        'range_ft': 5,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 10,
        'damage_type': 'некротический',
        'classes': ['wizard', 'sorcerer', 'warlock'],
        'aliases': [r'леденящ\w*\s+прикосновен\w*', r'chill\s+touch'],
    },
    'shocking_grasp': {
        'name': 'Электрошок',
        'level': 0,
        'mode': 'attack',
        'range_ft': 5,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 8,
        'damage_type': 'электричество',
        'classes': ['wizard', 'sorcerer', 'artificer'],
        'aliases': [r'электрошок\w*', r'шоков\w*\s+хватк\w*', r'shocking\s+grasp'],
    },
    'sacred_flame': {
        'name': 'Священное пламя',
        'level': 0,
        'mode': 'save',
        'save_ability': 'dexterity',
        'half_on_save': False,
        'range_ft': 60,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 8,
        'damage_type': 'излучение',
        'classes': ['cleric'],
        'aliases': [r'священн\w*\s+плам\w*', r'sacred\s+flame'],
    },
    'toll_the_dead': {
        'name': 'Звон по мёртвым',
        'level': 0,
        'mode': 'save',
        'save_ability': 'wisdom',
        'half_on_save': False,
        'range_ft': 60,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 8,
        'wounded_sides': 12,
        'damage_type': 'некротический',
        'classes': ['cleric', 'wizard', 'warlock'],
        'aliases': [r'звон\w*\s+по\s+м[её]ртв\w*', r'погребальн\w*\s+звон\w*', r'toll\s+the\s+dead'],
    },
    'poison_spray': {
        'name': 'Ядовитые брызги',
        'level': 0,
        'mode': 'attack',
        'range_ft': 30,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 12,
        'damage_type': 'яд',
        'classes': ['druid', 'sorcerer', 'warlock', 'wizard', 'artificer'],
        'aliases': [r'ядовит\w*\s+брызг\w*', r'poison\s+spray'],
    },
    'vicious_mockery': {
        'name': 'Злая насмешка',
        'level': 0,
        'mode': 'save',
        'save_ability': 'wisdom',
        'half_on_save': False,
        'range_ft': 60,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 6,
        'damage_type': 'психический',
        'classes': ['bard'],
        'aliases': [r'зл\w*\s+насмешк\w*', r'vicious\s+mockery'],
    },
    'produce_flame': {
        'name': 'Сотворение пламени',
        'level': 0,
        'mode': 'attack',
        'range_ft': 60,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 8,
        'damage_type': 'огонь',
        'classes': ['druid'],
        'aliases': [r'сотворен\w*\s+пламен\w*', r'produce\s+flame'],
    },
    'starry_wisp': {
        'name': 'Звёздный огонёк',
        'level': 0,
        'mode': 'attack',
        'range_ft': 60,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 1,
        'dice_sides': 8,
        'damage_type': 'излучение',
        'classes': ['bard', 'druid'],
        'aliases': [r'зв[её]здн\w*\s+огон[её]к\w*', r'starry\s+wisp'],
    },

    # --- Level 1 ---
    'magic_missile': {
        'name': 'Волшебная стрела',
        'level': 1,
        'mode': 'auto_hit',
        'range_ft': 120,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 3,
        'dice_sides': 4,
        'flat_per_die': 1,
        'upcast_dice': 1,
        'damage_type': 'силовое поле',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'волшебн\w*\s+стрел\w*', r'магическ\w*\s+стрел\w*', r'magic\s+missile'],
    },
    'guiding_bolt': {
        'name': 'Направляющий снаряд',
        'level': 1,
        'mode': 'attack',
        'range_ft': 120,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 4,
        'dice_sides': 6,
        'upcast_dice': 1,
        'damage_type': 'излучение',
        'classes': ['cleric'],
        'aliases': [r'направляющ\w*\s+снаряд\w*', r'guiding\s+bolt'],
    },
    'chromatic_orb': {
        'name': 'Цветной шарик',
        'level': 1,
        'mode': 'attack',
        'range_ft': 90,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 3,
        'dice_sides': 8,
        'upcast_dice': 1,
        'damage_type': 'стихия',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'цветн\w*\s+шар\w*', r'хроматическ\w*\s+сфер\w*', r'chromatic\s+orb'],
    },
    'burning_hands': {
        'name': 'Огненные ладони',
        'level': 1,
        'mode': 'save',
        'save_ability': 'dexterity',
        'half_on_save': True,
        'range_ft': 15,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 3,
        'dice_sides': 6,
        'upcast_dice': 1,
        'damage_type': 'огонь',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'огненн\w*\s+ладон\w*', r'burning\s+hands'],
    },
    'thunderwave': {
        'name': 'Громовая волна',
        'level': 1,
        'mode': 'save',
        'save_ability': 'constitution',
        'half_on_save': True,
        'range_ft': 15,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 2,
        'dice_sides': 8,
        'upcast_dice': 1,
        'damage_type': 'звук',
        'classes': ['bard', 'druid', 'sorcerer', 'wizard'],
        'aliases': [r'громов\w*\s+волн\w*', r'thunderwave'],
    },
    'cure_wounds': {
        'name': 'Лечение ран',
        'level': 1,
        'mode': 'heal',
        'range_ft': 5,
        'casting_time': 'action',
        'target_type': 'self',
        'dice_count': 2,
        'dice_sides': 8,
        'upcast_dice': 2,
        'add_spell_mod': True,
        'damage_type': 'исцеление',
        'classes': ['cleric', 'druid', 'bard', 'paladin', 'ranger', 'artificer'],
        'aliases': [r'лечен\w*\s+ран\w*', r'исцелен\w*\s+ран\w*', r'cure\s+wounds'],
    },
    'healing_word': {
        'name': 'Целебное слово',
        'level': 1,
        'mode': 'heal',
        'range_ft': 60,
        'casting_time': 'bonus',
        'target_type': 'self',
        'dice_count': 2,
        'dice_sides': 4,
        'upcast_dice': 2,
        'add_spell_mod': True,
        'damage_type': 'исцеление',
        'classes': ['cleric', 'druid', 'bard'],
        'aliases': [r'целебн\w*\s+слов\w*', r'healing\s+word'],
    },
    'shield': {
        'name': 'Щит',
        'level': 1,
        'mode': 'buff_ac',
        'ac_bonus': 5,
        'range_ft': 0,
        'casting_time': 'bonus',
        'target_type': 'self',
        'damage_type': 'защита',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'(?:ставлю|кастую|накладываю|применяю|заклинание)\s+щит\b', r'^щит\b', r'shield\s+spell'],
    },
    'mage_armor': {
        'name': 'Магический доспех',
        'level': 1,
        'mode': 'buff_ac',
        'ac_bonus': 3,
        'range_ft': 0,
        'casting_time': 'action',
        'target_type': 'self',
        'damage_type': 'защита',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'магическ\w*\s+доспех\w*', r'доспех\w*\s+мага', r'mage\s+armor'],
    },
    'bless': {
        'name': 'Благословение',
        'level': 1,
        'mode': 'buff_bless',
        'range_ft': 30,
        'casting_time': 'action',
        'target_type': 'self',
        'damage_type': 'поддержка',
        'classes': ['cleric', 'paladin'],
        'aliases': [r'благословен\w*', r'\bbless\b'],
    },

    # --- Level 2 ---
    'scorching_ray': {
        'name': 'Палящий луч',
        'level': 2,
        'mode': 'attack',
        'range_ft': 120,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 6,
        'dice_sides': 6,
        'upcast_dice': 2,
        'damage_type': 'огонь',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'палящ\w*\s+луч\w*', r'scorching\s+ray'],
    },
    'shatter': {
        'name': 'Дребезги',
        'level': 2,
        'mode': 'save',
        'save_ability': 'constitution',
        'half_on_save': True,
        'range_ft': 60,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 3,
        'dice_sides': 8,
        'upcast_dice': 1,
        'damage_type': 'звук',
        'classes': ['bard', 'sorcerer', 'wizard'],
        'aliases': [r'дребезг\w*', r'\bshatter\b'],
    },

    # --- Level 3 ---
    'fireball': {
        'name': 'Огненный шар',
        'level': 3,
        'mode': 'save',
        'save_ability': 'dexterity',
        'half_on_save': True,
        'range_ft': 150,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 8,
        'dice_sides': 6,
        'upcast_dice': 1,
        'damage_type': 'огонь',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'огненн\w*\s+шар\w*', r'файербол\w*', r'\bfireball\b'],
    },
    'lightning_bolt': {
        'name': 'Молния',
        'level': 3,
        'mode': 'save',
        'save_ability': 'dexterity',
        'half_on_save': True,
        'range_ft': 100,
        'casting_time': 'action',
        'target_type': 'enemy',
        'dice_count': 8,
        'dice_sides': 6,
        'upcast_dice': 1,
        'damage_type': 'электричество',
        'classes': ['wizard', 'sorcerer'],
        'aliases': [r'молн\w*(?:\s+в\b|\s+по\b|$)', r'lightning\s+bolt'],
    },
}


def normalize_spell_id(raw: str) -> str:
    return str(raw or '').strip().lower().replace('-', '_').replace(' ', '_')


def _ability_mod(score: Any) -> int:
    try:
        val = int(score)
    except (TypeError, ValueError):
        val = 10
    return (val - 10) // 2


def _proficiency_bonus(level: int) -> int:
    lvl = max(1, int(level or 1))
    return 2 + (lvl - 1) // 4


def _cantrip_tier(level: int) -> int:
    lvl = max(1, int(level or 1))
    if lvl >= 17:
        return 4
    if lvl >= 11:
        return 3
    if lvl >= 5:
        return 2
    return 1


def _extract_hero_meta(state: dict[str, Any]) -> dict[str, Any]:
    nat = state.get('nat20') or {}
    defn = nat.get('definition') or {}
    build = defn.get('build') or {}
    hero = state.get('hero') or {}

    class_id = str(
        build.get('class_id')
        or build.get('class')
        or defn.get('class_id')
        or hero.get('class_id')
        or hero.get('class')
        or ''
    ).strip().lower()

    level = int(build.get('level') or defn.get('level') or hero.get('level') or 1)
    abilities = build.get('abilities') or defn.get('abilities') or hero.get('abilities') or {}

    raw_spells: list[str] = []
    for src in (
        build.get('cantrips'),
        build.get('spells'),
        build.get('prepared_spells'),
        defn.get('spells'),
        defn.get('prepared_spells'),
        hero.get('cantrips'),
        hero.get('spells'),
    ):
        if isinstance(src, (list, tuple)):
            for item in src:
                if isinstance(item, dict):
                    sid = item.get('id') or item.get('slug') or item.get('name') or ''
                else:
                    sid = str(item or '')
                if sid:
                    raw_spells.append(normalize_spell_id(sid))

    feats = [str(f).lower() for f in (build.get('feats') or []) if f]
    origin_feat = str(build.get('origin_feat') or '').lower()
    if origin_feat:
        feats.append(origin_feat)

    return dict(
        class_id=class_id,
        level=max(1, level),
        abilities=abilities if isinstance(abilities, dict) else {},
        raw_spells=list(dict.fromkeys(raw_spells)),
        feats=feats,
    )


def _max_slots_for_class(class_id: str, level: int, has_magic_initiate: bool = False) -> dict[int, int]:
    lvl = max(1, min(10, int(level or 1)))
    info = CLASS_SPELLCASTING.get(class_id)
    if not info:
        return {1: 1} if has_magic_initiate else {}
    _, progression = info
    if progression == 'full':
        return dict(FULL_CASTER_SLOTS.get(lvl, FULL_CASTER_SLOTS[1]))
    if progression == 'half':
        return dict(HALF_CASTER_SLOTS.get(lvl, HALF_CASTER_SLOTS[1]))
    if progression == 'pact':
        return dict(PACT_CASTER_SLOTS.get(lvl, PACT_CASTER_SLOTS[1]))
    return {}


def get_hero_spellcasting(state: dict[str, Any]) -> dict[str, Any]:
    """Compute hero's combat spellcasting profile, slots, and available combat spells."""
    meta = _extract_hero_meta(state)
    class_id = meta['class_id']
    level = meta['level']
    abilities = meta['abilities']
    raw_spells = meta['raw_spells']
    feats = meta['feats']

    has_magic_init = any('magic_initiate' in f for f in feats)
    info = CLASS_SPELLCASTING.get(class_id)

    # Known combat spells explicitly on sheet
    known_combat = [sid for sid in raw_spells if sid in COMBAT_SPELLS]

    is_caster = bool(info or has_magic_init or known_combat)
    if not is_caster:
        return dict(
            is_caster=False,
            ability='',
            spell_mod=0,
            spell_attack_bonus=0,
            spell_save_dc=10,
            slots={},
            spells=[],
        )

    if info:
        ability, progression = info
    else:
        best_ab = max(('intelligence', 'wisdom', 'charisma'), key=lambda a: _ability_mod(abilities.get(a, 10)))
        ability, progression = best_ab, 'feat'

    mod = _ability_mod(abilities.get(ability, 10))
    prof = _proficiency_bonus(level)
    atk_bonus = prof + mod
    save_dc = 8 + prof + mod

    max_slots = _max_slots_for_class(class_id, level, has_magic_initiate=has_magic_init)
    if not max_slots and any(COMBAT_SPELLS[s]['level'] > 0 for s in known_combat):
        max_slots = {1: 2}

    used_raw = state.get('spell_slots_used') or {}
    slots_out: dict[str, dict[str, int]] = {}
    for slvl, smax in sorted(max_slots.items()):
        used = max(0, int(used_raw.get(str(slvl), used_raw.get(slvl, 0)) or 0))
        slots_out[str(slvl)] = dict(max=smax, current=max(0, smax - used))

    if not known_combat and class_id in DEFAULT_CLASS_COMBAT_SPELLS:
        max_spell_lvl = max(max_slots.keys(), default=0)
        known_combat = [
            sid for sid in DEFAULT_CLASS_COMBAT_SPELLS[class_id]
            if COMBAT_SPELLS[sid]['level'] == 0 or COMBAT_SPELLS[sid]['level'] <= max_spell_lvl
        ]
    elif not known_combat and has_magic_init:
        known_combat = ['fire_bolt', 'magic_missile']

    cantrip_mult = _cantrip_tier(level)
    spells_out: list[dict[str, Any]] = []
    for sid in known_combat:
        sp = COMBAT_SPELLS[sid]
        lvl = int(sp['level'])
        can_cast = True if lvl == 0 else any(
            int(k) >= lvl and v['current'] > 0 for k, v in slots_out.items()
        )
        dice_label = ''
        if sp.get('dice_sides'):
            cnt = int(sp.get('dice_count', 1)) * (cantrip_mult if lvl == 0 else 1)
            sides = int(sp['dice_sides'])
            dice_label = f'{cnt}d{sides}'
            if sp.get('flat_per_die'):
                dice_label += f'+{cnt * int(sp["flat_per_die"])}'
            elif sp.get('add_spell_mod') and mod != 0:
                dice_label += f'+{mod}' if mod > 0 else str(mod)
        elif sp['mode'] == 'buff_ac':
            dice_label = f'+{sp.get("ac_bonus", 5)} КД'
        elif sp['mode'] == 'buff_bless':
            dice_label = '+1d4'

        from .dnd_su import description_ru as _dsu_desc, name_en as _dsu_en, name_ru as _dsu_ru, spell_meta as _dsu_meta
        _hslug = sid.replace('_', '-')
        spells_out.append(dict(
            id=sid,
            name=_dsu_ru('spells', _hslug, fallback=sp['name']),
            name_en=_dsu_en('spells', _hslug, fallback=sid.replace('_', ' ').title()),
            description=_dsu_desc('spells', _hslug, fallback=''),
            spell_meta=_dsu_meta(_hslug, lvl),
            level=lvl,
            mode=sp['mode'],
            range_ft=int(sp.get('range_ft', 60)),
            casting_time=sp.get('casting_time', 'action'),
            target_type=sp.get('target_type', 'enemy'),
            dice=dice_label,
            damage_type=sp.get('damage_type', ''),
            save_ability=ABILITY_SAVE_RU.get(sp.get('save_ability', ''), ''),
            available=can_cast,
        ))

    spells_out.sort(key=lambda x: (x['level'], x['name']))
    return dict(
        is_caster=True,
        class_id=class_id,
        progression=progression,
        ability=ability,
        spell_mod=mod,
        spell_attack_bonus=atk_bonus,
        spell_save_dc=save_dc,
        slots=slots_out,
        spells=spells_out,
    )


def restore_spell_slots(state: dict[str, Any], rest_kind: str = 'long_rest') -> bool:
    """Restore spell slots on rest. Long rest restores all; short rest restores Warlock pact slots."""
    used = state.get('spell_slots_used')
    if not isinstance(used, dict) or not any(int(v or 0) > 0 for v in used.values()):
        return False
    if rest_kind == 'long_rest':
        state['spell_slots_used'] = {}
        return True
    meta = _extract_hero_meta(state)
    if rest_kind == 'short_rest' and meta.get('class_id') == 'warlock':
        state['spell_slots_used'] = {}
        return True
    return False


def match_spell_in_text(state: dict[str, Any], text: str) -> dict[str, Any] | None:
    """Detect if a Russian/English combat message asks to cast a known combat spell."""
    s = str(text or '').strip().lower()
    if not s:
        return None
    sc = get_hero_spellcasting(state)
    if not sc.get('is_caster'):
        return None

    hero_ids = [sp['id'] for sp in sc.get('spells') or []]
    ordered = hero_ids + [sid for sid in COMBAT_SPELLS if sid not in hero_ids]

    for sid in ordered:
        sp = COMBAT_SPELLS[sid]
        for pat in sp.get('aliases') or []:
            if re.search(pat, s, re.IGNORECASE):
                return dict(spell_id=sid, spell=sp, known=(sid in hero_ids))
    return None


def _roll_dice(count: int, sides: int) -> list[int]:
    return [secrets.randbelow(sides) + 1 for _ in range(max(1, count))]


def _parse_cell(cell: Any) -> tuple[int, int]:
    if isinstance(cell, (list, tuple)) and len(cell) >= 2:
        return int(cell[0]), int(cell[1])
    parts = str(cell or '0,0').split(',')
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0


def _cheb_ft(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1])) * 5


def cast_combat_spell(
    store,
    campaign_id: str,
    spell_id: str,
    target_id: str | None = None,
    slot_level: int | None = None,
) -> dict[str, Any]:
    """Cast a combat spell or cantrip during active combat, updating state & Nat20 view."""
    from .storage import dump
    from .combat_narrative import apply_victory_rewards

    sid = normalize_spell_id(spell_id)
    if sid not in COMBAT_SPELLS:
        raise ValueError(f'Заклинание «{spell_id}» пока не поддерживается в тактическом бою.')
    sp = COMBAT_SPELLS[sid]

    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        nat = st.get('nat20') or {}
        combat = nat.get('combat') or {}
        view = combat.get('view') or {}
        if not view or view.get('ended'):
            raise ValueError('Сейчас нет активного боя.')

        sc = get_hero_spellcasting(st)
        if not sc.get('is_caster'):
            raise ValueError('Ваш персонаж не владеет заклинаниями.')

        base_lvl = int(sp['level'])
        chosen_slot = 0
        if base_lvl > 0:
            slots = sc.get('slots') or {}
            if slot_level is not None and int(slot_level) >= base_lvl:
                skey = str(int(slot_level))
                if skey in slots and slots[skey]['current'] > 0:
                    chosen_slot = int(slot_level)
            if chosen_slot == 0:
                for skey in sorted(slots.keys(), key=int):
                    if int(skey) >= base_lvl and slots[skey]['current'] > 0:
                        chosen_slot = int(skey)
                        break
            if chosen_slot == 0:
                raise ValueError(f'Не осталось ячеек {base_lvl} круга (или выше) для «{sp["name"]}».')

        meta = _extract_hero_meta(st)
        hero_level = meta['level']
        atk_bonus = int(sc['spell_attack_bonus'])
        save_dc = int(sc['spell_save_dc'])
        spell_mod = int(sc['spell_mod'])

        zones = view.get('actor_zone') or {}
        hero_pos = _parse_cell(zones.get('hero') or '0,0')
        init = view.get('initiative') or []
        tracked = view.setdefault('tracked_hp', {})
        dead_ids = list(view.get('dead_ids') or [])

        rolls: list[dict[str, Any]] = []
        damages: list[dict[str, Any]] = []
        summary_lines: list[str] = []
        target_name = 'Герой'
        resolved_target_id = 'hero'

        # --- Self-targeted spells (heal / buff) ---
        if sp['target_type'] == 'self':
            hero = st.setdefault('hero', {})
            max_hp = max(1, int(hero.get('max_hp') or 10))
            before_hp = int(tracked.get('hero') if tracked.get('hero') is not None else (hero.get('hp') or max_hp))

            if sp['mode'] == 'heal':
                upcast = max(0, chosen_slot - base_lvl)
                cnt = int(sp['dice_count']) + upcast * int(sp.get('upcast_dice', 0))
                sides = int(sp['dice_sides'])
                dice = _roll_dice(cnt, sides)
                mod = spell_mod if sp.get('add_spell_mod') else 0
                raw_heal = max(1, sum(dice) + mod)
                after_hp = min(max_hp, before_hp + raw_heal)
                actual_heal = max(0, after_hp - before_hp)

                hero['hp'] = after_hp
                tracked['hero'] = after_hp
                _cl = len(combat.get('commands') or [])
                if combat.get('python_overrides_at_cmd') != _cl:
                    combat['python_hp_overrides'] = {}
                    combat['python_ac_overrides'] = {}
                combat.setdefault('python_hp_overrides', {})['hero'] = after_hp
                combat['python_overrides_at_cmd'] = _cl
                for row in init:
                    if isinstance(row, dict) and row.get('entity_id') == 'hero':
                        row['hp_current'] = after_hp

                mod_str = f' + {mod}' if mod > 0 else (f' - {abs(mod)}' if mod < 0 else '')
                rolls.append(dict(
                    type='check',
                    label=sp['name'],
                    sides=sides,
                    dice=dice,
                    dice_list=[dict(sides=sides, value=v) for v in dice],
                    formula_label=f'{cnt}d{sides}{mod_str}',
                    modifier=mod,
                    total=raw_heal,
                    success=True,
                    outcome_title=f'+{actual_heal} HP',
                    detail=f'Хиты героя: {before_hp} → {after_hp} из {max_hp}',
                ))
                damages.append(dict(target='hero', amount=actual_heal, heal=True))
                summary_lines.append(
                    f'Заклинание «{sp["name"]}» (ячейка {chosen_slot} ур.): восстановлено {actual_heal} HP ({before_hp} → {after_hp}).'
                )

            elif sp['mode'] == 'buff_ac':
                bonus = int(sp.get('ac_bonus', 5))
                buffs = st.setdefault('combat_spell_buffs', {})
                prev_bonus = int(buffs.get(sid) or 0)
                delta = max(0, bonus - prev_bonus)
                buffs[sid] = bonus
                if delta > 0:
                    cur_ac = int(hero.get('ac') or 10)
                    hero['ac'] = cur_ac + delta
                    _cl = len(combat.get('commands') or [])
                    if combat.get('python_overrides_at_cmd') != _cl:
                        combat['python_hp_overrides'] = {}
                        combat['python_ac_overrides'] = {}
                    combat.setdefault('python_ac_overrides', {})['hero'] = hero['ac']
                    combat['python_overrides_at_cmd'] = _cl
                    for row in init:
                        if isinstance(row, dict) and row.get('entity_id') == 'hero':
                            if row.get('ac') is not None:
                                row['ac'] = int(row['ac']) + delta
                damages.append(dict(target='hero', amount=f'+{bonus} КД', heal=True))
                summary_lines.append(
                    f'Заклинание «{sp["name"]}» (ячейка {chosen_slot} ур.): магический барьер даёт +{bonus} к КД (текущий КД: {hero.get("ac", 10 + bonus)}).'
                )

            elif sp['mode'] == 'buff_bless':
                buffs = st.setdefault('combat_spell_buffs', {})
                buffs['bless'] = 1
                damages.append(dict(target='hero', amount='+1d4', heal=True))
                summary_lines.append(
                    f'Заклинание «{sp["name"]}» (ячейка {chosen_slot} ур.): герой получает +1d4 к броскам атаки и спасброскам.'
                )

        # --- Enemy-targeted spells ---
        else:
            enemies = []
            for eid in (view.get('encounter_ids') or []):
                row = next((r for r in init if isinstance(r, dict) and r.get('entity_id') == eid), {})
                hp_cur = int(tracked.get(eid) if tracked.get(eid) is not None else (row.get('hp_current') or 0))
                if eid in dead_ids or hp_cur <= 0:
                    continue
                pos = _parse_cell(zones.get(eid) or '0,0')
                enemies.append(dict(
                    id=eid,
                    name=row.get('name') or eid,
                    hp=hp_cur,
                    hp_max=int(row.get('hp_max') or hp_cur or 10),
                    ac=int(row.get('ac') or 12),
                    pos=pos,
                    dist_ft=_cheb_ft(hero_pos, pos),
                ))
            if not enemies:
                raise ValueError('На поле боя нет живых противников.')

            tgt = None
            if target_id:
                tgt = next((e for e in enemies if e['id'] == target_id), None)
            if tgt is None:
                tgt = min(enemies, key=lambda e: e['dist_ft'])

            max_range = int(sp.get('range_ft', 60))
            if tgt['dist_ft'] > max_range:
                raise ValueError(
                    f'Цель «{tgt["name"]}» слишком далеко для «{sp["name"]}» ({tgt["dist_ft"]} фт > {max_range} фт). Подойдите ближе.'
                )

            resolved_target_id = tgt['id']
            target_name = tgt['name']
            upcast = max(0, chosen_slot - base_lvl) if base_lvl > 0 else 0
            cantrip_mult = _cantrip_tier(hero_level) if base_lvl == 0 else 1

            dmg_count = int(sp['dice_count']) * cantrip_mult + upcast * int(sp.get('upcast_dice', 0))
            dmg_sides = int(sp['dice_sides'])
            if sp.get('wounded_sides') and tgt['hp'] < tgt['hp_max']:
                dmg_sides = int(sp['wounded_sides'])

            hit = False
            half_damage = False
            crit = False

            if sp['mode'] == 'attack':
                d20 = secrets.randbelow(20) + 1
                crit = (d20 == 20)
                fumble = (d20 == 1)
                atk_total = d20 + atk_bonus
                hit = (not fumble) and (crit or atk_total >= tgt['ac'])
                rolls.append(dict(
                    type='attack',
                    label=f'{sp["name"]} → {target_name}',
                    sides=20,
                    d20=d20,
                    dice=[d20],
                    dice_list=[dict(sides=20, value=d20)],
                    formula_label=f'1d20 + {atk_bonus}' if atk_bonus >= 0 else f'1d20 - {abs(atk_bonus)}',
                    modifier=atk_bonus,
                    total=atk_total,
                    target=tgt['ac'],
                    success=hit,
                    critical=crit,
                    outcome_title='КРИТ!' if crit else ('Попадание' if hit else 'Промах'),
                    detail=f'Атака заклинанием {atk_total} против КД {tgt["ac"]}',
                ))
                if not hit:
                    damages.append(dict(target=tgt['id'], amount=0, miss=True))
                    summary_lines.append(
                        f'Заклинание «{sp["name"]}» по цели «{target_name}»: промах (бросок {d20}+{atk_bonus}={atk_total} против КД {tgt["ac"]}).'
                    )

            elif sp['mode'] == 'save':
                save_mod = 1
                d20 = secrets.randbelow(20) + 1
                save_total = d20 + save_mod
                saved = save_total >= save_dc
                save_ru = ABILITY_SAVE_RU.get(sp.get('save_ability', ''), 'Ловкость')
                hit = (not saved) or bool(sp.get('half_on_save'))
                half_damage = saved and bool(sp.get('half_on_save'))
                rolls.append(dict(
                    type='save',
                    label=f'Спасбросок ({save_ru}): {target_name}',
                    sides=20,
                    d20=d20,
                    dice=[d20],
                    dice_list=[dict(sides=20, value=d20)],
                    formula_label=f'1d20 + {save_mod}',
                    modifier=save_mod,
                    total=save_total,
                    target=save_dc,
                    success=not saved,
                    outcome_title='Цель провалила!' if not saved else ('Половина урона' if half_damage else 'Цель устояла'),
                    detail=f'Спасбросок {target_name}: {save_total} против Сл {save_dc}',
                ))
                if not hit:
                    damages.append(dict(target=tgt['id'], amount=0, miss=True))
                    summary_lines.append(
                        f'Заклинание «{sp["name"]}» по цели «{target_name}»: цель прошла спасбросок ({save_ru} {save_total} против Сл {save_dc}) и избежала урона.'
                    )

            elif sp['mode'] == 'auto_hit':
                hit = True

            if hit:
                eff_count = dmg_count * (2 if crit else 1)
                dice = _roll_dice(eff_count, dmg_sides)
                flat = eff_count * int(sp.get('flat_per_die', 0))
                raw_dmg = sum(dice) + flat
                final_dmg = max(1, raw_dmg // 2) if half_damage else max(1, raw_dmg)

                before_hp = tgt['hp']
                after_hp = max(0, before_hp - final_dmg)
                tracked[tgt['id']] = after_hp
                _cl = len(combat.get('commands') or [])
                if combat.get('python_overrides_at_cmd') != _cl:
                    combat['python_hp_overrides'] = {}
                    combat['python_ac_overrides'] = {}
                combat.setdefault('python_hp_overrides', {})[tgt['id']] = after_hp
                combat['python_overrides_at_cmd'] = _cl
                for row in init:
                    if isinstance(row, dict) and row.get('entity_id') == tgt['id']:
                        row['hp_current'] = after_hp
                if after_hp <= 0 and tgt['id'] not in dead_ids:
                    dead_ids.append(tgt['id'])
                    view['dead_ids'] = dead_ids

                flat_str = f' + {flat}' if flat > 0 else ''
                rolls.append(dict(
                    type='damage',
                    label=f'Урон: {sp["name"]} ({sp["damage_type"]})',
                    sides=dmg_sides,
                    dice=dice,
                    dice_list=[dict(sides=dmg_sides, value=v) for v in dice],
                    formula_label=f'{eff_count}d{dmg_sides}{flat_str}',
                    modifier=flat,
                    total=final_dmg,
                    success=True,
                    critical=crit,
                    outcome_title=f'−{final_dmg} HP' + (' (½)' if half_damage else ''),
                    detail=f'{target_name}: {before_hp} → {after_hp} HP ({sp["damage_type"]})',
                ))
                damages.append(dict(target=tgt['id'], amount=final_dmg, crit=crit, heal=False))
                slot_note = f' (ячейка {chosen_slot} ур.)' if chosen_slot > 0 else ' (заговор)'
                defeated_note = ' Цель повержена!' if after_hp <= 0 else f' (осталось {after_hp} HP).'
                summary_lines.append(
                    f'Заклинание «{sp["name"]}»{slot_note} по цели «{target_name}»: нанесено {final_dmg} урона ({sp["damage_type"]}).{defeated_note}'
                )

        # Spend spell slot if leveled spell
        if chosen_slot > 0:
            used_map = st.setdefault('spell_slots_used', {})
            skey = str(chosen_slot)
            used_map[skey] = int(used_map.get(skey, 0) or 0) + 1

        # Check if all enemies are defeated
        all_dead = True
        for eid in (view.get('encounter_ids') or []):
            hp_cur = int(tracked.get(eid) if tracked.get(eid) is not None else 0)
            if eid not in dead_ids and hp_cur > 0:
                all_dead = False
                break
        if all_dead and (view.get('encounter_ids') or []):
            view['ended'] = True

        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))

    victory = None
    if all_dead:
        victory = apply_victory_rewards(store, campaign_id)
        if victory:
            v_txt = victory.get('summary') or (
                f"Победа! Врагов повержено: {victory.get('defeated', 1)}, трофеи: +{victory.get('gold_gp', 0)} зм"
                + (f", опыт: +{victory.get('xp')} XP." if victory.get('xp') else ".")
            )
            summary_lines.append(v_txt)
        # Cleanly close Nat20 combat after spell victory so GET /screen & next peaceful turns never desync
        with store.connection(True) as db2:
            c2 = store.campaign(campaign_id, db2)
            st2 = c2['state']
            nat2 = st2.get('nat20') or {}
            if isinstance(nat2, dict) and nat2.get('combat'):
                if isinstance(nat2.get('hero'), dict) and isinstance(st2.get('hero'), dict):
                    nat2['hero']['hp_current'] = int(st2['hero'].get('hp') or nat2['hero'].get('hp_current') or 1)
                nat2['combat'] = None
                db2.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st2), campaign_id))

    return dict(
        spell_id=sid,
        spell_name=sp['name'],
        slot_used=chosen_slot,
        target_id=resolved_target_id,
        target_name=target_name,
        rolls=rolls,
        damages=damages,
        summary_lines=summary_lines,
        victory=victory,
    )
