"""r266: 4 дополнительные предыстории D&D 2024 (Ремесленник, Артист, Стражник, Проводник).

Проверяет:
1. Сырой BundledAssetLoader SRD 5.2 не тронут (ровно 4 SRD-предыстории).
2. PhbSubclassLoader отдаёт все 8 предысторий с честным provenance (mechanics-only).
3. Каждая из 4 новых предысторий проходит полный путь мастера создания героя
   (suggested_draft -> derive_sheet) и имеет валидные стартовые наборы A/B.
"""
from __future__ import annotations

import pytest

from dnd5e_srd_data.loader import BundledAssetLoader

from solo.character_catalog import BACKGROUND_NAMES
from solo.nat20_canonical import PhbSubclassLoader
from solo.nat20_kit import kits
from solo.nat20_wizard import suggested_draft

NEW_BACKGROUNDS = ("artisan", "entertainer", "guard", "guide")


def test_raw_srd_loader_stays_four_backgrounds():
    raw = BundledAssetLoader()
    assert sorted(raw.list_slugs("backgrounds")) == ["acolyte", "criminal", "sage", "soldier"]


def test_extended_loader_exposes_all_eight_backgrounds():
    loader = PhbSubclassLoader()
    slugs = set(loader.list_slugs("backgrounds"))
    assert {"acolyte", "criminal", "sage", "soldier", *NEW_BACKGROUNDS}.issubset(slugs)
    for slug in NEW_BACKGROUNDS:
        bg = loader.get_background(slug)
        assert bg is not None
        assert bg.provenance.kind == "extended"
        assert bg.provenance.license_tag == "mechanics-only"
        assert slug in BACKGROUND_NAMES


@pytest.mark.parametrize("bg_slug", NEW_BACKGROUNDS)
def test_new_background_works_in_wizard_and_kits(bg_slug):
    loader = PhbSubclassLoader()
    bg = loader.get_background(bg_slug)
    assert bg is not None
    draft, final = suggested_draft(
        class_slug="fighter",
        species_slug="human",
        background_slug=bg_slug,
        level=1,
    )
    assert final["ready"] is True, final
    assert final["build"]["background_slug"] == bg_slug
    kit_rows = kits("background", bg_slug)
    assert [row["key"] for row in kit_rows] == ["A", "B"]
    assert kit_rows[1]["gold_gp"] == 50
