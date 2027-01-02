"""Единый справочник русских названий и описаний с dnd.su / next.dnd.su.

Загружает локальный снимок solo/data/dnd_su_ru.json (собранный с next.dnd.su / dnd.su)
и предоставляет быстрый доступ к официальным названиям (RU + EN) и описаниям для
заклинаний, классов, подклассов, видов, предысторий, черт, предметов и бестиария.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_DATA_PATH = Path(__file__).resolve().parent / "data" / "dnd_su_ru.json"


@lru_cache(maxsize=1)
def load_dnd_su() -> dict[str, Any]:
    if not _DATA_PATH.exists():
        return {}
    try:
        return json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def get_entry(category: str, slug: str) -> dict[str, Any] | None:
    if not slug:
        return None
    bucket = load_dnd_su().get(category)
    if not isinstance(bucket, dict):
        return None
    row = bucket.get(slug) or bucket.get(str(slug).lower())
    return row if isinstance(row, dict) else None


def name_ru(category: str, slug: str, fallback: str | None = None) -> str:
    row = get_entry(category, slug)
    if row and row.get("name_ru"):
        return str(row["name_ru"])
    return str(fallback if fallback is not None else slug)


def name_en(category: str, slug: str, fallback: str | None = None) -> str:
    row = get_entry(category, slug)
    if row and row.get("name_en"):
        return str(row["name_en"])
    return str(fallback if fallback is not None else "")


def description_ru(category: str, slug: str, fallback: str = "") -> str:
    row = get_entry(category, slug)
    if row and row.get("description"):
        return str(row["description"])
    return str(fallback or "")


def spell_detail_line(slug: str, level: int | None = None) -> str:
    row = get_entry("spells", slug) or {}
    lv = row.get("level") if row.get("level") is not None else level
    parts: list[str] = []
    if lv is not None:
        parts.append("Заговор" if int(lv) == 0 else f"{int(lv)} ур.")
    if row.get("school"):
        parts.append(str(row["school"]))
    if row.get("cast_time"):
        parts.append(str(row["cast_time"]))
    if row.get("range"):
        parts.append(str(row["range"]))
    if row.get("concentration"):
        parts.append("Конц.")
    if row.get("ritual"):
        parts.append("Ритуал")
    return " · ".join(parts)


def spell_meta(slug: str, level: int | None = None) -> dict[str, Any]:
    row = get_entry("spells", slug) or {}
    lv = row.get("level") if row.get("level") is not None else level
    return {
        "level": lv,
        "school": str(row.get("school") or ""),
        "cast_time": str(row.get("cast_time") or ""),
        "range": str(row.get("range") or ""),
        "components": str(row.get("components") or ""),
        "duration": str(row.get("duration") or ""),
        "concentration": bool(row.get("concentration")),
        "ritual": bool(row.get("ritual")),
        "summary": spell_detail_line(slug, lv),
    }


def all_spells_catalog() -> dict[str, dict[str, Any]]:
    spells = load_dnd_su().get("spells")
    return spells if isinstance(spells, dict) else {}
