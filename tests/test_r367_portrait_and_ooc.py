"""Tests for r367:
1. OOC Master ('МАСТЕР · ВНЕ РОЛИ') receives recent public story & director NPCs without leaking campaign_bible/spoilers.
2. Portrait generator endpoints (/api/prototype/wizard/portrait/generate & /api/campaigns/{id}/hero-portrait/generate) save & serve JPEG cleanly.
3. Frontend portrait buttons use 2-step in-button confirm (no window.confirm) and solo:portrait-updated is wired.
"""
from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('SOLO_TEST', '1')

from PIL import Image
from solo.ooc_master import build_safe_ooc_context
from solo.portrait_gen import generate_wizard_portrait
from solo.storage import Store


def _sample_jpeg_b64() -> str:
    im = Image.new('RGB', (128, 128), color=(90, 60, 40))
    buf = io.BytesIO()
    im.save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode('ascii')


def test_ooc_context_includes_recent_story_and_director_npcs_without_spoilers(tmp_path):
    store = Store(tmp_path / 'ooc.sqlite3')
    cid = 'camp-ooc-test'
    state = {
        'hero': {'name': 'Тэлион', 'background': 'Следопыт из Сребролиста.', 'hp': 12, 'max_hp': 12, 'ac': 14},
        'location': 'Шёлковая вуаль',
        'locations': [{'name': 'Начало пути', 'npc': []}],
        'inventory': {'items': [{'name': 'Короткий лук', 'qty': 1, 'owner': 'hero'}]},
        'director': {
            'scene': {'location': 'Шёлковая вуаль', 'mood': 'tavern', 'time_of_day': 'ночь', 'weather': 'дождь'},
            'npcs': {
                'мадам-веспер': {
                    'name': 'Мадам Веспер',
                    'role': 'Хозяйка салона «Шёлковая вуаль»',
                    'location': 'Шёлковая вуаль',
                    'status': 'жив',
                    'facts': ['Спросила, что Тэлион узнал о пропавшей Лираэль'],
                }
            },
            'quests': {},
        },
        # Secret spoiler data that MUST NOT leak into OOC context
        'campaign_bible': {'chapters': [{'goal': 'СЕКРЕТНЫЙ_СПОЙЛЕР_КУЛЬТА'}]},
    }
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id, name, state, master, version, created) VALUES(?,?,?,?,?,?)',
            (cid, 'Шёпот в Улье', json.dumps(state, ensure_ascii=False), '{}', 3, 1.0),
        )
        db.execute(
            'INSERT INTO actions(id, campaign, request_id, original, plan, status, version, metrics, created) VALUES(?,?,?,?,?,?,?,?,?)',
            ('a1', cid, 'r1', 'Захожу', '{}', 'applied', 1, '{}', 1.0),
        )
        db.execute(
            'INSERT INTO events(id, action, campaign, before_state, after_state, results, narrative, narrative_status, undone, created) VALUES(?,?,?,?,?,?,?,?,?,?)',
            ('e1', 'a1', cid, '{}', '{}', '[]', 'Мадам Веспер спрашивает: «Что вам удалось разузнать о Лираэль?» [[NPC_REL:Мадам Веспер|+5|вежлив]]', 'complete', 0, 1.0),
        )
        # OOC event must be skipped from recent_story
        db.execute(
            'INSERT INTO actions(id, campaign, request_id, original, plan, status, version, metrics, created) VALUES(?,?,?,?,?,?,?,?,?)',
            ('a2', cid, 'r2', 'Мастер, что у меня есть?', '{}', 'applied', 2, '{}', 2.0),
        )
        db.execute(
            'INSERT INTO events(id, action, campaign, before_state, after_state, results, narrative, narrative_status, undone, created) VALUES(?,?,?,?,?,?,?,?,?,?)',
            ('e2', 'a2', cid, '{}', '{}', json.dumps([{'type': 'scripted', 'ooc': True}]), 'Короткий лук.', 'complete', 0, 2.0),
        )

    current = store.campaign(cid)
    ctx = build_safe_ooc_context(current, store=store)
    blob = json.dumps(ctx, ensure_ascii=False)

    assert 'Мадам Веспер' in blob
    assert 'Лираэль' in blob
    assert 'Следопыт из Сребролиста' in blob
    assert '[[NPC_REL' not in blob
    assert 'СЕКРЕТНЫЙ_СПОЙЛЕР_КУЛЬТА' not in blob
    assert len(ctx['recent_story']) == 1
    assert ctx['recent_story'][0]['player'] == 'Захожу'


def test_wizard_portrait_generation_roundtrip_mocked(tmp_path):
    import asyncio

    store = Store(tmp_path / 'port.sqlite3')
    b64 = _sample_jpeg_b64()

    class _FakeResp:
        status_code = 200
        text = ''
        def json(self):
            return {'choices': [{'message': {'images': [{'image_url': {'url': f'data:image/jpeg;base64,{b64}'}}]}}]}

    class _FakeClient:
        def __init__(self, *a, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **kw): return _FakeResp()

    class _FakeProfile:
        id = 'p1'
        base_url = 'https://routerai.ru/api/v1'

    class _FakeVault:
        def get(self, pid): return 'sk-test-key'

    class _FakeCS:
        active = 'p1'
        vault = _FakeVault()
        def profile(self, pid): return _FakeProfile()

    with patch('solo.portrait_gen.httpx.AsyncClient', _FakeClient):
        res = asyncio.run(
            generate_wizard_portrait(
                store, _FakeCS(), owner_id='wb-test-123', name='Тэлион',
                species_slug='elf-wood', class_slug='rogue', gender='m', backstory='Следопыт',
            )
        )
    assert res['url'].startswith('/api/assets-media/wb-test-123/')
    assert res['filename'].endswith('.jpg')


def test_portrait_frontend_wiring_and_csp_clean():
    root = Path(__file__).resolve().parent.parent / 'web'
    d20 = (root / 'd20-3d.js').read_text(encoding='utf-8')
    app = (root / 'v2/app.js').read_text(encoding='utf-8')
    css = (root / 'v2/app.css').read_text(encoding='utf-8')

    assert 'r367-2step-confirm' in d20
    assert 'syncPortrait(dialog, hero, cidArg)' in d20
    assert 'r367-fixed-portrait-listener' in app
    assert 'typeof renderSheet' not in app
    assert 'play-sheet-gen-portrait-btn' in app
    assert 'wiz-side-gen-portrait-btn' in app
    assert 'style="' not in d20 and 'style="' not in app and 'style="' not in css
