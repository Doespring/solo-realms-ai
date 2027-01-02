"""Tests for r368:
1. social.present & social.select find live Director NPCs and match RU<->LAT transliterations ('madame-vesper' -> 'Мадам Веспер').
2. skill_checks matches seduction/flirt/charm as persuasion and includes skill_expertise bonus.
3. ooc_master includes hero skill_bonuses & NPC relation in spoiler-free context.
"""
from __future__ import annotations

import os

os.environ.setdefault('SOLO_TEST', '1')

from solo import social
from solo.ooc_master import build_safe_ooc_context
from solo.skill_checks import hero_skill_modifier, match_skill_check_intent


def test_social_select_finds_director_npc_by_latin_translit_and_syncs_relation():
    state = {
        'location': 'Шёлковая вуаль',
        'locations': [{'name': 'Начало пути', 'npc': []}],
        'director': {
            'scene': {'location': 'Шёлковая вуаль', 'mood': 'tavern'},
            'npcs': {
                'мадам-веспер': {
                    'id': 'мадам-веспер',
                    'name': 'Мадам Веспер',
                    'role': 'Хозяйка салона',
                    'location': 'Шёлковая вуаль',
                    'status': 'жив',
                    'relation': 5,
                }
            },
        },
    }
    actors = social.present(state)
    assert len(actors) == 1
    assert actors[0]['name'] == 'Мадам Веспер'

    # Previously crashed with: ValueError("В сцене нет НИПа «madame-vesper».")
    npc = social.select(state, 'madame-vesper')
    assert npc['name'] == 'Мадам Веспер'
    assert social.select(state, 'vesper')['name'] == 'Мадам Веспер'
    assert social.select(state, None)['name'] == 'Мадам Веспер'

    ch = social.attitude_change(npc, True)
    assert ch['after'] == 'friendly'
    assert npc['relation'] == 17


def test_skill_checks_seduction_flirt_and_skill_expertise_bonus():
    intent = match_skill_check_intent('Хочу соблазнить её, заглядываю в глаза, говорю нежные слова')
    assert intent is not None
    assert intent['skill'] == 'persuasion'
    assert intent['ability'] == 'charisma'

    current = {
        'state': {
            'hero': {
                'level': 3,
                'abilities': {'charisma': 12},  # +1
                'skill_proficiencies': ['persuasion'],
                'skill_expertise': ['persuasion'],
            }
        }
    }
    # +1 (CHA) + 2*2 (PB*2 expertise) = +5
    assert hero_skill_modifier(current, 'persuasion', 'charisma') == 5


def test_ooc_context_exposes_skill_bonuses_and_npc_relation():
    current = {
        'id': 'c1',
        'state': {
            'hero': {
                'name': 'Тэлион',
                'level': 3,
                'abilities': {'charisma': 14, 'wisdom': 14, 'dexterity': 16},
                'skill_proficiencies': ['persuasion', 'stealth'],
                'skill_expertise': ['stealth'],
            },
            'location': 'Шёлковая вуаль',
            'locations': [],
            'director': {
                'npcs': {
                    'мадам-веспер': {
                        'name': 'Мадам Веспер',
                        'role': 'Хозяйка салона',
                        'location': 'Шёлковая вуаль',
                        'relation': 5,
                        'status': 'жив',
                    }
                }
            },
        },
    }
    ctx = build_safe_ooc_context(current)
    assert ctx['hero']['skill_bonuses']['Убеждение'] == '+4'
    assert ctx['hero']['skill_bonuses']['Скрытность'] == '+7'
    assert ctx['known_npcs'][0]['relation'] == 5
