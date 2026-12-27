"""End-to-end verification of r328: skill checks (1d20 & 2d20), rest-by-text, combat potions (2d4+2), and victory rewards."""
from solo.skill_checks import match_rest_intent, match_skill_check_intent, roll_skill_check
from solo.combat_narrative import (
    count_healing_potions,
    consume_combat_healing_potion,
    apply_victory_rewards,
    resolve_in_combat_text,
)
from solo.storage import Store
from solo.nat20_api import Nat20GameEngine
from solo.nat20_wizard import WizardDraft, contract, recommend_draft


def test_skill_check_matching_and_advantage():
    c = {
        'state': {
            'hero': {
                'level': 1,
                'abilities': {'strength': 16, 'dexterity': 14, 'wisdom': 12, 'charisma': 10, 'intelligence': 10, 'constitution': 14},
                'skills': ['stealth', 'perception'],
            }
        }
    }
    sp = match_skill_check_intent('Крадусь мимо стражи в тени')
    assert sp and sp['skill'] == 'stealth' and sp['roll_mode'] == 'normal'
    r = roll_skill_check(c, sp)
    assert r['modifier'] == 4  # +2 dex +2 prof
    assert len(r['dice_list']) == 1 and r['dice_list'][0]['sides'] == 20

    sp_adv = match_skill_check_intent('Пытаюсь взломать замок с преимуществом')
    assert sp_adv and sp_adv['skill'] == 'sleight-of-hand' and sp_adv['roll_mode'] == 'advantage'
    r2 = roll_skill_check(c, sp_adv)
    assert len(r2['dice_list']) == 2
    assert sum(1 for d in r2['dice_list'] if d.get('dropped')) == 1

    # Ordinary exploration/questions should NOT be hijacked
    assert match_skill_check_intent('Осматриваюсь вокруг') is None
    assert match_skill_check_intent('Кто стоит у стойки?') is None


def test_rest_by_text_matching():
    assert match_rest_intent('Устраиваем короткий отдых на час') == 'short_rest'
    assert match_rest_intent('Разбиваем лагерь на ночлег') == 'long_rest'
    assert match_rest_intent('Можем ли мы устроить привал?') is None


def test_combat_potion_2d4_and_victory_rewards(tmp_path):
    store = Store(str(tmp_path / 'r328.sqlite3'))
    engine = Nat20GameEngine(store)
    draft = WizardDraft(
        species_slug='human', class_slug='fighter', background_slug='soldier', level=1,
        ability_scores={'strength': 15, 'dexterity': 12, 'constitution': 14, 'intelligence': 8, 'wisdom': 10, 'charisma': 10},
    )
    wc = contract(recommend_draft(draft)['draft'])
    camp = engine.create_experimental_campaign('Тест r328', build=wc['build'], encounters={}, title='Арена', description='Тест')
    cid = camp['id']

    # Inject low HP + 2 healing potions + a finished combat view
    from solo.storage import dump
    with store.connection(True) as db:
        cur = store.campaign(cid, db)
        st = cur['state']
        st['hero']['max_hp'] = 12
        st['hero']['hp'] = 4
        st['inventory'] = {'items': [{'id': 'pot-1', 'slug': 'potion-of-healing', 'name': 'Зелье лечения', 'qty': 2}]}
        st['nat20']['combat'] = {
            'view': {
                'ended': False,
                'current_turn_index': 0,
                'initiative': [
                    {'entity_id': 'hero', 'name': 'Герой', 'hp_current': 4},
                    {'entity_id': 'goblin-1', 'name': 'Goblin', 'hp_current': 0},
                ],
                'encounter_ids': ['goblin-1'],
                'dead_ids': ['goblin-1'],
                'tracked_hp': {'hero': 4, 'goblin-1': 0},
                'actor_zone': {'hero': '5,6', 'goblin-1': '6,6'},
            }
        }
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), cid))

    assert count_healing_potions(store.campaign(cid)['state']) == 2
    plan = resolve_in_combat_text(store.campaign(cid), 'Пью зелье лечения')
    assert plan and plan.get('special') == 'potion'

    pres = consume_combat_healing_potion(store, cid)
    assert pres['roll']['sides'] == 4 and len(pres['roll']['dice_list']) == 2
    assert 4 <= pres['raw_heal'] <= 10
    assert pres['after'] > 4 and pres['remaining_potions'] == 1

    vic = apply_victory_rewards(store, cid)
    assert vic and vic['defeated'] == 1 and vic['gold_gp'] >= 2
    # Idempotent: calling twice does not double-grant
    assert apply_victory_rewards(store, cid) is None
