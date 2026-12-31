"""Tests for r366: multi-level wizard ASI dict, +1/+1/+1 background, expertise (+1/+3/+5), layer downgrade/upgrade & CSP."""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault('SOLO_TEST', '1')

from solo.nat20_wizard import WizardDraft, contract, fit_level_picks, recommend_draft, resolve_answers


def test_background_plus1_plus1_plus1_and_level4_asi_dict_accepted_by_nat20():
    # Wizard lv 4 with +1/+1/+1 from Criminal (con/dex/int) and ASI +1 int / +1 dex on level 4
    draft = WizardDraft(
        species_slug='human',
        class_slug='wizard',
        background_slug='criminal',
        level=4,
        ability_score_method='standard_array',
        ability_scores={'strength': 8, 'dexterity': 14, 'constitution': 13, 'intelligence': 15, 'wisdom': 12, 'charisma': 10},
    )
    rec = recommend_draft(draft)
    rec_draft = WizardDraft.model_validate(rec['draft'])
    answers = dict(rec_draft.choices)
    answers['background:criminal:increase:0:Criminal'] = {'constitution': 1, 'dexterity': 1, 'intelligence': 1}
    answers['class:wizard:asi:4:Ability Score Improvement'] = {'intelligence': 1, 'dexterity': 1}

    resolved, problems = resolve_answers(rec_draft, answers)
    assert not problems, f'Unexpected problems: {problems}'
    res = contract(resolved)
    assert res['ready'], f"Not ready: {res['issues']}"
    sh = res['sheet']
    ab = {row['id']: row['score'] for row in sh['ability_scores']}
    assert ab['intelligence'] == 17  # 15 + 1 (bg) + 1 (asi)
    assert ab['dexterity'] == 16     # 14 + 1 (bg) + 1 (asi)
    assert ab['constitution'] == 14  # 13 + 1 (bg)
    assert sh['proficiency_bonus'] == 2
    assert len(sh['skill_expertise']) >= 1  # lv2 Scholar expertise


def test_rogue_level_1_and_5_expertise_and_pb_scaling():
    d1 = WizardDraft(
        species_slug='human', class_slug='rogue', background_slug='criminal', level=1,
        ability_score_method='standard_array',
        ability_scores={'strength': 8, 'dexterity': 15, 'constitution': 14, 'intelligence': 12, 'wisdom': 13, 'charisma': 10},
    )
    r1 = contract(recommend_draft(d1)['draft'])
    assert r1['ready']
    assert r1['sheet']['proficiency_bonus'] == 2
    assert len(r1['sheet']['skill_expertise']) == 2

    d5 = d1.model_copy(update={'level': 5})
    r5 = contract(recommend_draft(d5)['draft'])
    assert r5['ready']
    assert r5['sheet']['proficiency_bonus'] == 3


def test_bg3_layer_downgrade_with_fit_level_picks_is_clean():
    # Going from level 3 back to level 2 or 1 with fit_level_picks drops only higher-level picks without errors
    d3 = WizardDraft(
        species_slug='human', class_slug='wizard', background_slug='criminal', level=3,
        ability_score_method='standard_array',
        ability_scores={'strength': 8, 'dexterity': 14, 'constitution': 13, 'intelligence': 15, 'wisdom': 12, 'charisma': 10},
    )
    rec3 = WizardDraft.model_validate(recommend_draft(d3)['draft'])
    assert rec3.subclass_slug

    lowered = rec3.model_copy(update={'level': 2})
    fitted, _ans, dropped, problems = fit_level_picks(lowered, dict(rec3.choices))
    assert not problems
    assert fitted.subclass_slug is None
    assert dropped
    c2 = contract(fitted)
    assert not c2['issues']
    assert c2['sheet']['spell_slots'].get('2', 0) == 0
    assert c2['sheet']['spell_slots'].get('1', 0) == 3


def test_wizard_levels_assets_csp_clean():
    root = Path(__file__).resolve().parent.parent / 'web/v2'
    js = (root / 'wizard-levels.js').read_text(encoding='utf-8')
    css = (root / 'wizard-levels.css').read_text(encoding='utf-8')
    assert 'renderAsiBlock' in js and 'renderLevelUpLayer' in js and 'renderSheetSkills' in js
    assert 'style="' not in js and 'style="' not in css
    assert 'https://' not in js and 'https://' not in css
