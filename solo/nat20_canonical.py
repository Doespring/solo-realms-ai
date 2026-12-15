"""r147: подклассы, которых нет в SRD-наборе (PHB 2024), без правки пина.

SRD 5.2 несёт ровно один подкласс на класс (`canonical/subclasses/` — 12
файлов), поэтому «Коллегия доблести», «очарования» и «танца» движку неизвестны
и `derive_sheet` честно отвечает `unknown subclass`. Здесь эти записи живут
рядом с релизом, а не в пине:

* данные — `integration/nat20/phb-2024/subclasses/<slug>.json`, в git НЕ идут
  (текст купленной книги), собираются `scripts/build_phb_subclasses.py`;
* маркер источника — `provenance.source='phb-2024-ru'`,
  `license_tag='user_private'` + напечатанные страницы. SRD-записи пакета
  остаются `source='foundry'`, `license_tag='CC-BY-4.0'`; разделить два набора
  можно одной выборкой по `provenance.source`;
* модель `Provenance` пакета — `Literal['foundry']` / `Literal['CC-BY-4.0']`,
  поэтому врать в неё нельзя: `PhbSubclass` наследует `Subclass`, но объявляет
  собственный `PhbProvenance`. Правка пакета/вендора не нужна.

Шов — загрузчик: `PhbSubclassLoader` сначала отдаёт запись пакета, и только если
её нет — нашу. Пакет остаётся авторитетом для SRD-слагов (`lore` и остальные
11), поэтому подмена одного набора другим невозможна.
"""
from __future__ import annotations

import os

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from dnd5e_srd_data.loader import BundledAssetLoader, Category
from dnd5e_srd_data.schema.class_ import Subclass
from dnd5e_srd_data.schema.common import ReviewState
from dnd5e_srd_data.schema.background import Background, BackgroundAbilityChoice
from dnd5e_srd_data.schema.feat import Feat
from dnd5e_srd_data.schema.species import Species
from dnd5e_srd_data.schema.spell import Spell
from dnd5e_srd_data.schema.feature import Feature

ROOT = Path(__file__).resolve().parents[1]
PHB_ROOT = ROOT / "integration/nat20/phb-2024/subclasses"
MARKER = "phb-2024-ru"
LICENSE = "user_private"
KIND = "phb"

#: Умения книги, которые движок уже исполняет под каноническим слагом пина.
#:
#: `extra_attack_count` и боевой гейт считают ровно слаги `extra-attack`,
#: `two-extra-attacks`, `three-extra-attacks` (`rules/character.py:73`), а
#: запись книги называет то же умение `phb2024.bard.valor.extra-attack`. Без
#: этой таблицы Коллегия доблести на 6 уровне получала одну атаку вместо двух:
#: текст в листе был, механики нет. Здесь только те умения, чей напечатанный
#: абзац совпадает с пин-записью (сверено по книге), — иначе игрок получил бы
#: механику чужого умения.
CANONICAL_EQUIVALENTS = {
    "phb2024.bard.valor.extra-attack": "extra-attack",
}


class PhbProvenance(BaseModel, frozen=True):
    """Источник записи PHB 2024. Отдельный тип: `Provenance` пакета допускает
    только Foundry/CC-BY, и подставлять туда книгу значило бы соврать в пине."""

    #: r162: тот же маркер источника, что в корпусе (`source.kind`). У PHB он
    #: один по определению, но поле нужно: лист/каталог читают `kind`, а не
    #: разбирают строку источника.
    kind: Literal["phb"] = KIND
    source: Literal["phb-2024-ru"] = MARKER
    license_tag: Literal["user_private"] = LICENSE
    document_id: str
    document_sha256: str
    printed_pages: tuple[int, ...]
    pdf_pages: tuple[int, ...]
    section: str

    def marker(self) -> dict[str, object]:
        """Проекция маркера для листа/каталога: одна выборка отделяет PHB от SRD."""
        return dict(kind=self.kind, source=self.source, license=self.license_tag,
                    document_id=self.document_id, printed_pages=list(self.printed_pages),
                    pdf_pages=list(self.pdf_pages), section=self.section)


