from __future__ import annotations

import pytest

from solo.combat_narrative import resolve_in_combat_text
from solo.combat_spells import (
    cast_combat_spell,
    get_hero_spellcasting,
    match_spell_in_text,
    restore_spell_slots,
)
from solo.storage import Store, dump


def _make_caster_state(class_id: str = 'wizard', level: int = 1, spells: list[str] | None = None, hp: int = 12, max_hp: int = 16) -> dict:
    return {
        'hero': {
            'name': 'Алира',
            'class_id': class_id,
            'level': level,
            'hp': hp,
            'max_hp': max_hp,
            'ac': 12,
            'abilities': {
                'strength': 8,
                'dexterity': 14,
                'constitution': 12,
                'intelligence': 16,
                'wisdom': 14,
                'charisma': 14,
            },
        },
        'nat20': {
            'definition': {
                'attack_weapon': 'quarterstaff',
                'build': {
                    'class': class_id,
                    'level': level,
                    'abilities': {
                        'strength': 8,
                        'dexterity': 14,
                        'constitution': 12,
                        'intelligence': 16,
                        'wisdom': 14,
                        'charisma': 14,
                    },
                    'spells': spells if spells is not None else ['fire_bolt', 'magic_missile', 'shield', 'healing_word', 'sacred_flame'],
                },
            },
            'combat': {
                'initial': {'grid': {'width': 16, 'height': 12, 'obstacles': []}},
                'view': {
                    'ended': False,
                    'current_turn_index': 0,
                    'party_ids': ['hero'],
                    'encounter_ids': ['goblin_1'],
                    'dead_ids': [],
                    'actor_zone': {'hero': '2,2', 'goblin_1': '5,2'},
                    'tracked_hp': {'hero': hp, 'goblin_1': 30},
                    'initiative': [
                        {'entity_id': 'hero', 'name': 'Алира', 'initiative': 18, 'hp_current': hp, 'hp_max': max_hp, 'ac': 12},
                        {'entity_id': 'goblin_1', 'name': 'Гоблин', 'initiative': 11, 'hp_current': 30, 'hp_max': 30, 'ac': 13},
                    ],
                },
            },
        },
    }


def _seed_campaign(tmp_path, state: dict) -> tuple[Store, str]:
    store = Store(tmp_path / 'spells.sqlite3')
    cid = 'camp-spell-1'
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id, name, state, master, version, created) VALUES(?, ?, ?, ?, ?, ?)',
            (cid, 'Тест магии', dump(state), '{}', 1, 1.0),
        )
    return store, cid


def test_non_caster_has_no_spellcasting():
    st = _make_caster_state(class_id='fighter', spells=[])
    sc = get_hero_spellcasting(st)
    assert sc['is_caster'] is False
    assert sc['spells'] == []
    assert sc['slots'] == {}


def test_wizard_spellcasting_profile_and_cantrip_scaling():
    st1 = _make_caster_state(class_id='wizard', level=1)
    sc1 = get_hero_spellcasting(st1)
    assert sc1['is_caster'] is True
    assert sc1['spell_attack_bonus'] == 5  # +2 prof +3 INT
    assert sc1['spell_save_dc'] == 13
    assert sc1['slots']['1'] == {'max': 2, 'current': 2}
    fb1 = next(s for s in sc1['spells'] if s['id'] == 'fire_bolt')
    assert fb1['dice'] == '1d10'

    st5 = _make_caster_state(class_id='wizard', level=5)
    sc5 = get_hero_spellcasting(st5)
    assert sc5['spell_attack_bonus'] == 6  # +3 prof +3 INT
    assert sc5['slots']['3']['max'] == 2
    fb5 = next(s for s in sc5['spells'] if s['id'] == 'fire_bolt')
    assert fb5['dice'] == '2d10'


def test_match_spell_in_text_and_combat_narrative_integration():
    st = _make_caster_state(class_id='wizard', level=1)
    assert match_spell_in_text(st, 'Кидаю огненный снаряд в гоблина')['spell_id'] == 'fire_bolt'
    assert match_spell_in_text(st, 'Кастую волшебную стрелу')['spell_id'] == 'magic_missile'
    assert match_spell_in_text(st, 'Ставлю щит')['spell_id'] == 'shield'
    assert match_spell_in_text(st, 'Лечу себя целебным словом')['spell_id'] == 'healing_word'

    plan = resolve_in_combat_text({'state': st}, 'Кидаю огненный снаряд в гоблина')
    assert plan is not None
    assert plan['special'] == 'spell'
    assert plan['spell_id'] == 'fire_bolt'
    assert plan['target'] == 'goblin_1'


def test_cast_magic_missile_auto_hit_and_slot_spend(tmp_path):
    store, cid = _seed_campaign(tmp_path, _make_caster_state('wizard', level=1))
    res = cast_combat_spell(store, cid, 'magic_missile', target_id='goblin_1')
    assert res['spell_id'] == 'magic_missile'
    assert res['slot_used'] == 1
    assert len(res['rolls']) == 1
    assert res['rolls'][0]['sides'] == 4
    assert len(res['rolls'][0]['dice']) == 3
    dmg = res['damages'][0]['amount']
    assert 6 <= dmg <= 15

    camp = store.campaign(cid)
    sc = get_hero_spellcasting(camp['state'])
    assert sc['slots']['1']['current'] == 1
    assert camp['state']['nat20']['combat']['view']['tracked_hp']['goblin_1'] == 30 - dmg


def test_cast_cantrip_save_heal_shield_and_slot_exhaustion(tmp_path):
    store, cid = _seed_campaign(tmp_path, _make_caster_state('wizard', level=1, hp=8, max_hp=16))

    # Cantrip fire_bolt costs 0 slots
    r_fb = cast_combat_spell(store, cid, 'fire_bolt', target_id='goblin_1')
    assert r_fb['slot_used'] == 0
    assert r_fb['rolls'][0]['type'] == 'attack'

    # Cantrip sacred_flame uses save roll
    r_sf = cast_combat_spell(store, cid, 'sacred_flame', target_id='goblin_1')
    assert r_sf['slot_used'] == 0
    assert r_sf['rolls'][0]['type'] == 'save'

    # Healing word heals hero and spends 1st slot
    r_hw = cast_combat_spell(store, cid, 'healing_word')
    assert r_hw['slot_used'] == 1
    assert r_hw['damages'][0]['heal'] is True
    assert store.campaign(cid)['state']['hero']['hp'] > 8

    # Shield buffs AC +5 and spends 2nd (last) slot
    r_sh = cast_combat_spell(store, cid, 'shield')
    assert r_sh['slot_used'] == 1
    assert store.campaign(cid)['state']['hero']['ac'] == 17

    # Next 1st-level spell should fail (0 slots left)
    with pytest.raises(ValueError, match='ячеек'):
        cast_combat_spell(store, cid, 'magic_missile', target_id='goblin_1')

    # Long rest restores slots
    st = store.campaign(cid)['state']
    assert restore_spell_slots(st, 'long_rest') is True
    assert get_hero_spellcasting(st)['slots']['1']['current'] == 2


def test_warlock_short_rest_restores_pact_slots():
    st = _make_caster_state(class_id='warlock', level=2, spells=['eldritch_blast', 'burning_hands'])
    st['spell_slots_used'] = {'1': 2}
    assert restore_spell_slots(st, 'short_rest') is True
    assert get_hero_spellcasting(st)['slots']['1']['current'] == 2
