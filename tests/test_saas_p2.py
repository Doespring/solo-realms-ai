"""Tests for Project 2: Multi-user IDOR isolation, quotas, BYOK Fernet encryption, invites,
shareable chronicles, one-click SRD adventures & zero PHB 2024 leaks.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault('SOLO_TEST', '1')

from solo.saas import (
    QuotaExceededError,
    admin_update_user_quota,
    bind_asset_owner,
    bind_campaign_owner,
    check_and_consume_quota,
    check_asset_access,
    check_campaign_access,
    consume_invite,
    create_invite,
    create_shared_chronicle,
    delete_user_byok,
    ensure_saas_schema,
    get_shared_chronicle,
    get_user_byok_decrypted,
    get_user_byok_masked,
    get_user_quota_summary,
    list_campaigns_for_user,
    revoke_shared_chronicle,
    save_user_byok,
)
from solo.srd_adventures import ADVENTURES, launch_adventure, list_adventures
from solo.storage import Store, dump


def _make_store(tmp_path: Path) -> Store:
    store = Store(tmp_path / 'solo.sqlite3')
    ensure_saas_schema(store)
    return store


def _seed_campaign(store: Store, cid: str, name: str, user_id: int) -> None:
    st = {'hero': {'name': 'H', 'level': 1}, 'nat20': {'runtime': {'hero': {'character_level': 1}}}}
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id,name,state,master,version,created,user_id) VALUES(?,?,?,?,?,?,?)',
            (cid, name, dump(st), dump({}), 1, 1.0, user_id),
        )


def test_user_a_cannot_access_user_b_campaigns_or_assets(tmp_path: Path):
    store = _make_store(tmp_path)
    _seed_campaign(store, 'camp-a', 'A Tale', 2)
    _seed_campaign(store, 'camp-b', 'B Tale', 3)
    bind_asset_owner(store, 'draft-a', 2)
    bind_asset_owner(store, 'draft-b', 3)

    user_admin = {'id': 1, 'name': 'Admin'}
    user_a = {'id': 2, 'name': 'Alice'}
    user_b = {'id': 3, 'name': 'Bob'}

    # Campaign list isolation
    assert [c['id'] for c in list_campaigns_for_user(store, user_a)] == ['camp-a']
    assert [c['id'] for c in list_campaigns_for_user(store, user_b)] == ['camp-b']
    assert {c['id'] for c in list_campaigns_for_user(store, user_admin)} == {'camp-a', 'camp-b'}

    # Campaign IDOR checks
    assert check_campaign_access(store, 'camp-a', user_a, require_owner=True) is True
    assert check_campaign_access(store, 'camp-b', user_a, require_owner=True) is False
    assert check_campaign_access(store, 'camp-b', user_admin, require_owner=True) is True

    # Asset / PDF / media IDOR checks
    assert check_asset_access(store, 'draft-a', user_a, require_owner=True) is True
    assert check_asset_access(store, 'draft-b', user_a, require_owner=True) is False
    assert check_asset_access(store, 'camp-b', user_a, require_owner=True) is False
    assert check_asset_access(store, 'unknown-owner', user_a, require_owner=True) is False


def test_quotas_bonus_and_byok_fernet_encryption(tmp_path: Path):
    store = _make_store(tmp_path)
    admin_update_user_quota(store, 2, {'turn_limit': 2, 'image_limit': 1})

    r1 = check_and_consume_quota(store, 2, 'turn', cost_rub=0.04)
    r2 = check_and_consume_quota(store, 2, 'turn', cost_rub=0.04)
    assert r1['allowed'] and r2['used'] == 2

    with pytest.raises(QuotaExceededError):
        check_and_consume_quota(store, 2, 'turn', cost_rub=0.04)

    # Bonus turns unlock quota
    admin_update_user_quota(store, 2, {'add_bonus_turns': 1})
    assert check_and_consume_quota(store, 2, 'turn', cost_rub=0.04)['allowed']

    # BYOK stores encrypted secret (never plaintext in DB!) and bypasses turn quota
    secret_key = 'sk-test-super-secret-value-123456'
    masked = save_user_byok(store, 2, api_key=secret_key)
    assert masked['configured'] and '123456' not in masked['key_hint']
    with store.connection(False) as db:
        raw_row = db.execute('SELECT api_key_enc FROM user_byok WHERE user_id=2').fetchone()['api_key_enc']
    assert secret_key not in raw_row
    dec = get_user_byok_decrypted(store, 2)
    assert dec is not None and dec[1] == secret_key
    # With active BYOK, quota limit is bypassed
    assert check_and_consume_quota(store, 2, 'turn', cost_rub=0.0)['using_byok'] is True
    assert delete_user_byok(store, 2) is True
    assert get_user_byok_masked(store, 2)['configured'] is False


def test_invites_and_shared_chronicles(tmp_path: Path):
    store = _make_store(tmp_path)
    inv = create_invite(store, max_uses=2, note='friends', created_by=1)
    assert consume_invite(store, inv['code']) is True
    assert consume_invite(store, inv['code']) is True
    assert consume_invite(store, inv['code']) is False  # exhausted

    sh = create_shared_chronicle(store, 'camp-x', 2, 'Пепельный маяк', '<!doctype html><html><body>OK</body></html>')
    got = get_shared_chronicle(store, sh['token'])
    assert got is not None and 'OK' in got['html_snapshot']
    assert revoke_shared_chronicle(store, 'camp-x', sh['token']) is True
    assert get_shared_chronicle(store, sh['token']) is None


def test_three_original_srd_adventures_and_no_phb_leak(tmp_path: Path, monkeypatch):
    monkeypatch.setenv('SOLO_CONTENT_PACK', 'srd')
    advs = list_adventures()
    assert len(advs) == 3
    slugs = {a['slug'] for a in advs}
    assert slugs == {'ash-lighthouse', 'red-pass-caravan', 'sunken-observatory'}

    # Ensure zero references to copyrighted PHB 2024 / Wizards module names
    blob = str(ADVENTURES).lower()
    for banned in ('strahd', 'ravenloft', 'curse of', 'phandelver', 'baldurs gate', 'waterdeep', 'spelljammer', 'eberron', 'tasha', 'xanathar'):
        assert banned not in blob, f'Unexpected non-SRD reference: {banned}'

    store = _make_store(tmp_path)
    launched = launch_adventure(store, 'ash-lighthouse', user_id=2, pregen_id='harbor-rogue')
    assert launched['backend'] == 'nat20'
    camp = store.campaign(launched['id'])
    assert camp['state']['hero']['name'] == 'Нита'
    assert camp['state']['director']['scene']['mood'] == 'sea'
    assert 'relight-beacon' in camp['state']['director']['quests']
    assert 'torvald' in camp['state']['director']['npcs']
    assert check_campaign_access(store, launched['id'], {'id': 2}, require_owner=True) is True
    assert check_campaign_access(store, launched['id'], {'id': 3}, require_owner=True) is False


def test_saas_frontend_csp_clean():
    root = Path(__file__).resolve().parent.parent / 'web' / 'v2'
    for fname in ('saas.css', 'saas-ui.js'):
        txt = (root / fname).read_text(encoding='utf-8')
        assert 'style="' not in txt, f'Inline style in {fname}'
        assert 'https://' not in txt and 'http://' not in txt, f'External URL in {fname}'
