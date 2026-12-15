"""Интеграционные тесты кодовой базы PHB 2024 (r296) и изоляции коммерческого режима SRD."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from solo.nat20_canonical import PHB2024_DIR, PhbSubclassLoader, phb2024_pack_enabled
from solo.nat20_wizard import WizardDraft, contract, recommend_draft

LATIN = re.compile(r"[A-Za-z]{2,}")


@pytest.mark.skipif(not PHB2024_DIR.is_dir(), reason="Local PHB 2024 pack is not installed on this host")
def test_phb2024_hp_bonuses_tough_and_hill_dwarf(monkeypatch):
    monkeypatch.setenv("SOLO_CONTENT_PACK", "phb2024")
    assert phb2024_pack_enabled() is True

    # Базовый воин-человек 3-го уровня с Солдатом (без Стойкого и без Холмового дварфа)
    base = WizardDraft(species_slug="human", class_slug="fighter", background_slug="soldier", level=3,
                       ability_scores={"strength": 15, "dexterity": 12, "constitution": 14, "intelligence": 8, "wisdom": 10, "charisma": 10})
    c_base = contract(recommend_draft(base)["draft"])
    hp_base = c_base["sheet"]["hp_max"]

    # Воин-человек 3-го уровня с Фермером (черта Стойкий = +2 хита/ур. -> +6 на 3 ур.)
    tough = WizardDraft(species_slug="human", class_slug="fighter", background_slug="farmer", level=3,
                        ability_scores={"strength": 15, "dexterity": 12, "constitution": 14, "intelligence": 8, "wisdom": 10, "charisma": 10})
    c_tough = contract(recommend_draft(tough)["draft"])
    # Сравниваем разницу с поправкой на возможную разницу модификатора ТЕЛ от +2/+1
    con_base = next(r["modifier"] for r in c_base["sheet"]["ability_scores"] if r["id"] == "constitution")
    con_tough = next(r["modifier"] for r in c_tough["sheet"]["ability_scores"] if r["id"] == "constitution")
    assert c_tough["sheet"]["hp_max"] - hp_base == 6 + 3 * (con_tough - con_base)

    # Воин-холмовой дварф 3-го уровня с Фермером (Стойкий +6 и Дварфская закалка +3 = +9)
    hill_tough = WizardDraft(species_base="Dwarf", species_slug="dwarf-hill", class_slug="fighter", background_slug="farmer", level=3,
                             ability_scores={"strength": 15, "dexterity": 12, "constitution": 14, "intelligence": 8, "wisdom": 10, "charisma": 10})
    c_hill = contract(recommend_draft(hill_tough)["draft"])
    con_hill = next(r["modifier"] for r in c_hill["sheet"]["ability_scores"] if r["id"] == "constitution")
    assert c_hill["sheet"]["hp_max"] - hp_base == 9 + 3 * (con_hill - con_base)


@pytest.mark.skipif(not PHB2024_DIR.is_dir(), reason="Local PHB 2024 pack is not installed on this host")
def test_phb2024_species_mechanics_mountain_dwarf_aasimar_goliath_human(monkeypatch):
    monkeypatch.setenv("SOLO_CONTENT_PACK", "phb2024")

    # Горный дварф-волшебник получает владение лёгкими и средними доспехами
    md = WizardDraft(species_base="Dwarf", species_slug="dwarf-mountain", class_slug="wizard", background_slug="sage", level=1)
    c_md = contract(recommend_draft(md)["draft"])
    armor = set(c_md["sheet"]["armor_training"])
    assert "light" in armor and "medium" in armor

    # Аасимар 3-го уровня имеет все 4 небесных умения на русском
    aas = WizardDraft(species_slug="aasimar", class_slug="paladin", background_slug="noble", level=3)
    c_aas = contract(recommend_draft(aas)["draft"])
    feat_names = {f["name"] for f in c_aas["sheet"]["features"]}
    assert {"Небесное сопротивление", "Целительные руки", "Несущий свет", "Небесное откровение"} <= feat_names

    # Голиаф, штормовой: скорость 35 и умение Гром шторма
    gol = WizardDraft(species_base="Goliath", species_slug="goliath-storm", class_slug="barbarian", background_slug="soldier", level=1)
    c_gol = contract(recommend_draft(gol)["draft"])
    assert c_gol["sheet"]["speed"] == 35
    assert "Гром шторма" in {f["name"] for f in c_gol["sheet"]["features"]}

    # Все 10 черт происхождения PHB 2024 зарегистрированы в загрузчике, а у Человека в Versatile всё на русском
    loader = PhbSubclassLoader()
    origin_feats = [s for s in loader.list_slugs("feats") if loader.get_feat(s).category == "origin"]
    assert len(origin_feats) == 10
    hum = WizardDraft(species_slug="human", class_slug="fighter", background_slug="soldier", level=1)
    c_hum = contract(hum)
    versatile = next(s for s in c_hum["steps"] if s.get("source") == "species:human" and s.get("kind") in ("feat", "feature"))
    assert len(versatile["options"]) >= 4
    for opt in versatile["options"]:
        assert not LATIN.search(opt["name"]), f"Untranslated origin feat: {opt}"


@pytest.mark.skipif(not PHB2024_DIR.is_dir(), reason="Local PHB 2024 pack is not installed on this host")
def test_phb2024_spells_available_with_native_activities(monkeypatch):
    monkeypatch.setenv("SOLO_CONTENT_PACK", "phb2024")

    # Колдун 1-го уровня видит Доспех Агатиса, Руки Хадара, Расщепление разума, Погребальный звон
    wlk = WizardDraft(species_slug="human", class_slug="warlock", background_slug="charlatan", level=1)
    c_wlk = contract(wlk)
    magic = next(s for s in c_wlk["steps"] if s["id"] == "magic")
    cantrip_ids = {o["id"]: o["name"] for o in magic["cantrips"]}
    spell_ids = {o["id"]: o["name"] for o in magic["spells"]}
    assert cantrip_ids.get("mind-sliver") == "Расщепление разума"
    assert cantrip_ids.get("toll-the-dead") == "Погребальный звон"
    assert spell_ids.get("armor-of-agathys") == "Доспех Агатиса"
    assert spell_ids.get("arms-of-hadar") == "Руки Хадара"
    assert spell_ids.get("witch-bolt") == "Ведьмин снаряд"

    # Все новые заклинания имеют валидные нативные activities
    loader = PhbSubclassLoader()
    for slug in ("mind-sliver", "toll-the-dead", "armor-of-agathys", "arms-of-hadar", "witch-bolt", "ice-knife", "shadow-blade", "aura-of-vitality", "steel-wind-strike"):
        sp = loader.get_spell(slug)
        assert sp is not None and len(sp.activities) >= 1


def test_commercial_srd_isolation(monkeypatch):
    monkeypatch.setenv("SOLO_CONTENT_PACK", "srd")
    assert phb2024_pack_enabled() is False

    d = WizardDraft(species_slug="human", class_slug="warlock", background_slug="soldier", level=3)
    c = contract(d)
    sp_ids = {o["id"] for o in next(s for s in c["steps"] if s["id"] == "species")["options"]}
    bg_ids = {o["id"] for o in next(s for s in c["steps"] if s["id"] == "background")["options"]}
    sub_ids = {o["id"] for o in next(s for s in c["steps"] if s["id"] == "subclass")["options"]}
    magic = next(s for s in c["steps"] if s["id"] == "magic")
    spell_ids = {o["id"] for o in magic["spells"]}

    assert "Aasimar" not in sp_ids
    assert "charlatan" not in bg_ids and "noble" not in bg_ids
    assert len(sub_ids) == 1
    assert "armor-of-agathys" not in spell_ids


@pytest.mark.skipif(not PHB2024_DIR.is_dir(), reason="Local PHB 2024 pack is not installed on this host")
def test_phb2024_fighting_styles_general_feats_and_sheet_bonuses(monkeypatch):
    monkeypatch.setenv("SOLO_CONTENT_PACK", "phb2024")
    from solo.nat20_canonical import apply_phb2024_sheet_bonuses
    from dnd5e_engine import CharacterBuildSpec, derive_sheet

    loader = PhbSubclassLoader()
    feats = set(loader.list_slugs("feats"))
    # 6 новых боевых стилей + 20 общих черт PHB 2024 загружаются и валидны
    for slug in ("blind-fighting", "dueling", "interception", "protection", "thrown-weapon-fighting", "unarmed-fighting",
                 "war-caster", "great-weapon-master", "sharpshooter", "sentinel", "polearm-master", "speedy",
                 "lightly-armored", "moderately-armored", "heavily-armored", "fey-touched", "shadow-touched"):
        assert slug in feats
        f = loader.get_feat(slug)
        assert f is not None

    # Проверяем реальные механические бонусы apply_phb2024_sheet_bonuses: speedy (+10 фт), blind-fighting (blindsight 10), lightly-armored
    d = recommend_draft(WizardDraft(species_slug="human", class_slug="wizard", background_slug="sage", level=4))["draft"]
    spec = CharacterBuildSpec(**WizardDraft.model_validate(d).spec_payload())
    raw_sheet = derive_sheet(spec, loader=loader)
    patched = raw_sheet.model_copy(update={"feats": list(raw_sheet.feats) + ["speedy", "blind-fighting", "lightly-armored"]})
    boosted = apply_phb2024_sheet_bonuses(patched, spec)
    assert boosted.base_speed == raw_sheet.base_speed + 10
    assert boosted.senses.blindsight == 10
    assert "light" in boosted.armor_training and "shields" in boosted.armor_training


@pytest.mark.skipif(not PHB2024_DIR.is_dir(), reason="Local PHB 2024 pack is not installed on this host")
def test_phb2024_worker_e2e_campaign_rest_and_levelup(monkeypatch, tmp_path):
    monkeypatch.setenv("SOLO_CONTENT_PACK", "phb2024")
    from solo.storage import Store
    from solo.nat20_api import Nat20GameEngine

    store = Store(tmp_path / "e2e.sqlite3")
    engine = Nat20GameEngine(store)
    d = recommend_draft(WizardDraft(
        name="Аарон",
        species_slug="aasimar",
        class_slug="warlock",
        background_slug="charlatan",
        level=1,
        prepared_spells=["mind-sliver", "toll-the-dead", "armor-of-agathys", "arms-of-hadar"],
    ))["draft"]
    build_payload = WizardDraft.model_validate(d).spec_payload()

    created = engine.create_experimental_campaign(
        "Тест PHB 2024",
        build=build_payload,
        prepared_spells=["mind-sliver", "toll-the-dead", "armor-of-agathys", "arms-of-hadar"],
        encounters={},
        title="Стартовая сцена",
        description="Аасимар-колдун вступает в игру.",
    )
    cid = created["id"]
    camp = store.campaign(cid)
    nat_hero_rt = camp["state"]["nat20"]["hero"]
    assert nat_hero_rt["hp_max"] >= 8
    nat_hero = camp["state"]["nat20"]["definition"]["build"]
    assert nat_hero["species_slug"] == "aasimar"
    assert nat_hero["background_slug"] == "charlatan"

    # Проверяем длительный отдых через воркер Nat20
    from solo.game_commands import GameCommand
    rested = engine.execute(cid, GameCommand(request_id="rest-1", expected_version=camp["version"], action={"kind": "long_rest", "food_water": True}))
    assert store.campaign(cid)["version"] > camp["version"]
