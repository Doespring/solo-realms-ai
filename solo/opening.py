"""r273/r279: живая стартовая экспозиция при создании новой кампании.

Если игрок загрузил книгу или файл приключения, извлекает реальное название,
стартовую главу и вводные страницы книги, чтобы Мастер с первого же сообщения
увлёк игрока в мир приключения, объяснил контекст происходящего и органично
вплёл туда героя (вид, класс, прошлое, предысторию).
"""
from __future__ import annotations

import logging
import os
from typing import Any

from .character_catalog import BACKGROUND_NAMES, CLASS_NAMES, SPECIES_NAMES

logger = logging.getLogger("solo.opening")

OPENING_SYSTEM = (
    "Ты — живой, талантливый Мастер одиночной настольной RPG на русском языке. "
    "Твоя задача — открыть новую кампанию полноценной, захватывающей экспозицией (3–4 содержательных абзаца, "
    "законченная сцена без обрыва на полуслове).\n"
    "Обязательно сделай следующее:\n"
    "1. Если передан фрагмент загруженной книги/приключения — ОПИРАЙСЯ ИМЕННО НА НЕГО! "
    "Игрок не читал эту книгу заранее: с первого сообщения погрузи его в её мир, атмосферу, завязку, "
    "название места и суть происходящего так, чтобы ему сразу стало понятно, где он оказался и почему это интересно.\n"
    "2. Органично вплети героя (имя, вид, класс, прошлое и личную предысторию) прямо в стартовую ситуацию этой истории — "
    "как живого участника, а не отдельную сухую анкету. Если предыстория не задана — аккуратно сымпровизируй, "
    "почему именно такой герой оказался в начале этого приключения.\n"
    "3. Опиши то, что происходит прямо сейчас перед глазами героя (детали окружения, звуки, запахи, свет, движение), "
    "и заверши сцену чётким, зримым крючком или насущным выбором, на который хочется немедленно ответить первым действием.\n"
    "Строгие границы: не выдумывай броски костей, КС, урон, хиты, золото или новые предметы в инвентаре; "
    "не принимай решений и не говори реплик за героя; не пиши <think> или английских терминов движка; "
    "верни только чистый художественный текст на русском."
)


def _ru_identity(build: dict[str, Any] | None) -> tuple[str, str, str]:
    build = build or {}
    sp_raw = str(build.get("species_slug") or "").strip()
    sp = SPECIES_NAMES.get(sp_raw) or SPECIES_NAMES.get(sp_raw.split("-", 1)[0]) or sp_raw or "странник"
    classes = build.get("classes") or {}
    cl_raw = str(next(iter(classes.keys()), "") or build.get("class_slug") or "").strip()
    cl = CLASS_NAMES.get(cl_raw, cl_raw or "искатель приключений")
    bg_raw = str(build.get("background_slug") or "").strip()
    bg = BACKGROUND_NAMES.get(bg_raw, bg_raw or "")
    return sp, cl, bg


def extract_book_context(preparation: Any, draft_id: str | None) -> dict[str, str]:
    """Извлекает название и вводный текст загруженной книги/файла из черновика."""
    out = {"title": "", "chapter": "", "excerpt": ""}
    if not preparation or not draft_id:
        return out
    try:
        from .preparation import Draft
        draft = preparation.get(draft_id)
        body = Draft.model_validate(draft["body"])
    except Exception:
        return out

    # Вариант 1: обычные текстовые sources в черновике
    if getattr(body, "sources", None):
        chunks = []
        for s in body.sources[:2]:
            name = getattr(s, "name", "") or (s.get("name", "") if isinstance(s, dict) else "")
            if name and not out["title"]:
                out["title"] = str(name).rsplit(".", 1)[0][:100]
            txt = getattr(s, "text", "") or (s.get("text", "") if isinstance(s, dict) else "")
            if txt:
                chunks.append(str(txt).strip()[:2500])
        if chunks:
            out["excerpt"] = "\n\n".join(chunks)[:4000]
            return out

    # Вариант 2: книга в AdventureLibrary
    bundle_id = getattr(body, "adventure_bundle", None)
    if not bundle_id:
        return out
    try:
        from .adventure_library import AdventureLibrary
        lib = AdventureLibrary(preparation.store.path.parent)
        b = lib.get(bundle_id)
        out["title"] = str(b.get("title") or "").strip()[:120]
        start = (b.get("readiness") or {}).get("start") or {}
        out["chapter"] = str(start.get("title") or "").strip()[:120]
        doc_id = start.get("document")
        if not doc_id and b.get("jobs"):
            doc_id = b["jobs"][0].get("document")
        if doc_id:
            collected: list[str] = []
            total_len = 0
            # Берём содержательные вводные страницы (пропускаем обложку/пустые/оглавление)
            start_page = max(1, int(start.get("page") or 1))
            for pnum in range(start_page, start_page + 14):
                txt = (lib.page_text(bundle_id, doc_id, pnum) or "").strip()
                if len(txt) < 180:
                    continue
                low = txt.lower()
                if "содержание" in low[:120] and txt.count("...") > 4:
                    continue
                collected.append(f"[Стр. {pnum}]\n{txt[:1400]}")
                total_len += len(collected[-1])
                if total_len >= 3800:
                    break
            out["excerpt"] = "\n\n".join(collected)[:4200]
    except Exception as exc:
        logger.warning("extract_book_context failed: %s", exc)
    return out


