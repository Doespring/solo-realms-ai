"""Tests for OOC 'Мастер, ...' trigger and spoiler-free context builder."""
from solo.ooc_master import match_ooc_master, build_safe_ooc_context
from solo.master_behavior import build_master_directive


def test_ooc_trigger_precision():
    # Direct addressing to GM -> matched!
    assert match_ooc_master('Мастер, сколько у меня еды?') == 'сколько у меня еды?'
    assert match_ooc_master('Мастер: какой у меня КД?') == 'какой у меня КД?'
    assert match_ooc_master('Мастер подскажи правила на короткий отдых') is not None
    assert match_ooc_master('Эй, мастер, кто такой барон?') == 'кто такой барон?'
    assert match_ooc_master('OOC: сколько стрел осталось?') == 'сколько стрел осталось?'

    # In-character phrases -> MUST NOT trigger OOC!
    assert match_ooc_master('Мастер кузницы, выкуй мне меч!') is None
    assert match_ooc_master('Ищу мастера гильдии воров') is None
    assert match_ooc_master('Атакую культиста!') is None
    assert match_ooc_master('Сколько стоит кружка эля?') is None
    assert match_ooc_master('Осматриваюсь в зале') is None


def test_safe_ooc_context_hides_private_spoilers():
    fake_camp = {
        'state': {
            'location': 'Таверна',
            'hero': {'name': 'Роланд', 'hp': 10, 'max_hp': 12, 'ac': 16, 'gold_gp': 15},
            'inventory': {'items': [{'name': 'Рационы (1 день)', 'qty': 4}]},
            'locations': [{
                'name': 'Таверна',
                'public_scene': 'Шумный зал. За стойкой стоит трактирщик Марко.',
                'facts': ['За стойкой трактирщик.'],
                'private_facts': ['СЕКРЕТ: трактирщик — оборотень!'],
                'source_text': 'СПОЙЛЕР ГЛАВЫ 3',
                'npc': [{'name': 'Марко', 'present': True}, {'name': 'Леосин Эрлантар', 'present': True}],
            }],
        },
        'master': {'tone': 'classic'},
    }
    ctx = build_safe_ooc_context(fake_camp)
    blob = str(ctx)
    assert 'Рационы (1 день)' in blob
    assert 'Марко' in blob
    assert 'Леосин' not in blob
    assert 'оборотень' not in blob
    assert 'СПОЙЛЕР' not in blob


def test_strict_ic_rule_present_in_directive():
    d = build_master_directive({'tone': 'classic'})
    assert 'СТРОГОЕ ПОГРУЖЕНИЕ' in d