class PhbFeatureText(BaseModel, frozen=True):
    """Умение подкласса как напечатано: имя, уровень, страницы, дословный текст.

    Исполняемых полей (`activities`, `passive_effects`) здесь нет намеренно:
    типизированной механики в книге нет, а выдумывать её нельзя. Пока умение
    остаётся текстом — это `adjudication_required`, и это видно в `text`.
    """

    slug: str
    name: str
    level: int
    printed_pages: tuple[int, ...]
    text: str
    #: Что движок делает с умением. Сейчас единственное честное значение —
    #: текст правила: типизированной активности у этих умений нет.
    execution_status: Literal["adjudication_required"] = "adjudication_required"
    blocker: str


def with_canonical_equivalents(record: PhbSubclass) -> PhbSubclass:
    """Дополнить запись подкласса каноническими слагами, которые движок исполняет.

    Движок узнаёт механику не по тексту, а по слагу пина (`extra-attack` →
    вторая атака). Если книга называет то же умение под своим слагом, копия
    записи получает ещё и канонический грант того же уровня — тогда лист и
    бой считают эффект, а исходный слаг остаётся ради маркера и страницы.
    """
    grants = list(record.granted_features)
    known = {str(grant.slug) for grant in grants}
    added = []
    for grant in grants:
        alias = CANONICAL_EQUIVALENTS.get(str(grant.slug))
        if alias and alias not in known:
            added.append(grant.model_copy(update={"slug": alias}))
            known.add(alias)
    if not added:
        return record
    return record.model_copy(update={"granted_features": [*grants, *added]})


class PhbFeature(Feature):
    """r196: умение подкласса PHB 2024 как запись движку, а не пропуск в stderr.

    До r196 у этих 135 умений не было `Feature` в пине, и `derive_sheet`
    писал в stderr «granted feature slug did not resolve to a canonical
    feature; skipping» — игрок не знал, что умение потеряно. Запись есть в
    книге (текст, страницы), поэтому загрузчик отдаёт её как `Feature` с
    маркером `phb-2024-ru` и ПУСТЫМИ `activities`/`passive_effects`: механики
    в книге нет, выдумывать её нельзя. `review.known_divergence` несёт
    напечатанную причину, `source_slug` — подкласс-владелец.
    """

    provenance: PhbProvenance
    feature_type: Literal["subclass_feature"] = "subclass_feature"
    source_slug: str = ""

    def marker(self) -> dict[str, object]:
        return self.provenance.marker()


class PhbSubclass(Subclass):
    """`Subclass` пакета + маркер PHB и дословные тексты умений."""

    provenance: PhbProvenance
    features: list[PhbFeatureText] = Field(default_factory=list)

    def marker(self) -> dict[str, object]:
        return self.provenance.marker()


