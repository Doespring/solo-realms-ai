from __future__ import annotations

import json
import pytest

from solo.scene_journal import build_scene_journal, mutate_player_note, set_combat_map
from solo.storage import Store, dump


def _seed_journal_campaign(tmp_path) -> tuple[Store, str]:
    store = Store(tmp_path / 'journal.sqlite3')
    cid = 'camp-j1'
    state = {
        'location': 'Таверна «Сломанный рог»',
        'game_minutes': 1440 + 19 * 60 + 30,
        'campaign_bible': 'СЕКРЕТНЫЙ_СПОЙЛЕР_БИБЛИИ_КАМПАНИИ',
        'private_facts': ['СЕКРЕТНЫЙ_ФАКТ_МАСТЕРА'],
        'source_text': 'СЕКРЕТНЫЙ_ТЕКСТ_МОДУЛЯ',
        'locations': [
            {
                'name': 'Таверна «Сломанный рог»',
                'description': 'Тёплый зал с потрескивающим камином и запахом эля.',
                'npc': [
                    {
                        'name': 'Марта',
                        'role': 'Хозяйка таверны',
                        'attitude': 'дружелюбна',
                        'present': True,
                        'secrets': 'СЕКРЕТ_МАРТЫ_ШПИОН',
                    },
                ],
            },
            {
                'name': 'Северные ворота',
                'npc': [
                    {'name': 'Капитан Бран', 'role': 'Начальник стражи', 'present': True},
                ],
            },
        ],
        'quests': [
            {'title': 'Разузнать о пропавшем караване', 'status': 'active'},
        ],
    }
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id, name, state, master, version, created) VALUES(?, ?, ?, ?, ?, ?)',
            (cid, 'Хроники Севера', dump(state), '{}', 1, 1.0),
        )
    ev = store.record_scenario(cid, 'req-1', 'Осматриваюсь', lambda _st: [dict(type='scripted', text='Старт')])
    with store.connection(True) as db:
        db.execute('UPDATE events SET narrative=? WHERE id=?', ('У стойки вас приветливо встречает Марта, наливая горячий эль.', ev['id']))
        # Private memory record MUST NOT leak into public journal
        db.execute(
            """INSERT INTO memory_records(record_key, campaign, event_id, kind, provenance, truth, scope, location_id, content, importance, game_minutes, source_ref, created)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ('priv-1', cid, ev['id'], 'quest', 'scenario', 'fact', 'private', '', 'ТАЙНЫЙ_ЗАГОВОР_КУЛЬТА', 10, 10, 'test', 1.0),
        )
        # Public quest memory record SHOULD appear
        db.execute(
            """INSERT INTO memory_records(record_key, campaign, event_id, kind, provenance, truth, scope, location_id, content, importance, game_minutes, source_ref, created)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ('pub-1', cid, ev['id'], 'quest', 'scenario', 'fact', 'public', '', 'Найти старую мельницу у тракта', 8, 10, 'test', 1.0),
        )
    return store, cid


def test_scene_journal_excludes_spoilers_and_includes_public_data(tmp_path):
    store, cid = _seed_journal_campaign(tmp_path)
    j = build_scene_journal(store, cid)
    blob = json.dumps(j, ensure_ascii=False)

    assert j['scene']['location'] == 'Таверна «Сломанный рог»'
    assert j['scene']['time'] == 'День 2, 19:30'
    # Only Martha was introduced in visible narrative; Captain Bran must stay hidden until met!
    assert len(j['npcs']) == 1
    assert j['npcs'][0]['name'] == 'Марта'
    assert j['npcs'][0]['here'] is True
    assert 'Капитан Бран' not in blob
    assert any('караване' in q['text'] for q in j['quests'])
    assert any('мельницу' in q['text'] for q in j['quests'])

    # Zero spoiler leaks
    for forbidden in (
        'СЕКРЕТНЫЙ_СПОЙЛЕР_БИБЛИИ_КАМПАНИИ',
        'СЕКРЕТНЫЙ_ФАКТ_МАСТЕРА',
        'СЕКРЕТНЫЙ_ТЕКСТ_МОДУЛЯ',
        'СЕКРЕТ_МАРТЫ_ШПИОН',
        'ТАЙНЫЙ_ЗАГОВОР_КУЛЬТА',
    ):
        assert forbidden not in blob


def test_player_notes_crud(tmp_path):
    store, cid = _seed_journal_campaign(tmp_path)

    j1 = mutate_player_note(store, cid, 'add', text='Спросить Марту про старый ключ')
    assert len(j1['notes']) == 1
    nid = j1['notes'][0]['id']
    assert j1['notes'][0]['done'] is False

    j2 = mutate_player_note(store, cid, 'toggle', note_id=nid)
    assert j2['notes'][0]['done'] is True

    j3 = mutate_player_note(store, cid, 'delete', note_id=nid)
    assert j3['notes'] == []

    with pytest.raises(ValueError):
        mutate_player_note(store, cid, 'add', text='   ')


def test_set_combat_map_validation_and_persistence(tmp_path):
    store, cid = _seed_journal_campaign(tmp_path)

    saved = set_combat_map(store, cid, '/static/assets/combat/map_tavern.jpg?v=r326')
    assert saved == '/static/assets/combat/map_tavern.jpg?v=r326'
    assert build_scene_journal(store, cid)['active_combat_map'] == saved

    saved2 = set_combat_map(store, cid, '/api/assets/camp-j1/map1.jpg')
    assert saved2 == '/api/assets/camp-j1/map1.jpg'

    cleared = set_combat_map(store, cid, 'auto')
    assert cleared == ''
    assert build_scene_journal(store, cid)['active_combat_map'] == ''

    with pytest.raises(ValueError):
        set_combat_map(store, cid, 'javascript:alert(1)')
    with pytest.raises(ValueError):
        set_combat_map(store, cid, 'https://evil.example/map.jpg')
