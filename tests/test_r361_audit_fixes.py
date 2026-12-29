"""Regression tests for every P0 & P1 defect fixed in r361."""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault('SOLO_TEST', '1')

from solo.chronicle_export import build_chronicle_data, render_chronicle_html, render_chronicle_pdf
from solo.combat_tactics import (
    activate_reaction,
    claim_combat_loot,
    generate_combat_loot,
    interact_prop,
    resolve_peaceful_combat_exit,
    shop_buy_item,
    shop_sell_item,
)
from solo.inventory import InventoryEngine
from solo.saas import BYOK_OVERRIDE, ensure_saas_schema
from solo.srd_adventures import launch_adventure
from solo.storage import Store, dump


def _combat_store(tmp_path: Path):
    store = Store(tmp_path / 'solo.sqlite3')
    ensure_saas_schema(store)
    cid = 'camp-r361'
    st = {
        'location': 'Таверна',
        'active_combat_map': '/static/assets/combat/map_tavern.jpg',
        'hero': {'name': 'Бранн', 'level': 3, 'ac': 15, 'hp': 24, 'max_hp': 24, 'gold_gp': 100.0},
        'economy': {'items': [], 'wallet_cp': 10000, 'equipment': {}, 'merchants': []},
        'nat20': {
            'hero': {'hp_current': 24, 'hp_max': 24},
            'combat': {
                'active': True,
                'commands': ['c1'],
                'view': {
                    'encounter_ids': ['bandit-1'],
                    'tracked_hp': {'hero': 24, 'bandit-1': 18},
                    'dead_ids': [],
                    'initiative': [
                        {'entity_id': 'hero', 'name': 'Бранн', 'hp_current': 24, 'hp_max': 24, 'ac': 15, 'position': [2, 4, 0]},
                        {'entity_id': 'bandit-1', 'name': 'Bandit', 'hp_current': 18, 'hp_max': 18, 'ac': 12, 'position': [8, 5, 0]},
                    ],
                },
            },
        },
    }
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id,name,state,master,version,created,user_id) VALUES(?,?,?,?,?,?,?)',
            (cid, 'Тест r361', dump(st), dump({}), 1, 1.0, 1),
        )
    return store, cid


def test_p0_barrel_explosion_applies_real_nat20_hp_damage(tmp_path: Path):
    store, cid = _combat_store(tmp_path)
    # bandit-1 sits at (8, 5), within 10ft (1 cell) of barrel-1 (8, 4) and barrel-2 (9, 4)
    exp = interact_prop(store, cid, 'barrel-1', 'detonate')
    assert len(exp['chain']) == 2
    assert len(exp['affected']) >= 1
    camp = store.campaign(cid)
    combat = camp['state']['nat20']['combat']
    assert combat['view']['tracked_hp']['bandit-1'] < 18
    assert combat['python_hp_overrides']['bandit-1'] == combat['view']['tracked_hp']['bandit-1']
    assert combat['python_overrides_at_cmd'] == 1


def test_p0_shield_reaction_writes_nat20_combat_ac_override(tmp_path: Path):
    store, cid = _combat_store(tmp_path)
    res = activate_reaction(store, cid, 'shield')
    assert res['ac'] == 20
    combat = store.campaign(cid)['state']['nat20']['combat']
    assert combat['python_ac_overrides']['hero'] == 20
    assert combat['python_overrides_at_cmd'] == 1
    assert combat['view']['initiative'][0]['ac'] == 20


def test_p0_peaceful_exit_sets_nat20_combat_to_none(tmp_path: Path):
    store, cid = _combat_store(tmp_path)
    res = resolve_peaceful_combat_exit(store, cid, 'bribe', bribe_gp=25)
    assert res['success'] is True
    st = store.campaign(cid)['state']
    assert st['nat20']['combat'] is None
    assert st['economy']['wallet_cp'] == 7500
    assert st['hero']['gold_gp'] == 75.0


def test_p0_loot_and_shop_mutate_real_inventory_economy(tmp_path: Path):
    store, cid = _combat_store(tmp_path)
    generate_combat_loot(store, cid, enemies_count=2)
    claim_combat_loot(store, cid, claim_all=True)

    st = store.campaign(cid)['state']
    eng = InventoryEngine(st)
    assert eng.data.wallet_cp == 12400  # 100 + 24 gp
    assert any(it.catalog == 'healing_potion' for it in eng.data.items)

    resolve_peaceful_combat_exit(store, cid, "surrender")
    from solo.director import apply_director_directives, extract_director_directives
    apply_director_directives(store, cid, extract_director_directives("[[OPEN_SHOP:Трактирщик]]")[1])
    shop_buy_item(store, cid, 'rations', qty=2)
    st2 = store.campaign(cid)['state']
    eng2 = InventoryEngine(st2)
    assert eng2.data.wallet_cp == 12200
    assert any(it.catalog == 'rations' and it.quantity == 2 for it in eng2.data.items)

    shop_sell_item(store, cid, 'rations', qty=1)
    st3 = store.campaign(cid)['state']
    eng3 = InventoryEngine(st3)
    assert any(it.catalog == 'rations' and it.quantity == 1 for it in eng3.data.items)


