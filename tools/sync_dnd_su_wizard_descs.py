#!/usr/bin/env python3
"""Re-extract clean, structured dnd.su descriptions for all 12 classes,
10 species (+ lineages), and 16 backgrounds into solo/data/dnd_su_ru.json
and regenerate the overlay in web/v2/wizard-info.js.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solo.nat20_wizard import _frame
from tools.sync_dnd_su import fetch, strip_html, norm_key, extract_html_list_items


def clean(s: str) -> str:
    s = str(s or "").replace("\r", "").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def main():
    p = Path("solo/data/dnd_su_ru.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    loader, _, _ = _frame()

    # ── 1. CLASSES (12) — subtitle + Core Traits table ────────────────────────
    print("Syncing 12 classes (subtitle + Core Traits)...", flush=True)
    for cslug in loader.list_slugs("classes"):
        h = fetch(f"/class/{cslug}")
        subtitle = ""
        ms = re.search(r'class=["\'][^"\']*class__subtitle[^"\']*["\'][^>]*>(.*?)</span>', h, re.S)
        if ms:
            subtitle = clean(strip_html(ms.group(1)))

        traits = []
        for m in re.finditer(
            r'<div[^>]*class="class__core_traits__trait"[^>]*>.*?<div[^>]*class="class__core_traits__caption"[^>]*>(.*?)</div>.*?<div[^>]*class="class__core_traits__text"[^>]*>(.*?)</div>',
            h,
            re.S,
        ):
            cap = clean(strip_html(m.group(1)))
            val = clean(strip_html(m.group(2)))
            if cap and val and "стартовое снаряжение" not in cap.lower():
                traits.append(f"{cap}: {val}")

        parts = []
        if subtitle:
            parts.append(subtitle + ".")
        if traits:
            parts.append("\n".join(traits))
        desc = "\n\n".join(parts)
        row = data["classes"].setdefault(cslug, {"name_ru": cslug, "name_en": cslug.title(), "url": f"https://next.dnd.su/class/{cslug}"})
        row["subtitle"] = subtitle
        row["description"] = desc
        print(f"  class {cslug:10s}: {subtitle[:60]} ({len(traits)} traits)", flush=True)

    # ── 2. SPECIES (10 base + lineages) ───────────────────────────────────────
    print("Syncing 10 species (+ lineages)...", flush=True)
    for sp in ["aasimar", "dragonborn", "dwarf", "elf", "gnome", "goliath", "halfling", "human", "orc", "tiefling"]:
        h = fetch(f"/species/{sp}")
        # Basic stats list (Тип существа, Размер, Скорость)
        stats = []
        for m in re.finditer(r"<li>\s*<b>([^<]+)</b>\s*:\s*(.*?)</li>", h, re.S):
            k = clean(strip_html(m.group(1)))
            v = clean(strip_html(m.group(2)))
            if k in ("Тип существа", "Размер", "Скорость"):
                stats.append(f"{k}: {v}")

        # Species features (<p class="article-body__feature">)
        feats = []
        seen_f = set()
        for m in re.finditer(r'<p[^>]*class="article-body__feature"[^>]*>(.*?)</p>', h, re.S):
            txt = clean(strip_html(m.group(1)))
            if txt and txt[:30] not in seen_f:
                seen_f.add(txt[:30])
                feats.append(txt)

        parts = []
        if stats:
            parts.append(" · ".join(stats))
        if feats:
            parts.append("\n\n".join(feats[:6]))
        desc = "\n\n".join(parts)
        row = data["species"].setdefault(sp, {"name_ru": sp, "name_en": sp.title(), "url": f"https://next.dnd.su/species/{sp}"})
        row["description"] = desc[:2200]
        print(f"  species {sp:10s}: {len(stats)} stats, {len(feats)} features", flush=True)

        # Also extract multiforo lineages (e.g., elf-wood, elf-high, elf-drow, gnome-forest, gnome-rock)
        for lm in re.finditer(
            r'<div[^>]*class=[\'"]multiforo[\'"][^>]*caption="([^"]+)"[^>]*data-page="([^"]+)"[^>]*>(.*?)</div>(?=\s*<div[^>]*class=[\'"]multiforo|\s*</div>)',
            h,
            re.S,
        ):
            lcap = html_lib.unescape(lm.group(1)).strip()
            lpage = lm.group(2).strip().lower()
            lbody = lm.group(3)
            lfeats = [clean(strip_html(x)) for x in re.findall(r'<p[^>]*class="article-body__feature"[^>]*>(.*?)</p>', lbody, re.S)]
            lslug = f"{sp}-{lpage}"
            if lfeats:
                lparts = ([(" · ".join(stats))] if stats else []) + ["\n\n".join(lfeats[:6])]
                data["species"][lslug] = {
                    "name_ru": lcap,
                    "name_en": f"{sp.title()} ({lpage.title()})",
                    "description": "\n\n".join(lparts)[:2200],
                    "url": f"https://next.dnd.su/species/{sp}/{lpage}",
                }

    # ── 3. BACKGROUNDS (16) — structured params + narrative desc ──────────────
    print("Syncing 16 backgrounds (params + narrative)...", flush=True)
    bg_items = extract_html_list_items(fetch("/backgrounds/"))
    bg_by_en = {norm_key(r["title_en"]): r for r in bg_items if r.get("title_en")}
    for slug in loader.list_slugs("backgrounds"):
        doc = loader.get_background(slug)
        en = str(getattr(doc, "name", slug))
        hit = bg_by_en.get(norm_key(slug)) or bg_by_en.get(norm_key(en))
        if not hit:
            continue
        bh = fetch(hit["link"])
        params = []
        m_ul = re.search(r"<ul[^>]*params-backgrounds[^>]*>(.*?)</ul>", bh, re.S)
        if m_ul:
            for li in re.findall(r"<li[^>]*>(.*?)</li>", m_ul.group(1), re.S):
                if 'itemprop="description"' in li or "subsection desc" in li:
                    continue
                t = clean(strip_html(li))
                if t and not t.startswith("Снаряжение:"):
                    params.append(t)
        narr = ""
        m_d = re.search(r'<div[^>]*itemprop=["\']description["\'][^>]*>(.*?)</div>', bh, re.S)
        if m_d:
            narr = clean(strip_html(m_d.group(1)))
        full_desc = ("\n".join(params) + ("\n\n" + narr if narr else "")).strip()
        data["backgrounds"][slug] = {
            "name_ru": hit["title"],
            "name_en": hit["title_en"] or en,
            "description": full_desc[:2200],
            "url": "https://next.dnd.su" + hit["link"],
        }
        print(f"  bg {slug:12s}: {len(params)} params, narr={len(narr)} chars", flush=True)

    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {p} ({p.stat().st_size} bytes)", flush=True)

    # ── 4. Regenerate clean web/v2/wizard-info.js overlay from dnd_su_ru.json ─
    wi_p = Path("web/v2/wizard-info.js")
    wi_src = wi_p.read_text(encoding="utf-8")
    marker = "/* ── dnd.su official descriptions overlay ── */"
    if marker in wi_src:
        wi_src = wi_src[:wi_src.index(marker)].rstrip() + "\n"

    overlay = {}
    for cat in ("species", "classes", "subclasses", "backgrounds", "feats"):
        for slug, row in (data.get(cat) or {}).items():
            desc = clean(row.get("description", ""))
            if desc:
                overlay[slug] = desc
                # Also map capitalized English species base name (e.g. 'Elf', 'Human')
                if cat == "species" and "-" not in slug:
                    overlay[slug.title()] = desc

    wi_src = (
        wi_src.rstrip()
        + "\n\n"
        + marker
        + "\nObject.assign(window.WIZARD_INFO, "
        + json.dumps(overlay, ensure_ascii=False, indent=2)
        + ");\n"
    )
    wi_p.write_text(wi_src, encoding="utf-8")
    print(f"Updated web/v2/wizard-info.js ({len(overlay)} dnd.su entries)", flush=True)


if __name__ == "__main__":
    main()
