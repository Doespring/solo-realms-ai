"""Tests for Project 1: Living Campaign Director, FTS5 memory, visuals, ambient & Chronicle export."""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault('SOLO_TEST', '1')

from solo.chronicle_export import build_chronicle_data, build_recap_deterministic, render_chronicle_html, render_chronicle_pdf
from solo.director import (
    DirectorStreamSanitizer,
    apply_director_directives,
    attitude_label_ru,
    build_director_prompt_block,
    detect_mood_from_scene,
    director_public_snapshot,
    extract_director_directives,
    retrieve_director_memories,
    strip_director_tags,
)
from solo.scene_journal import build_scene_journal
from solo.storage import Store, dump


def _make_store(tmp_path: Path):
    store = Store(tmp_path / 'solo.sqlite3')
    cid = 'camp-dir-test'
    state = {
        'location': 'Трактир «Ржавый якорь»',
        'hero': {'name': 'Алрик', 'level': 2, 'species': 'Человек', 'class_name': 'Чародей'},
        'campaign_bible': {
            'acts': [
                {'id': 'act-1', 'title': 'Тайна маяка'},
                {'id': 'act-2', 'title': 'Заговор гильдии (спойлер)'},
            ],
            'npcs': [
                {'id': 'mara', 'name': 'Мара', 'role': 'трактирщица', 'private_facts': ['Шпионка культа']},
            ],
        },
        'private_facts': ['Секретный босс в подвале'],
    }
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO campaigns(id,name,state,master,version,created) VALUES(?,?,?,?,?,?)',
            (cid, 'Испытание Режиссёра', dump(state), dump({}), 1, 1.0),
        )
        db.execute(
            'INSERT INTO actions(id,campaign,request_id,original,plan,status,version,metrics,created) VALUES(?,?,?,?,?,?,?,?,?)',
            ('act-1', cid, 'req-1', 'Захожу в таверну', dump({}), 'applied', 1, dump({}), 2.0),
        )
        db.execute(
            'INSERT INTO events(id,action,campaign,before_state,after_state,results,narrative,narrative_status,undone,created) VALUES(?,?,?,?,?,?,?,?,?,?)',
            ('ev-1', 'act-1', cid, dump(state), dump(state), dump([]), 'В зале пахнет дымом и мокрой шерстью. Мара протирает стойку.', 'complete', 0, 2.0),
        )
    return store, cid


def test_extract_and_strip_director_tags_preserves_show_asset():
    raw = (
        'Мара хмурится, услышав имя барона.\n\n'
        '[[SHOW_ASSET:asset_01]]\n'
        '[[SET_SCENE:Гавань Пепла|rain|ночь|ливень]]\n'
        '[[NPC_REL:Мара|+15|защитил трактир]]\n'
        '[[NPC_FACT:Мара|союзник|Знает про тайный ход под пирсом]]\n'
        '[[QUEST:beacon|active|Огонь маяка|Узнать, кто погасил фонарь]]\n'
        '[[MILESTONE:act-1|Раскрыта тайна первого акта]]\n'
        '[[MEMORY:Мара|Герой пообещал вернуть долг старому смотрителю]]\n'
        '[[COMPANION_REACT:Лира|Я бы ей не доверяла, но путь свободен.]]\n'
    )
    clean, dirs = extract_director_directives(raw)
    assert '[[SHOW_ASSET:asset_01]]' in clean
    assert 'NPC_REL' not in clean
    assert 'QUEST' not in clean
    assert 'MILESTONE' not in clean
    assert 'SET_SCENE' not in clean
    assert 'MEMORY' not in clean
    assert 'COMPANION_REACT' not in clean
    assert len(dirs['scenes']) == 1 and dirs['scenes'][0]['mood'] == 'rain'
    assert dirs['npc_rel'][0]['delta'] == 15
    assert dirs['npc_fact'][0]['status'] == 'союзник'
    assert dirs['quests'][0]['id'] == 'beacon'
    assert dirs['milestones'][0]['act_id'] == 'act-1'
    assert dirs['memories'][0]['entity'] == 'Мара'
    assert dirs['companion_react'][0]['name'] == 'Лира'