@lru_cache(maxsize=1)
def _records() -> dict[str, PhbSubclass]:
    """Все PHB-подклассы из каталога данных; нет каталога — пусто.

    Каталог приватный (в git не едет), поэтому отсутствие данных — штатное
    состояние чистого клона, а не ошибка: SRD-набор продолжает работать.
    """
    if not PHB_ROOT.is_dir():
        return {}
    out: dict[str, PhbSubclass] = {}
    for path in sorted(PHB_ROOT.glob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        record = PhbSubclass.model_validate(body)
        if record.slug != path.stem:
            raise ValueError(f"PHB subclass file/name mismatch: {path.name} names {record.slug!r}")
        if record.provenance.source != MARKER or record.provenance.license_tag != LICENSE:
            raise ValueError(f"PHB subclass without source marker: {record.slug}")
        out[record.slug] = record
    return out


def records() -> list[PhbSubclass]:
    return sorted(_records().values(), key=lambda row: row.slug)


def get(slug: str) -> PhbSubclass | None:
    """Запись по id. Идентификатор несёт маркер источника (`phb2024.bard.valor`).

    Короткое имя (`valor`, `champion`) принимается как псевдоним: так подклассы
    назывались в постановках до маркировки id. Псевдоним только читает
    существующую запись — новых id не создаёт; неоднозначное имя (`dance` есть
    и у Барда) не угадывается.
    """
    key = str(slug)
    found = _records().get(key)
    if found is None and "." not in key:
        found = _records().get("phb2024.bard." + key)
    if found is None and "." not in key:
        matches = [row for name, row in _records().items() if name.endswith("." + key)]
        found = matches[0] if len(matches) == 1 else None
    return found


def marker(slug: str) -> dict[str, object] | None:
    """Маркер источника для проекции; `None` — запись не наша (SRD или нет её).

    Понимает и подкласс, и его умение: лист перечисляет именно умения, и
    страница книги нужна там же, где стоит имя умения.
    """
    record = get(slug)
    if record is not None:
        return record.marker()
    for record in _records().values():
        for feature in record.features:
            if feature.slug == slug:
                found = record.marker()
                found["printed_pages"] = list(feature.printed_pages)
                found["feature_level"] = feature.level
                return found
    return None


def feature_name(slug: str) -> str | None:
    """Имя PHB-умения для листа: у этих слагов нет своих `Feature` в пакете."""
    found = feature_text(slug)
    return None if found is None else found[0].name


@lru_cache(maxsize=1)
def _feature_texts() -> dict[str, tuple[PhbFeatureText, PhbSubclass]]:
    """Индекс «слаг умения → (текст книги, подкласс-владелец)».

    Считается один раз на каталог: `get_feature` зовут в циклах (пассивные
    изменения, шкалы, репертуар), и обход 36 записей на каждый слаг был бы
    лишней работой на каждом листе.
    """
    out: dict[str, tuple[PhbFeatureText, PhbSubclass]] = {}
    for record in _records().values():
        for feature in record.features:
            out[feature.slug] = (feature, record)
    return out


def feature_text(slug: str) -> tuple[PhbFeatureText, PhbSubclass] | None:
    """Текст книги для слага умения; `None` — такого умения в книге нет."""
    return _feature_texts().get(str(slug))


def book_feature(slug: str) -> PhbFeature | None:
    """Умение книги как `Feature` движка: запись есть, типизированной механики нет.

    Маркер источника и напечатанные страницы берутся у самого умения
    (`printed_pages` записи подкласса — это диапазон подкласса, а не абзаца),
    причина «не автоматизировано» — в `review.known_divergence`. Модель
    `Feature` морозить нельзя (в пакете она изменяемая), поэтому копия
    отдаётся наружу каждый раз.
    """
    found = feature_text(slug)
    if found is None:
        return None
    text, record = found
    source = record.provenance
    return PhbFeature(
        slug=text.slug,
        name=text.name,
        description=text.text,
        feature_type="subclass_feature",
        source_slug=record.slug,
        provenance=PhbProvenance(
            document_id=source.document_id,
            document_sha256=source.document_sha256,
            printed_pages=tuple(text.printed_pages),
            pdf_pages=tuple(source.pdf_pages),
            section=f"{source.section} · {text.name}",
        ),
        review=ReviewState(known_divergence=text.blocker),
    )



class ExtendedProvenance(BaseModel, frozen=True):
    """Маркер чисто механической записи вне SRD 5.2 (без художественного текста)."""

    kind: Literal["extended"] = "extended"
    source: Literal["solo-realms-2024-mechanics"] = "solo-realms-2024-mechanics"
    license_tag: Literal["mechanics-only"] = "mechanics-only"


class ExtendedBackground(Background):
    """Предыстория D&D 2024 сверх 4 базовых SRD: только игровые правила."""

    provenance: ExtendedProvenance = Field(default_factory=ExtendedProvenance)


def _ext_bg(
    slug: str,
    name: str,
    abilities: tuple[str, str, str],
    skills: list[str],
    tools: list[str],
    feat: str,
    description: str,
) -> ExtendedBackground:
    return ExtendedBackground(
        slug=slug,
        name=name,
        description=description,
        ability_options=BackgroundAbilityChoice(options=frozenset(abilities), cap=2, points=3),
        skill_proficiencies=skills,
        tool_proficiencies=tools,
        languages=["common"],
        starting_feat_slug=feat,
        starting_equipment=[],
        wealth="50",
        provenance=ExtendedProvenance(),
        review=ReviewState(),
    )


_EXTENDED_BACKGROUNDS: dict[str, ExtendedBackground] = {
    "artisan": _ext_bg(
        "artisan",
        "Artisan",
        ("str", "int", "cha"),
        ["inv", "per"],
        ["art:*"],
        "skilled",
        "Характеристики: Сила, Интеллект, Харизма. Навыки: Расследование, Убеждение. Черта: Умелый.",
    ),
    "entertainer": _ext_bg(
        "entertainer",
        "Entertainer",
        ("str", "dex", "cha"),
        ["acr", "prf"],
        ["music:*"],
        "skilled",
        "Характеристики: Сила, Ловкость, Харизма. Навыки: Акробатика, Выступление. Черта: Умелый.",
    ),
    "guard": _ext_bg(
        "guard",
        "Guard",
        ("str", "int", "wis"),
        ["ath", "prc"],
        ["game:*"],
        "alert",
        "Характеристики: Сила, Интеллект, Мудрость. Навыки: Атлетика, Внимательность. Черта: Бдительный.",
    ),
    "guide": _ext_bg(
        "guide",
        "Guide",
        ("dex", "con", "wis"),
        ["ste", "sur"],
        ["art:cartographer"],
        "magic-initiate",
        "Характеристики: Ловкость, Телосложение, Мудрость. Навыки: Скрытность, Выживание. Черта: Посвящённый в магию.",
    ),
}



PHB2024_DIR = Path(__file__).resolve().parent.parent / "integration" / "nat20" / "phb-2024"


def phb2024_pack_enabled() -> bool:
    """Переключатель личного пака PHB 2024 vs коммерческого SRD 5.2.

    SOLO_CONTENT_PACK=srd     -> только легальный SRD 5.2 (коммерческий режим).
    SOLO_CONTENT_PACK=phb2024 -> полный локальный пак PHB 2024 (личный сервер).
    По умолчанию: phb2024 в проде (если папка существует), srd в SOLO_TEST.
    """
    mode = os.environ.get("SOLO_CONTENT_PACK", "").strip().lower()
    if mode == "srd":
        return False
    if mode == "phb2024":
        return PHB2024_DIR.is_dir()
    if os.environ.get("SOLO_TEST"):
        return False
    return PHB2024_DIR.is_dir()


@lru_cache(maxsize=4)
def _load_local_dir(subdir: str, model_cls):
    folder = PHB2024_DIR / subdir
    out = {}
    if not folder.is_dir():
        return out
    for fp in sorted(folder.glob("*.json")):
        try:
            obj = model_cls.model_validate_json(fp.read_text(encoding="utf-8"))
            out[str(obj.slug)] = obj
        except Exception:
            continue
    return out


def _phb_feats() -> dict[str, Feat]:
    return _load_local_dir("feats", Feat) if phb2024_pack_enabled() else {}


def _phb_backgrounds() -> dict[str, Background]:
    return _load_local_dir("backgrounds", Background) if phb2024_pack_enabled() else {}


def _phb_species() -> dict[str, Species]:
    return _load_local_dir("species", Species) if phb2024_pack_enabled() else {}


def _phb_features() -> dict[str, Feature]:
    return _load_local_dir("features", Feature) if phb2024_pack_enabled() else {}


def _phb_spells() -> dict[str, Spell]:
    return _load_local_dir("spells", Spell) if phb2024_pack_enabled() else {}


@lru_cache(maxsize=2)
def _load_phb_class_spell_lists() -> dict[str, frozenset[str]]:
    fp = PHB2024_DIR / "class-spell-lists.json"
    if not fp.is_file():
        return {}
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        return {str(k).casefold(): frozenset(v) for k, v in (data.get("classes") or {}).items()}
    except Exception:
        return {}


def phb_class_spell_lists() -> dict[str, frozenset[str]]:
    return _load_phb_class_spell_lists() if phb2024_pack_enabled() else {}


def apply_phb2024_sheet_bonuses(sheet, spec=None):
    """Применяет механические бонусы PHB 2024 поверх derive_sheet() (только в режиме phb2024).

    - Черта происхождения Стойкий (tough): +2 к максимуму хитов за каждый уровень.
    - Дварф, холмовой (dwarf-hill): +1 к максимуму хитов за каждый уровень (Дварфская закалка).
    """
    if sheet is None or not phb2024_pack_enabled():
        return sheet
    total_level = 1
    hit_dice = getattr(sheet, "hit_dice", None)
    if isinstance(hit_dice, dict) and hit_dice:
        total_level = max(1, sum(int(v or 0) for v in hit_dice.values()))
    elif spec is not None and isinstance(getattr(spec, "classes", None), dict) and spec.classes:
        total_level = max(1, sum(int(v or 0) for v in spec.classes.values()))
    elif spec is not None and getattr(spec, "level", None):
        total_level = max(1, int(spec.level))
    bonus_hp = 0
    feats = set(getattr(sheet, "feats", ()) or ())
    if "tough" in feats:
        bonus_hp += 2 * total_level
    sp_slug = str(getattr(spec, "species_slug", "") or "").lower()
    if sp_slug == "dwarf-hill":
        bonus_hp += 1 * total_level
    updates = {}
    if bonus_hp > 0 and getattr(sheet, "hp_max", None) is not None:
        updates["hp_max"] = int(sheet.hp_max) + bonus_hp

    # Черта Стремительный (speedy): +10 фт к базовой скорости
    if "speedy" in feats and getattr(sheet, "base_speed", None) is not None:
        updates["base_speed"] = int(sheet.base_speed) + 10

    # Боевой стиль Слепой бой (blind-fighting): Слепое зрение 10 фт
    if "blind-fighting" in feats or "blind-fighting" in set(getattr(sheet, "features", ()) or ()):
        senses = getattr(sheet, "senses", None)
        if senses is not None:
            cur_bs = int(getattr(senses, "blindsight", None) or 0)
            if cur_bs < 10:
                updates["senses"] = senses.model_copy(update={"blindsight": 10})

    # Черты владения доспехами (lightly/moderately/heavily-armored)
    armor = set(getattr(sheet, "armor_training", ()) or ())
    armor_before = set(armor)
    if "lightly-armored" in feats:
        armor.update({"light", "shields"})
    if "moderately-armored" in feats:
        armor.add("medium")
    if "heavily-armored" in feats:
        armor.add("heavy")
    if armor != armor_before:
        updates["armor_training"] = tuple(sorted(armor)) if isinstance(getattr(sheet, "armor_training", ()), tuple) else sorted(armor)

    return sheet.model_copy(update=updates) if updates else sheet


class PhbSubclassLoader(BundledAssetLoader):
    """Пакетный загрузчик + PHB-подклассы + 4 доп. предыстории + кэш read-only JSON.

    r272: BundledAssetLoader читал JSON с диска и валидировал Pydantic заново на
    каждый вызов get_item/get_weapon (7600+ чтений на 1 клик в конструкторе = 2 сек).
    Кэширование неизменяемых канонических записей ускоряет contract() в ~50x.
    """

    _shared_cache: dict[tuple[str, str, str], object] = {}
    _shared_slugs: dict[tuple[str, str], tuple[str, ...]] = {}

    def __init__(self, *, root=None):
        super().__init__(root=root)
        self._cache_root = str(getattr(self, "_root", root or ""))

    def _cached(self, kind: str, slug: str, fn):
        key = (self._cache_root, kind, slug)
        if key not in self._shared_cache:
            self._shared_cache[key] = fn(slug)
        return self._shared_cache[key]

    def get_item(self, slug: str):
        return self._cached("item", slug, super().get_item)

    def get_weapon(self, slug: str):
        return self._cached("weapon", slug, super().get_weapon)

    def get_spell(self, slug: str):
        tag = self._pack_tag()
        def _load(s: str):
            local = _phb_spells().get(s)
            if local is not None:
                return local
            return super(PhbSubclassLoader, self).get_spell(s)
        return self._cached(f"spell:{tag}", slug, _load)

    def get_class(self, slug: str):
        return self._cached("class", slug, super().get_class)

    def _pack_tag(self) -> str:
        return "phb2024" if phb2024_pack_enabled() else "srd"

    def get_species(self, slug: str):
        tag = self._pack_tag()
        def _load(s: str):
            local = _phb_species().get(s)
            if local is not None:
                return local
            return super(PhbSubclassLoader, self).get_species(s)
        return self._cached(f"species:{tag}", slug, _load)

    def get_feat(self, slug: str):
        tag = self._pack_tag()
        def _load(s: str):
            local = _phb_feats().get(s)
            if local is not None:
                return local
            return super(PhbSubclassLoader, self).get_feat(s)
        return self._cached(f"feat:{tag}", slug, _load)

    def get_subclass(self, slug: str) -> Subclass | None:
        tag = self._pack_tag()
        def _load(s: str):
            found = super(PhbSubclassLoader, self).get_subclass(s)
            if found is not None:
                return found
            if tag == "srd" and os.environ.get("SOLO_CONTENT_PACK", "").strip().lower() == "srd":
                return None
            record = get(s)
            return None if record is None else with_canonical_equivalents(record)
        return self._cached(f"subclass:{tag}", slug, _load)

    def get_feature(self, slug: str) -> Feature | None:
        tag = self._pack_tag()
        def _load(s: str):
            local = _phb_features().get(s)
            if local is not None:
                return local
            found = super(PhbSubclassLoader, self).get_feature(s)
            if found is not None:
                return found
            return book_feature(s)
        return self._cached(f"feature:{tag}", slug, _load)

    def get_background(self, slug: str) -> Background | None:
        tag = self._pack_tag()
        def _load(s: str):
            local = _phb_backgrounds().get(s)
            if local is not None:
                return local
            found = super(PhbSubclassLoader, self).get_background(s)
            if found is not None:
                return found
            return _EXTENDED_BACKGROUNDS.get(s)
        return self._cached(f"background:{tag}", slug, _load)

    def list_slugs(self, category: Category) -> list[str]:
        tag = self._pack_tag()
        skey = (self._cache_root, tag, str(category))
        if skey not in self._shared_slugs:
            slugs = super().list_slugs(category)
            if category == "subclasses":
                if not (tag == "srd" and os.environ.get("SOLO_CONTENT_PACK", "").strip().lower() == "srd"):
                    slugs = sorted(set(slugs) | set(_records()))
            elif category == "backgrounds":
                slugs = sorted(set(slugs) | set(_EXTENDED_BACKGROUNDS) | set(_phb_backgrounds()))
            elif category == "feats":
                slugs = sorted(set(slugs) | set(_phb_feats()))
            elif category == "features":
                slugs = sorted(set(slugs) | set(_phb_features()))
            elif category == "spells":
                slugs = sorted(set(slugs) | set(_phb_spells()))
            elif category == "species":
                phb_sp = _phb_species()
                if phb_sp:
                    base_set = set(slugs) | set(phb_sp)
                    # Replace single-entry goliath/dragonborn with their PHB 2024 lineages in picker
                    if any(k.startswith("goliath-") for k in phb_sp):
                        base_set.discard("goliath")
                    if any(k.startswith("dragonborn-") for k in phb_sp):
                        base_set.discard("dragonborn")
                    if any(k.startswith("dwarf-") for k in phb_sp):
                        base_set.discard("dwarf")
                    slugs = sorted(base_set)
            self._shared_slugs[skey] = tuple(slugs)
        return list(self._shared_slugs[skey])
