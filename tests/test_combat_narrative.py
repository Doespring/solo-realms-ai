"""End-to-end verification of narrative combat trigger, tactical grid projection, and Nat20 combat cycle."""
from solo.combat_narrative import match_combat_intent, pick_encounter_monsters, register_narrative_encounter
from solo.storage import Store
from solo.nat20_api import Nat20GameEngine
from solo.nat20_screen import Nat20Screen
from solo.nat20_wizard import WizardDraft, contract, recommend_draft
from solo.game_commands import GameCommand


def test_match_combat_intent():
    assert match_combat_intent("Атакую кобольда мечом")
    assert match_combat_intent("Нападаю на двух культистов!")
    assert match_combat_intent("Вступаю в бой с волком")
    assert not match_combat_intent("Осматриваю таверну и говорю с трактирщиком")
    assert not match_combat_intent("Могу ли я пройти мимо стражи?")


def test_pick_encounter_monsters():
    one = pick_encounter_monsters("атакую кобольда", "", hero_level=1)
    assert len(one) == 1 and one[0]["monster"] == "kobold-warrior"
    two = pick_encounter_monsters("нападаю на двух культистов", "", hero_level=1)
    assert len(two) == 2 and all(a["monster"] == "cultist" for a in two)


def test_narrative_combat_start_and_grid_projection(tmp_path):
    store = Store(str(tmp_path / "combat.sqlite3"))
    engine = Nat20GameEngine(store)
    draft = WizardDraft(
        species_slug="human", class_slug="fighter", background_slug="soldier", level=1,
        ability_scores={"strength": 15, "dexterity": 12, "constitution": 14, "intelligence": 8, "wisdom": 10, "charisma": 10},
    )
    wc = contract(recommend_draft(draft)["draft"])
    camp = engine.create_experimental_campaign("Боевой тест", build=wc["build"], encounters={}, title="Тестовая арена", description="Впереди кобольд.")
    cid = camp["id"]

    enc = register_narrative_encounter(store, cid, "Атакую кобольда!")
    assert enc["encounter_id"].startswith("narrative-")
    assert enc["actors"][0]["monster"] == "kobold-warrior"

    current = store.campaign(cid)
    cmd = GameCommand(request_id="start-1", expected_version=current["version"], action={"kind": "start_combat", "encounter_id": enc["encounter_id"]})
    res = engine.execute(cid, cmd, original="Атакую кобольда!")
    assert res["snapshot"].combat.active is True
    if res["snapshot"].combat.turn not in (None, "hero"):
        cur2 = store.campaign(cid)
        engine.execute(cid, GameCommand(request_id="start-1-init", expected_version=cur2["version"], action={"kind": "end_turn"}), original="Ход противника")

    scr = Nat20Screen().project(store.campaign(cid))
    battle = scr.get("combat") or (scr.get("snapshot") or {}).get("combat")
    assert battle["active"] is True
    assert battle["grid"]["width"] == 16 and battle["grid"]["height"] == 12
    assert len(battle["actors"]) >= 2
    for a in battle["actors"]:
        assert isinstance(a["position"], list) and len(a["position"]) == 3
    kinds = {c["parameters"]["kind"] for c in (scr.get("available") or scr.get("commands") or []) if c.get("kind") == "engine"}
    assert {"attack", "move", "dash"}.issubset(kinds)


def _fake_combat_campaign(attack_weapon='longsword', equipment=None):
    return {
        'state': {
            'nat20': {
                'definition': {
                    'attack_weapon': attack_weapon,
                    'build': {'equipment': equipment or [attack_weapon, 'shortbow']},
                },
                'combat': {
                    'initial': {
                        'grid': {
                            'width': 16, 'height': 12,
                            'blocked_cells': ['4,3'],
                            'difficult_terrain_cells': [],
                            'cover_cells': {},
                        }
                    },
                    'view': {
                        'ended': False,
                        'current_turn_index': 0,
                        'initiative': [
                            {'entity_id': 'hero', 'name': 'Роланд', 'hp_current': 12},
                            {'entity_id': 'goblin-warrior-1', 'name': 'Goblin Warrior', 'hp_current': 7},
                            {'entity_id': 'cultist-2', 'name': 'Cultist', 'hp_current': 9},
                        ],
                        'encounter_ids': ['goblin-warrior-1', 'cultist-2'],
                        'dead_ids': [],
                        'tracked_hp': {'hero': 12, 'goblin-warrior-1': 7, 'cultist-2': 9},
                        'actor_zone': {'hero': '5,6', 'goblin-warrior-1': '9,6', 'cultist-2': '8,8'},
                    },
                },
            }
        }
    }


def test_resolve_in_combat_text_unified_actions():
    from solo.combat_narrative import resolve_in_combat_text

    # 1. Ranged attack with secondary bow in equipment
    camp_melee = _fake_combat_campaign(attack_weapon='longsword', equipment=['longsword', 'shortbow'])
    plan = resolve_in_combat_text(camp_melee, 'Стреляю в гоблина')
    assert plan and len(plan['actions']) == 1
    assert plan['actions'][0] == {
        'kind': 'native_action', 'operation': 'attack',
        'target_id': 'goblin-warrior-1', 'weapon_id': 'shortbow',
    }

    # 2. Ranged attack with primary shortbow
    camp_bow = _fake_combat_campaign(attack_weapon='shortbow', equipment=['shortbow'])
    plan2 = resolve_in_combat_text(camp_bow, 'Стреляю в гоблина')
    assert plan2 and plan2['actions'] == [{'kind': 'attack', 'target': 'goblin-warrior-1'}]

    # 3. Melee attack from 20 ft away -> auto-move adjacent + attack!
    plan3 = resolve_in_combat_text(camp_melee, 'Бью культиста')
    assert plan3 and len(plan3['actions']) == 2
    assert plan3['actions'][0]['kind'] == 'move'
    assert plan3['actions'][1] == {'kind': 'attack', 'target': 'cultist-2'}

    # 4. Respects selected_target from the tactical map when player says "Атакую!"
    plan4 = resolve_in_combat_text(camp_bow, 'Атакую!', selected_target='cultist-2')
    assert plan4 and plan4['actions'] == [{'kind': 'attack', 'target': 'cultist-2'}]

    # 5. Retreat & End turn & Roleplay passthrough
    plan5 = resolve_in_combat_text(camp_melee, 'Отступаю назад')
    assert plan5 and plan5['actions'][0]['kind'] == 'move'
    assert plan5['actions'][0]['position']['x'] < 5

    plan6 = resolve_in_combat_text(camp_melee, 'Заканчиваю ход')
    assert plan6 and plan6['actions'] == [{'kind': 'end_turn'}]

    assert resolve_in_combat_text(camp_melee, 'Кричу врагам бросить оружие!') is None
    assert resolve_in_combat_text(camp_melee, 'Сколько у гоблина здоровья?') is None
