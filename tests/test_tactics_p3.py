"""Tests for Project 3: interactive props, LoS cover, barrel chain explosion, spell zones,
morale, reactions, peaceful combat exit, auto-loot & merchant trade_offers.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault('SOLO_TEST', '1')

from solo.combat_tactics import (
    activate_reaction,
    claim_combat_loot,
    classify_enemy_archetype,
    compute_cover_between,
    evaluate_enemy_morale,
    generate_biome_props,
    generate_combat_loot,
    haggle_shop,
    interact_prop,
    place_spell_zone,
    resolve_peaceful_combat_exit,
    shop_buy_item,
    shop_sell_item,
)
from solo.storage import Store, dump


def _make_store(tmp_path: Path):
    store = Store(tmp_path / 'solo.sqlite3')
    cid = 'camp-tac-test'
    st = {
        'location': 'Таверна',
        'active_combat_map': '/static/assets/combat/map_tavern.jpg',
        'hero': {'name': 'Бранн', 'level': 3, 'ac': 15, 'gold_gp': 100.0},
        'inventory': {'items': []},
        'nat20': {
            'combat': {'active': True},
            'runtime': {
                'actors': [
                    {'id': 'b1', 'kind': 'enemy', 'name': 'Bandit', 'hp': {'current': 2, 'max': 11}},
                    {'id': 'z1', 'kind': 'enemy', 'name': 'Zombie', 'hp': {'current': 2, 'max': 22}},
                ]
            },
        },
    }
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id,name,state,master,version,created) VALUES(?,?,?,?,?,?)',
            (cid, 'Тактический тест', dump(st), dump({}), 1, 1.0),
        )
    return store, cid


def test_props_los_cover_and_chain_barrel_explosion(tmp_path: Path):
    store, cid = _make_store(tmp_path)
    props = generate_biome_props('/static/assets/combat/map_tavern.jpg')
    # Pillar sits at (5, 4): ray from (2, 4) to (8, 4) crosses (5, 4) -> half cover (+2 AC)
    cov = compute_cover_between(props, (2, 4), (8, 4))
    assert cov['cover'] == 'half' and cov['ac_bonus'] == 2

    # Chain explosion: barrel-1 (8,4) and barrel-2 (9,4) are adjacent -> both detonate!
    exp = interact_prop(store, cid, 'barrel-1', 'detonate')
    assert len(exp['chain']) == 2
    assert exp['damage'] >= 6

    # Chest yields gold
    ch = interact_prop(store, cid, 'chest-1')
    assert ch['gold_gained'] == 18


def test_spell_zones_morale_and_reactions(tmp_path: Path):
    store, cid = _make_store(tmp_path)
    zone = place_spell_zone(store, cid, 'web', 6, 5)
    assert zone['name'] == 'Паутина' and zone['difficult'] is True

    assert classify_enemy_archetype('Bandit Captain') == 'boss'
    assert classify_enemy_archetype('Goblin Archer') == 'archer'

    actors = store.campaign(cid)['state']['nat20']['runtime']['actors']
    morale = evaluate_enemy_morale(actors)
    # Bandit at 2/11 breaks morale; Zombie is mindless and never breaks
    assert [m['id'] for m in morale] == ['b1']

    r1 = activate_reaction(store, cid, 'shield')
    assert r1['reaction_used'] is True
    with pytest.raises(ValueError):
        activate_reaction(store, cid, 'opportunity_attack')
    r2 = activate_reaction(store, cid, 'reset')
    assert r2['reaction_used'] is False


def test_peaceful_combat_exit_bribe_and_surrender(tmp_path: Path):
    store, cid = _make_store(tmp_path)
    res = resolve_peaceful_combat_exit(store, cid, 'bribe', bribe_gp=30)
    assert res['success'] is True
    camp = store.campaign(cid)
    assert camp['state']['nat20']['combat'] is None
    assert camp['state']['hero']['gold_gp'] == 70.0


def test_auto_loot_and_shop_trade_offers(tmp_path: Path):
    store, cid = _make_store(tmp_path)
    loot = generate_combat_loot(store, cid, enemies_count=2)
    assert len(loot) == 3
    claimed = claim_combat_loot(store, cid, claim_all=True)
    assert len(claimed['claimed']) == 3
    assert claimed['gold_gp'] == 124.0  # 100 + 24

    resolve_peaceful_combat_exit(store, cid, "surrender")
    from solo.director import apply_director_directives, extract_director_directives
    apply_director_directives(store, cid, extract_director_directives("[[OPEN_SHOP:Трактирщик]]")[1])
    bought = shop_buy_item(store, cid, 'healing-potion', qty=1)
    assert bought['paid_gp'] == 50.0 and bought['gold_gp'] == 74.0

    sold = shop_sell_item(store, cid, 'healing-potion', qty=1)
    assert sold['payout_gp'] == 25.0 and sold['gold_gp'] == 99.0

    with store.connection(False) as db:
        cnt = db.execute('SELECT COUNT(*) FROM trade_offers WHERE campaign=?', (cid,)).fetchone()[0]
    assert cnt == 2

    hag = haggle_shop(store, cid)
    assert 'summary' in hag


def test_tactics_frontend_csp_clean():
    root = Path(__file__).resolve().parent.parent / 'web' / 'v2'
    for fname in ('tactics.css', 'tactics-ui.js'):
        txt = (root / fname).read_text(encoding='utf-8')
        assert 'style="' not in txt, f'Inline style in {fname}'
        assert 'https://' not in txt and 'http://' not in txt, f'External URL in {fname}'