def test_p1_share_html_uses_external_css_for_strict_csp(tmp_path: Path):
    store, cid = _combat_store(tmp_path)
    data = build_chronicle_data(store, cid)
    share_html = render_chronicle_html(data, store, cid, standalone=False)
    assert '<style' not in share_html.lower()
    assert '/static/v2/chronicle-share.css' in share_html
    dl_html = render_chronicle_html(data, store, cid, standalone=True)
    assert '<style>' in dl_html
    pdf_bytes = render_chronicle_pdf(data, store, cid)
    assert pdf_bytes.startswith(b'%PDF-')


def test_p1_srd_adventure_builds_real_nat20_wizard_pregen(tmp_path: Path):
    store = Store(tmp_path / 'solo.sqlite3')
    ensure_saas_schema(store)
    res = launch_adventure(store, 'sunken-observatory', user_id=2, pregen_id='obs-wizard')
    camp = store.campaign(res['id'])
    nat_hero = camp['state']['nat20']['hero']
    assert camp['state']['hero']['name'] == 'Эландра'
    assert nat_hero['species_slug'] == 'elf-high'
    assert nat_hero['character_level'] == 4
    assert 'wizard' in (nat_hero.get('classes') or {})


def test_p0_byok_contextvar_and_no_welcome_templates_shelf():
    tok = BYOK_OVERRIDE.set(('https://example.test/v1', 'sk-user-key-123456'))
    try:
        assert BYOK_OVERRIDE.get() == ('https://example.test/v1', 'sk-user-key-123456')
    finally:
        BYOK_OVERRIDE.reset(tok)
    assert BYOK_OVERRIDE.get() is None

    saas_ui = (Path(__file__).resolve().parent.parent / 'web/v2/saas-ui.js').read_text(encoding='utf-8')
    assert 'saas-adv-shelf' not in saas_ui
    assert 'mountAdventuresShelf' not in saas_ui
    # Also verify CSP cleanliness on chronicle-share.css
    share_css = (Path(__file__).resolve().parent.parent / 'web/v2/chronicle-share.css').read_text(encoding='utf-8')
    assert 'https://' not in share_css and 'http://' not in share_css


def test_p0_http_invite_registration_and_admin_idor_guards(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient
    from solo.app import create_app
    from solo.saas import create_invite, update_saas_settings

    monkeypatch.setenv('SOLO_TEST', '1')
    app = create_app(db=tmp_path / 'solo.sqlite3', web_auth=True)
    store = app.state.store
    auth_store = app.state.auth_store
    client = TestClient(app, base_url='http://127.0.0.1:8765')

    # Public fonts & chronicle-share.css accessible without login
    assert client.get('/static/v2/chronicle-share.css').status_code == 200
    assert client.get('/static/visual/fonts/ui-regular.ttf').status_code == 200

    # Seed owner (user 1)
    r_own = client.post('/auth/setup', data={'email': 'owner@test.local', 'name': 'Owner', 'password': 'password123'}, follow_redirects=False)
    assert r_own.status_code == 303
    assert auth_store.user_count() == 1

    # Enable invite-only registration and create 1 invite
    update_saas_settings(store, {'allow_register': False, 'invite_only': True})
    inv = create_invite(store, max_uses=1, note='friend', created_by=1)

    anon = TestClient(app, base_url='http://127.0.0.1:8765')
    pg = anon.get('/auth/setup')
    assert pg.status_code == 200 and 'name="invite"' in pg.text

    # Bad invite rejected with 403
    bad = anon.post('/auth/setup', data={'email': 'u2@test.local', 'name': 'UserTwo', 'password': 'password123', 'invite': 'WRONG'}, follow_redirects=False)
    assert bad.status_code == 403

    # Valid invite succeeds & logs in User 2
    ok = anon.post('/auth/setup', data={'email': 'u2@test.local', 'name': 'UserTwo', 'password': 'password123', 'invite': inv['code']}, follow_redirects=False)
    assert ok.status_code == 303

    # User 2 MUST be blocked (403) from admin & server AI settings
    assert anon.get('/api/admin/overview').status_code == 403
    assert anon.get('/api/ai/profiles').status_code == 403
    assert anon.get('/api/ai/costs').status_code == 403
    # User 2 CAN access their own new world-builder draft (no false 403)
    assert anon.get('/api/world-builder/fresh-draft-u2/assets').status_code == 200

