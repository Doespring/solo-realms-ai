#!/usr/bin/env python3
"""Enrich classes (from next.dnd.su/class/<slug>/lore), species (from dnd.su/race/),
and backgrounds (literary prose first, compact mechanics footer) in solo/data/dnd_su_ru.json
and regenerate web/v2/wizard-info.js.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solo.nat20_wizard import _frame
from tools.sync_dnd_su import fetch, strip_html, norm_key


def clean(s: str) -> str:
    s = str(s or "").replace("\r", "").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def main():
    p = Path("solo/data/dnd_su_ru.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    loader, _, _ = _frame()

    # ── 1. CLASSES (12): literary lore from next.dnd.su/class/<slug>/lore + compact mechanics footer
    print("Fetching literary lore for 12 classes from next.dnd.su/class/<slug>/lore...", flush=True)
    for cslug in loader.list_slugs("classes"):
        h = fetch(f"/class/{cslug}/lore")
        lore_text = ""
        m = re.search(r'data-page="lore"[^>]*>(.*?)</div>(?=\s*<div[^>]*class=[\'"]multiforo|\s*</div>)', h, re.S)
        if not m:
            idx = h.find('data-page="lore"')
            if idx != -1:
                lore_text = clean(strip_html(h[idx:idx + 3500]))
                # strip opening tag remnant
                lore_text = re.sub(r'^[^>]*>', '', lore_text).strip()
        else:
            lore_text = clean(strip_html(m.group(1)))

        # Keep first 3 rich literary paragraphs
        paras = [x.strip() for x in lore_text.split("\n\n") if len(x.strip()) > 40 and not x.strip().startswith("Ключевые атрибуты")]
        literary = "\n\n".join(paras[:3])

        row = data["classes"].get(cslug) or {}
        old_desc = str(row.get("description") or "")
        # Extract compact 1-line mechanics summary (Primary ability + Hit Die)
        ab_m = re.search(r"Основная характеристика:\s*([^\n]+)", old_desc)
        hd_m = re.search(r"Кость хитов:\s*([^\n]+)", old_desc)
        sv_m = re.search(r"Владение спасбросками:\s*([^\n]+)", old_desc)
        mech_bits = []
        if ab_m:
            mech_bits.append(f"Основная характеристика: {ab_m.group(1).strip()}")
        if hd_m:
            mech_bits.append(f"Кость хитов: {hd_m.group(1).strip()}")
        if sv_m:
            mech_bits.append(f"Спасброски: {sv_m.group(1).strip()}")
        mech_footer = " · ".join(mech_bits)

        subtitle = str(row.get("subtitle") or "").strip()
        parts = []
        if subtitle:
            parts.append(subtitle + ".")
        if literary:
            parts.append(literary)
        if mech_footer:
            parts.append(mech_footer)
        if parts:
            row["description"] = "\n\n".join(parts)[:2200]
            data["classes"][cslug] = row
        print(f"  class {cslug:10s}: literary={len(literary)} chars", flush=True)

    # ── 2. SPECIES (10): literary lore from dnd.su/race/ + compact traits footer
    print("Fetching literary lore for 10 species from dnd.su/race/...", flush=True)
    race_index = fetch("https://dnd.su/race/")
    race_links = {}
    for m in re.finditer(r'href="(/race/\d+-[^"]+)"[^>]*>.*?<div[^>]*class=[\'"][^\'"]*title[^\'"]*[\'"][^>]*>(.*?)</div>', race_index, re.S):
        link = m.group(1)
        m_slug = re.search(r"/race/\d+-(.+?)/?$", link)
        if m_slug:
            race_links[norm_key(m_slug.group(1))] = "https://dnd.su" + link
    # Fallback direct regex on hrefs
    for link in re.findall(r'href="(/race/\d+-[^"/]+/)"', race_index):
        m_slug = re.search(r"/race/\d+-(.+?)/?$", link)
        if m_slug:
            k = norm_key(m_slug.group(1))
            race_links.setdefault(k, "https://dnd.su" + link)

    for sp in ["aasimar", "dragonborn", "dwarf", "elf", "gnome", "goliath", "halfling", "human", "orc", "tiefling"]:
        rurl = race_links.get(sp)
        literary = ""
        if rurl:
            try:
                rh = fetch(rurl)
                # Extract literary paragraphs from description/lore section
                m_desc = re.search(r'<div[^>]*itemprop=["\']articleBody["\'][^>]*>(.*?)</div>\s*</article>', rh, re.S)
                chunk = m_desc.group(1) if m_desc else rh
                ps = [clean(strip_html(x)) for x in re.findall(r"<p[^>]*>(.*?)</p>", chunk, re.S)]
                good = [
                    x for x in ps
                    if len(x) >= 90
                    and not any(bad in x for bad in (
                        "Увеличение характеристик", "Возраст.", "Мировоззрение.",
                        "Размер.", "Скорость.", "Языки.", "Вы можете говорить",
                        "Ваша базовая скорость", "Тёмное зрение.", "Владение навыками",
                        "Бонус владения", "спасброск", "Сопротивление урону",
                    ))
                ]
                literary = "\n\n".join(good[:2])
            except Exception as e:
                print(f"  WARN race {sp}: {e}", flush=True)

        row = data["species"].get(sp) or {}
        old_desc = str(row.get("description") or "")
        first_line = old_desc.split("\n\n")[0] if old_desc else ""
        if literary:
            row["description"] = (literary + ("\n\n" + first_line if first_line else ""))[:2200]
            data["species"][sp] = row
        print(f"  species {sp:10s}: literary={len(literary)} chars (url={rurl})", flush=True)

    # ── 3. BACKGROUNDS (16): put literary narrative FIRST, compact mechanics footer SECOND
    print("Reordering 16 backgrounds (literary prose first)...", flush=True)
    for slug, row in (data.get("backgrounds") or {}).items():
        desc = str(row.get("description") or "").strip()
        if "\n\n" in desc:
            head, body = desc.split("\n\n", 1)
            if head.startswith("Характеристики:"):
                compact_mech = " · ".join(line.strip() for line in head.split("\n") if line.strip())
                row["description"] = f"{body.strip()}\n\n{compact_mech}"

    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {p} ({p.stat().st_size} bytes)", flush=True)

    # ── 4. Regenerate web/v2/wizard-info.js overlay ───────────────────────────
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
    print(f"Updated web/v2/wizard-info.js ({len(overlay)} literary dnd.su entries)", flush=True)


if __name__ == "__main__":
    main()