def fallback_exposition(
    *,
    name: str,
    build: dict[str, Any] | None,
    description: str,
    hero_background: str,
    book_title: str = "",
    book_chapter: str = "",
) -> str:
    sp, cl, bg = _ru_identity(build)
    role_parts = [sp.lower(), cl.lower()]
    if bg:
        role_parts.append(f"в прошлом {bg.lower()}")
    who = f"{name} — {', '.join(role_parts)}."
    setting = (description or "").strip()
    back = (hero_background or "").strip()
    paragraphs = [who]
    if book_title or book_chapter:
        head = " · ".join(x for x in (book_title, book_chapter) if x)
        paragraphs.append(f"Перед вами открывается история «{head}».")
    if back:
        short_back = back[:900] + ("…" if len(back) > 900 else "")
        paragraphs.append(f"Ваша предыстория привела вас сюда не случайно: {short_back}")
    if setting and setting not in ("Открытая песочница.", "Приключение по описанию игрока."):
        paragraphs.append(f"Сейчас вокруг вас: {setting} Что вы делаете?")
    else:
        paragraphs.append(
            "Сумерки опускаются на незнакомый перекрёсток; впереди мерцают огни и слышны голоса, "
            "а воздух полон ощущения, что история уже началась. Что вы делаете?"
        )
    return "\n\n".join(paragraphs)


async def generate_opening_exposition(
    game: Any,
    *,
    name: str,
    build: dict[str, Any] | None,
    description: str,
    hero_background: str,
    book_title: str = "",
    book_chapter: str = "",
    book_excerpt: str = "",
) -> str:
    """Генерирует живую стартовую экспозицию через активного облачного Мастера."""
    fb = fallback_exposition(
        name=name,
        build=build,
        description=description,
        hero_background=hero_background,
        book_title=book_title,
        book_chapter=book_chapter,
    )
    if os.environ.get("SOLO_TEST") == "1":
        return fb
    llm = getattr(game, "llm", None)
    if llm is None or not hasattr(llm, "stream"):
        return fb

    sp, cl, bg = _ru_identity(build)
    back = (hero_background or "").strip()
    setting = (description or "").strip()
    parts = [
        f"Герой: {name}",
        f"Вид: {sp}",
        f"Класс: {cl}",
        f"Прошлое (предыстория правил): {bg or 'не указано'}",
        f"Личная предыстория от игрока: {back[:8000] if back else '(не указана — сымпровизируй органичную завязку под вид, класс и прошлое героя)'}",
    ]
    if book_title:
        parts.append(f"Загруженная книга/кампания: {book_title}")
    if book_chapter:
        parts.append(f"Стартовая глава: {book_chapter}")
    if setting:
        parts.append(f"Заметка игрока о мире: {setting}")
    if book_excerpt:
        parts.append(f"Фрагмент начала загруженной книги (используй его как основу мира и стартовой сцены):\n{book_excerpt}")
    parts.append("\nНапиши захватывающую, цельную стартовую экспозицию на русском языке: 3–4 коротких абзаца, разделённых пустой строкой (не одним полотном!). Реплики и крики NPC выноси на отдельную строку с длинного тире «— », мысли выделяй *курсивом*.")
    user_prompt = "\n".join(parts)

    try:
        chunks: list[str] = []
        async for piece in llm.stream(
            OPENING_SYSTEM,
            user_prompt,
            role="narrator",
            temperature=0.75,
            max_tokens=1800,
        ):
            if isinstance(piece, str):
                chunks.append(piece)
        text = "".join(chunks).strip()
        if len(text) >= 120 and "<think>" not in text.lower():
            return text
    except Exception as exc:
        logger.warning("opening exposition LLM fallback: %s", exc)
    return fb