def test_stream_sanitizer_blocks_split_tags():
    san = DirectorStreamSanitizer(drop_show_asset=True)
    chunks = [
        'Тёплый свет ',
        'свечи. [[NPC_',
        'REL:Мара|+10|помог',
        ']] Конец [[SET_SCENE:Лес',
        '|forest]] фразы [ок]',
    ]
    shown = ''.join(san.feed(c) for c in chunks) + san.flush()
    assert '[[' not in shown
    assert 'NPC_REL' not in shown
    assert 'SET_SCENE' not in shown
    assert 'Тёплый свет свечи.' in shown
    assert 'Конец' in shown
    assert '[ок]' in shown


def test_director_apply_memory_and_spoiler_free_snapshot(tmp_path: Path):
    store, cid = _make_store(tmp_path)
    raw = (
        '[[SET_SCENE:Гавань Пепла|sea|закат|ветер]]\n'
        '[[NPC_REL:Мара|+35|спас сына]]\n'  # clamped to +25
        '[[NPC_FACT:Мара|союзник|Видела чёрную лодку]]\n'
        '[[QUEST:boat|active|Чёрная лодка|Найти пристань]]\n'
        '[[MILESTONE:act-1|Акт 1 завершён]]\n'
        '[[MEMORY:Пирс|Чёрная лодка уходит в полночь]]'
    )
    _, dirs = extract_director_directives(raw)
    res = apply_director_directives(store, cid, dirs, event_id='ev-1', turn_num=2)
    assert res['scene_changed'] is True
    assert res['new_mood'] == 'sea'
    assert any(c['type'] == 'milestone' for c in res['changes'])

    snap = director_public_snapshot(store, cid)
    assert snap['scene']['location'] == 'Гавань Пепла'
    assert snap['scene']['mood'] == 'sea'
    assert snap['npcs'][0]['name'] == 'Мара'
    assert snap['npcs'][0]['relation'] == 25  # clamped!
    assert snap['npcs'][0]['attitude'] == attitude_label_ru(25)
    assert snap['quests'][0]['title'] == 'Чёрная лодка'
    assert snap['milestone_offer']['target_level'] == 3
    # Spoiler checks
    blob = str(snap)
    assert 'Шпионка культа' not in blob
    assert 'Заговор гильдии' not in blob
    assert 'Секретный босс' not in blob

    mems = retrieve_director_memories(store, cid, query='лодка', location='Гавань')
    assert any('лодку' in m['content'].lower() or 'лодка' in m['content'].lower() for m in mems)

    sj = build_scene_journal(store, cid)
    assert 'director' in sj
    assert 'Шпионка культа' not in str(sj)

    pb = build_director_prompt_block(store, store.campaign(cid), query='лодка')
    assert 'Мара' in pb and 'Чёрная лодка' in pb


def test_chronicle_html_and_pdf_export(tmp_path: Path):
    store, cid = _make_store(tmp_path)
    _, dirs = extract_director_directives(
        '[[NPC_REL:Мара|+10|уважаемый гость]]\n[[QUEST:q1|done|Найти таверну|Готово]]'
    )
    apply_director_directives(store, cid, dirs, event_id='ev-1', turn_num=2)

    data = build_chronicle_data(store, cid)
    recap = build_recap_deterministic(data)
    assert 'Алрик' in recap

    doc_html = render_chronicle_html(data, store, cid)
    assert '<script' not in doc_html.lower()
    assert 'https://' not in doc_html
    assert 'Мара' in doc_html
    assert 'Шпионка культа' not in doc_html

    pdf_bytes = render_chronicle_pdf(data, store, cid)
    assert pdf_bytes.startswith(b'%PDF-')
    assert len(pdf_bytes) > 2000


def test_mood_detection_and_strip_incomplete():
    assert detect_mood_from_scene('Таверна «Золотой ёж»') == 'tavern'
    assert detect_mood_from_scene('Подземелье склепа') == 'dungeon'
    assert detect_mood_from_scene('Гавань', in_combat=True) == 'battle'
    assert strip_director_tags('Привет [[NPC_REL:Мара|+5', drop_incomplete=True) == 'Привет'


def test_v2_frontend_csp_clean():
    root = Path(__file__).resolve().parent.parent / 'web' / 'v2'
    for fname in ('ambient.js', 'director-ui.js', 'director.css', 'index.html'):
        txt = (root / fname).read_text(encoding='utf-8')
        assert 'style="' not in txt, f'Inline style found in {fname}'
        assert 'https://' not in txt and 'http://' not in txt, f'External URL found in {fname}'
