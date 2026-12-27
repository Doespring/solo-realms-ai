"""Tests for r363: optional gentle ambient, zero auto paid images, narrative-only merchant trading."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault('SOLO_TEST', '1')

from solo.combat_tactics import get_tactics_snapshot, haggle_shop, shop_buy_item, shop_sell_item
from solo.director import apply_director_directives, extract_director_directives
from solo.storage import Store, dump


def _make_store(tmp_path: Path):
    store = Store(tmp_path / 'solo.sqlite3')
    cid = 'camp-r363'
    st = {
        'location': 'Лесная тропа',
        'hero': {'name': 'Алрик', 'level': 3, 'gold_gp': 100.0},
        'economy': {'items': [], 'wallet_cp': 10000, 'equipment': {}, 'merchants': []},
        'nat20': {'combat': None},
    }
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id,name,state,master,version,created) VALUES(?,?,?,?,?,?)',
            (cid, 'Тест r363', dump(st), dump({}), 1, 1.0),
        )
    return store, cid


def test_shop_blocked_without_real_merchant_and_opens_via_narrative_tag(tmp_path: Path):
    store, cid = _make_store(tmp_path)
    snap = get_tactics_snapshot(store, cid)
    assert snap['shop_available'] is False

    # Buying, selling, haggling out of thin air MUST fail
    with pytest.raises(ValueError, match='Рядом нет торговца'):
        shop_buy_item(store, cid, 'rations', qty=1)
    with pytest.raises(ValueError, match='Рядом нет торговца'):
        haggle_shop(store, cid)

    # Narrator introduces a real merchant in the scene
    clean, dirs = extract_director_directives('Купец Борис раскладывает товары.\n[[OPEN_SHOP:Купец Борис]]')
    assert 'OPEN_SHOP' not in clean
    apply_director_directives(store, cid, dirs, turn_num=2)

    snap2 = get_tactics_snapshot(store, cid)
    assert snap2['shop_available'] is True
    assert snap2['shop']['merchant_name'] == 'Купец Борис'

    res = shop_buy_item(store, cid, 'rations', qty=1)
    assert res['paid_gp'] == 1.0

    # Moving to another location automatically closes the merchant!
    _, dirs2 = extract_director_directives('[[SET_SCENE:Старая башня|dungeon]]')
    apply_director_directives(store, cid, dirs2, turn_num=3)
    assert get_tactics_snapshot(store, cid)['shop_available'] is False
    with pytest.raises(ValueError, match='Рядом нет торговца'):
        shop_sell_item(store, cid, 'rations', qty=1)


def test_ambient_off_by_default_no_lavka_button_and_confirm_on_paid_art():
    root = Path(__file__).resolve().parent.parent / 'web/v2'
    amb = (root / 'ambient.js').read_text(encoding='utf-8')
    assert "localStorage.getItem('solo-ambient-on') === 'on'" in amb
    assert "'sawtooth'" not in amb

    tac = (root / 'tactics-ui.js').read_text(encoding='utf-8')
    assert 'btn-quick-shop' not in tac
    assert 'Лавка' not in tac

    dir_ui = (root / 'director-ui.js').read_text(encoding='utf-8')
    assert 'window.confirm(' in dir_ui
    assert 'dir-auto-vis-chk' not in dir_ui
    assert 'dir-amb-on-chk' in dir_ui
