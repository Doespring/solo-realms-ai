#!/usr/bin/env python3
"""Sync Russian names and descriptions exclusively from next.dnd.su / dnd.su
for all entities in SoloRealmsAI-Nat20 into solo/data/dnd_su_ru.json.
"""
from __future__ import annotations

import concurrent.futures
import html as html_lib
import json
import re
import sys
import threading
import time
import urllib.request
from pathlib import Path

BASE = "https://next.dnd.su"
BASE_CLASSIC = "https://dnd.su"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

SPELL_EN_ALIASES = {
    "acid-arrow": "melfs-acid-arrow",
    "arcanists-magic-aura": "nystuls-magic-aura",
    "arcane-hand": "bigbys-hand",
    "arcane-sword": "mordenkainens-sword",
    "black-tentacles": "evards-black-tentacles",
    "faithful-hound": "mordenkainens-faithful-hound",
    "floating-disk": "tensers-floating-disk",
    "freezing-sphere": "otilukes-freezing-sphere",
    "hideous-laughter": "tashas-hideous-laughter",
    "instant-summons": "drawmijs-instant-summons",
    "irresistible-dance": "ottos-irresistible-dance",
    "magnificent-mansion": "mordenkainens-magnificent-mansion",
    "private-sanctum": "mordenkainens-private-sanctum",
    "resilient-sphere": "otilukes-resilient-sphere",
    "secret-chest": "leomunds-secret-chest",
    "telepathic-bond": "rarys-telepathic-bond",
    "tiny-hut": "leomunds-tiny-hut",
    "jallarzi-s-storm-of-radiance": "jallarzis-storm-of-radiance",
    "tasha-s-bubbling-cauldron": "tashas-bubbling-cauldron",
    "yolande-s-regal-presence": "yolandes-regal-presence",
    "mind-whip": "tashas-mind-whip",
}

# Classic dnd.su fallback links for 2014/XGE/TCoE spells not yet on next.dnd.su
CLASSIC_SPELL_URLS = {
    "mind-whip": "https://dnd.su/spells/2894-tashas-mind-whip/",
    "shadow-blade": "https://dnd.su/spells/454-shadow-blade/",
    "spirit-shroud": "https://dnd.su/spells/2893-spirit-shroud/",
}

_rate_lock = threading.Lock()
_last_req = [0.0]


def fetch(path: str, retries: int = 5) -> str:
    url = path if path.startswith("http") else (BASE + path)
    last_err = None
    for attempt in range(retries):
        with _rate_lock:
            now = time.monotonic()
            wait = 0.22 - (now - _last_req[0])
            if wait > 0:
                time.sleep(wait)
            _last_req[0] = time.monotonic()
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            last_err = e
            backoff = min(8.0, 1.2 * (2 ** attempt))
            time.sleep(backoff)
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def norm_key(s: str) -> str:
    s = html_lib.unescape(str(s or "")).lower()
    s = s.replace("\u2019", "'").replace("'", "")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def strip_html(frag: str) -> str:
    if not frag:
        return ""
    frag = re.sub(r"<\s*br\s*/?\s*>", "\n", frag, flags=re.I)
    frag = re.sub(r"</\s*(?:p|div|li|tr|h[1-6])\s*>", "\n\n", frag, flags=re.I)
    frag = re.sub(r"<\s*td[^>]*>", " ", frag, flags=re.I)
    frag = re.sub(r"<[^>]+>", "", frag)
    txt = html_lib.unescape(frag).replace("\xa0", " ")
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"[ \t]*\n[ \t]*", "\n", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


def extract_embedded_json_items(page_html: str) -> list[dict]:
    decoder = json.JSONDecoder()
    items = []
    for m in re.finditer(r'\[\{"(?:id|title)":', page_html):
        start = m.start()
        try:
            obj, _ = decoder.raw_decode(page_html[start:])
            if isinstance(obj, list) and obj and isinstance(obj[0], dict) and ("title_en" in obj[0] or "link" in obj[0]):
                if len(obj) > len(items):
                    items = obj
        except Exception:
            continue
    return items


def extract_html_list_items(page_html: str) -> list[dict]:
    out = []
    for m in re.finditer(
        r"data-search=['\"]([^'\"]+)['\"][^>]*>.*?<a\s+href=['\"]([^'\"]+)['\"]",
        page_html,
        re.S,
    ):
        parts = [p.strip() for p in html_lib.unescape(m.group(1)).split(",") if p.strip()]
        link = m.group(2).strip()
        if len(parts) >= 2:
            out.append({"title": parts[0], "title_en": parts[1], "link": link})
        elif len(parts) == 1:
            out.append({"title": parts[0], "title_en": "", "link": link})
    return out


def parse_spell_card(card_html: str) -> dict:
    def li_val(cls_name: str, fallback_prefix: str = "") -> str:
        m = re.search(rf"<li[^>]*class=['\"][^'\"]*\b{cls_name}\b[^'\"]*['\"][^>]*>(.*?)</li>", card_html, re.S)
        if not m and fallback_prefix:
            m = re.search(rf"<li[^>]*>\s*<strong>[^<]*{fallback_prefix}[^<]*</strong>(.*?)</li>", card_html, re.S | re.I)
        if not m:
            return ""
        txt = strip_html(m.group(1))
        txt = re.sub(r"^[^:]{2,32}:\s*", "", txt).strip()
        return txt

    title_ru, title_en = "", ""
    m_h = re.search(r"<h2[^>]*class=['\"][^'\"]*card-title[^'\"]*['\"][^>]*>(.*?)</h2>", card_html, re.S)
    if m_h:
        raw_t = strip_html(m_h.group(1))
        m_br = re.match(r"^(.*?)\s*\[([^\]]+)\]", raw_t)
        if m_br:
            title_ru, title_en = m_br.group(1).strip(), m_br.group(2).strip()

    school_level = ""
    m_sl = re.search(r"<li[^>]*class=['\"][^'\"]*\b(?:school_level|size-type-alignment)\b[^'\"]*['\"][^>]*>(.*?)</li>", card_html, re.S)
    if m_sl:
        school_level = strip_html(m_sl.group(1))

    desc = ""
    m_desc = re.search(r"<div[^>]*itemprop=['\"]description['\"][^>]*>(.*?)</div>\s*</li>", card_html, re.S)
    if not m_desc:
        m_desc = re.search(r"<div[^>]*itemprop=['\"]description['\"][^>]*>(.*?)</div>", card_html, re.S)
    if m_desc:
        desc = strip_html(m_desc.group(1))

    return {
        "title_ru": title_ru,
        "title_en": title_en,
        "school_level": school_level,
        "cast_time": li_val("cast_time", "Время"),
        "range": li_val("range", "Дистанц"),
        "components": li_val("components", "Компонент"),
        "duration": li_val("duration", "Длительност"),
        "description": desc,
    }


def parse_generic_card_desc(card_html: str) -> tuple[str, str, str]:
    title_ru, title_en = "", ""
    m_h = re.search(r"<h2[^>]*class=['\"][^'\"]*card-title[^'\"]*['\"][^>]*>(.*?)</h2>", card_html, re.S)
    if m_h:
        raw_t = strip_html(m_h.group(1))
        m_br = re.match(r"^(.*?)\s*\[([^\]]+)\]", raw_t)
        if m_br:
            title_ru, title_en = m_br.group(1).strip(), m_br.group(2).strip()
        else:
            title_ru = raw_t
    desc = ""
    m_d = re.search(r"<div[^>]*itemprop=['\"]description['\"][^>]*>(.*?)</div>\s*(?:</li>|</div>)", card_html, re.S)
    if not m_d:
        m_d = re.search(r"<div[^>]*itemprop=['\"]description['\"][^>]*>(.*?)</div>", card_html, re.S)
    if not m_d:
        m_d = re.search(r"<div[^>]*itemprop=['\"]articleBody['\"][^>]*>(.*?)</div>\s*</article>", card_html, re.S)
    if m_d:
        desc = strip_html(m_d.group(1))
    return title_ru, title_en, desc


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from solo.nat20_wizard import _frame

    out_path = Path("solo/data/dnd_su_ru.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        result = json.loads(out_path.read_text(encoding="utf-8"))
    else:
        result = {}
    result["source"] = "https://next.dnd.su"
    result["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for k in ("spells", "classes", "subclasses", "species", "backgrounds", "feats", "items", "monsters"):
        result.setdefault(k, {})

    def save():
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    loader, _, _ = _frame()

    # ── 1. SPELLS (370) ───────────────────────────────────────────────────────
    print("Fetching /spells/ index...", flush=True)
    spells_html = fetch("/spells/")
    spell_index = extract_embedded_json_items(spells_html)
    print(f"  index has {len(spell_index)} spells", flush=True)
    by_en = {}
    by_link_slug = {}
    for row in spell_index:
        k_en = norm_key(row.get("title_en", ""))
        if k_en:
            by_en[k_en] = row
        link = str(row.get("link") or "")
        m_ls = re.search(r"/spells/\d+-(.+?)/?$", link)
        if m_ls:
            by_link_slug[norm_key(m_ls.group(1))] = row

    nat_spells = list(loader.list_slugs("spells"))
    to_fetch = []
    for slug in nat_spells:
        if result["spells"].get(slug, {}).get("description"):
            continue
        doc = loader.get_spell(slug)
        en_name = str(getattr(doc, "name", "") or slug)
        cands = [
            norm_key(slug),
            norm_key(en_name),
            SPELL_EN_ALIASES.get(slug, ""),
            norm_key(SPELL_EN_ALIASES.get(slug, "")),
        ]
        hit = None
        for c in cands:
            if not c:
                continue
            hit = by_en.get(c) or by_link_slug.get(c)
            if hit:
                break
        if not hit:
            ns = norm_key(slug)
            for k, row in by_en.items():
                if k.endswith("-" + ns) or k == ns:
                    hit = row
                    break
        if hit:
            to_fetch.append((slug, en_name, hit, BASE + str(hit.get("link") or "")))
        elif slug in CLASSIC_SPELL_URLS:
            to_fetch.append((slug, en_name, {}, CLASSIC_SPELL_URLS[slug]))

    print(f"Fetching {len(to_fetch)} spell cards (2 workers, polite rate)...", flush=True)

    def load_one_spell(item):
        slug, en_name, row, url = item
        try:
            card_html = fetch(url)
            parsed = parse_spell_card(card_html)
            tags = row.get("item_tags") or {}
            if isinstance(tags, list):
                tags = {}
            return slug, {
                "name_ru": html_lib.unescape(str(row.get("title") or parsed["title_ru"] or "")).strip(),
                "name_en": html_lib.unescape(str(row.get("title_en") or parsed["title_en"] or en_name)).strip(),
                "level": row.get("level") if "level" in row else getattr(loader.get_spell(slug), "level", None),
                "school": html_lib.unescape(str(row.get("school") or parsed["school_level"] or "")).strip(),
                "cast_time": parsed["cast_time"],
                "range": parsed["range"],
                "components": parsed["components"],
                "duration": parsed["duration"],
                "concentration": bool("concentration" in tags or "Концентрация" in parsed["duration"]),
                "ritual": bool("ritual" in tags or "ритуал" in parsed["cast_time"].lower()),
                "description": parsed["description"],
                "url": url,
            }
        except Exception as e:
            print(f"  WARN spell {slug}: {e}", flush=True)
            return slug, None

    done_cnt = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        for slug, data in ex.map(load_one_spell, to_fetch):
            if data and data.get("name_ru"):
                result["spells"][slug] = data
            done_cnt += 1
            if done_cnt % 50 == 0:
                save()
                print(f"  progress spells: {done_cnt}/{len(to_fetch)}", flush=True)
    save()
    print(f"  done spells: {len(result['spells'])}/{len(nat_spells)}", flush=True)

    # ── 2. CLASSES (12) & SUBCLASSES (48) ─────────────────────────────────────
    print("Fetching 12 classes + subclasses...", flush=True)
    nat_classes = list(loader.list_slugs("classes"))
    nat_subclasses = {s: loader.get_subclass(s) for s in loader.list_slugs("subclasses")}
    sub_by_norm = {}
    for s, doc in nat_subclasses.items():
        sub_by_norm[norm_key(s)] = s
        sub_by_norm[norm_key(getattr(doc, "name", ""))] = s

    for cslug in nat_classes:
        chtml = fetch(f"/class/{cslug}")
        m_h2 = re.search(r"<h2[^>]*class=['\"][^'\"]*card-title[^'\"]*['\"][^>]*>(.*?)</h2>", chtml, re.S)
        m_t = re.search(r"<h1[^>]*>(.*?)</h1>", chtml, re.S)
        raw_t = strip_html(m_h2.group(1) if m_h2 else (m_t.group(1) if m_t else cslug))
        m_br = re.match(r"^(.*?)\s*\[([^\]]+)\]", raw_t)
        cname_ru = m_br.group(1).strip() if m_br else raw_t
        cname_en = m_br.group(2).strip() if m_br else str(loader.get_class(cslug).name)

        cdesc = ""
        m_intro = re.search(r"<div[^>]*class=['\"][^'\"]*class__description[^'\"]*['\"][^>]*>(.*?)</div>", chtml, re.S)
        if m_intro:
            cdesc = strip_html(m_intro.group(1))
        if not cdesc:
            m_p = re.search(r"<div[^>]*itemprop=['\"]articleBody['\"][^>]*>.*?(<p[^>]*>.*?</p>)", chtml, re.S)
            if m_p:
                cdesc = strip_html(m_p.group(1))

        result["classes"][cslug] = {
            "name_ru": cname_ru,
            "name_en": cname_en,
            "description": cdesc[:1200],
            "url": f"{BASE}/class/{cslug}",
        }

        for sm in re.finditer(
            r'<div[^>]*class="class__subclass__holder"[^>]*data-title="([^"]+)"[^>]*data-code="subclass\.([^"]+)"[^>]*>(.*?)(?=<div[^>]*class="class__subclass__holder"|</section>|$)',
            chtml,
            re.S,
        ):
            stitle_ru = html_lib.unescape(sm.group(1)).strip()
            scode = sm.group(2).strip()
            sbody = sm.group(3)
            sdesc = ""
            m_sd = re.search(r'data-level="0"[^>]*>(.*?)</div>', sbody, re.S)
            if m_sd:
                sdesc = strip_html(m_sd.group(1))
            if not sdesc:
                m_sp = re.search(r"<p[^>]*>(.*?)</p>", sbody, re.S)
                if m_sp:
                    sdesc = strip_html(m_sp.group(1))
            matched_sub = sub_by_norm.get(norm_key(scode))
            if not matched_sub:
                for nat_s, sdoc in nat_subclasses.items():
                    if getattr(sdoc, "class_slug", None) == cslug:
                        n_en = norm_key(getattr(sdoc, "name", ""))
                        if norm_key(scode) in n_en or norm_key(nat_s) in norm_key(scode) or norm_key(scode) in norm_key(nat_s):
                            matched_sub = nat_s
                            break
            if matched_sub:
                result["subclasses"][matched_sub] = {
                    "name_ru": stitle_ru,
                    "name_en": str(getattr(nat_subclasses[matched_sub], "name", scode)),
                    "class_slug": cslug,
                    "description": sdesc[:1200],
                    "url": f"{BASE}/class/{cslug}#{scode}",
                }
    save()
    print(f"  done classes: {len(result['classes'])}/12, subclasses: {len(result['subclasses'])}/{len(nat_subclasses)}", flush=True)

    # ── 3. SPECIES (10 base) ──────────────────────────────────────────────────
    print("Fetching species...", flush=True)
    for sp in ["aasimar", "dragonborn", "dwarf", "elf", "gnome", "goliath", "halfling", "human", "orc", "tiefling"]:
        try:
            shtml = fetch(f"/species/{sp}")
            tru, ten, sdesc = parse_generic_card_desc(shtml)
            paras = [p.strip() for p in sdesc.split("\n\n") if len(p.strip()) > 30]
            short_desc = "\n\n".join(paras[:2]) if paras else sdesc[:800]
            result["species"][sp] = {
                "name_ru": tru,
                "name_en": ten or sp.title(),
                "description": short_desc[:1200],
                "url": f"{BASE}/species/{sp}",
            }
        except Exception as e:
            print(f"  species {sp} err: {e}", flush=True)
    save()
    print(f"  done species: {len(result['species'])}/10", flush=True)

    # ── 4. BACKGROUNDS (16) ───────────────────────────────────────────────────
    print("Fetching backgrounds...", flush=True)
    bg_items = extract_html_list_items(fetch("/backgrounds/"))
    bg_by_en = {norm_key(r["title_en"]): r for r in bg_items if r.get("title_en")}
    for slug in loader.list_slugs("backgrounds"):
        doc = loader.get_background(slug)
        en = str(getattr(doc, "name", slug))
        hit = bg_by_en.get(norm_key(slug)) or bg_by_en.get(norm_key(en))
        if not hit:
            continue
        ch = fetch(hit["link"])
        tru, ten, desc = parse_generic_card_desc(ch)
        result["backgrounds"][slug] = {
            "name_ru": hit["title"] or tru,
            "name_en": hit["title_en"] or ten or en,
            "description": desc[:1500],
            "url": BASE + hit["link"],
        }
    save()
    print(f"  done backgrounds: {len(result['backgrounds'])}/16", flush=True)

    # ── 5. FEATS (49) ─────────────────────────────────────────────────────────
    print("Fetching feats...", flush=True)
    feat_items = extract_embedded_json_items(fetch("/feats/"))
    feat_by_en = {norm_key(r.get("title_en", "")): r for r in feat_items if r.get("title_en")}
    for slug in loader.list_slugs("feats"):
        if result["feats"].get(slug, {}).get("description"):
            continue
        doc = loader.get_feat(slug)
        en = str(getattr(doc, "name", slug))
        hit = feat_by_en.get(norm_key(slug)) or feat_by_en.get(norm_key(en))
        if not hit:
            continue
        ch = fetch(hit["link"])
        tru, ten, desc = parse_generic_card_desc(ch)
        result["feats"][slug] = {
            "name_ru": html_lib.unescape(str(hit.get("title") or tru)).strip(),
            "name_en": html_lib.unescape(str(hit.get("title_en") or ten or en)).strip(),
            "description": desc[:1500],
            "url": BASE + hit["link"],
        }
    save()
    print(f"  done feats: {len(result['feats'])}/49", flush=True)

    # ── 6. ITEMS / EQUIPMENT (546) ────────────────────────────────────────────
    print("Fetching equipment + items indexes...", flush=True)
    eq_items = extract_html_list_items(fetch("/equipment/"))
    mg_items = extract_embedded_json_items(fetch("/items/"))
    item_by_en = {}
    for r in eq_items + mg_items:
        k = norm_key(r.get("title_en", ""))
        if k and k not in item_by_en:
            item_by_en[k] = r
    for slug in loader.list_slugs("items"):
        doc = loader.get_item(slug)
        en = str(getattr(doc, "name", slug))
        hit = item_by_en.get(norm_key(slug)) or item_by_en.get(norm_key(en))
        if hit:
            result["items"][slug] = {
                "name_ru": html_lib.unescape(str(hit.get("title") or "")).strip(),
                "name_en": html_lib.unescape(str(hit.get("title_en") or en)).strip(),
                "url": BASE + str(hit.get("link") or ""),
            }
    save()
    print(f"  done items: {len(result['items'])}/546", flush=True)

    # ── 7. MONSTERS (341) ─────────────────────────────────────────────────────
    print("Fetching bestiary index...", flush=True)
    mon_items = extract_embedded_json_items(fetch("/bestiary/"))
    mon_by_en = {norm_key(r.get("title_en", "")): r for r in mon_items if r.get("title_en")}
    for slug in loader.list_slugs("monsters"):
        doc = loader.get_monster(slug)
        en = str(getattr(doc, "name", slug))
        hit = mon_by_en.get(norm_key(slug)) or mon_by_en.get(norm_key(en))
        if hit:
            result["monsters"][slug] = {
                "name_ru": html_lib.unescape(str(hit.get("title") or "")).strip(),
                "name_en": html_lib.unescape(str(hit.get("title_en") or en)).strip(),
                "url": BASE + str(hit.get("link") or ""),
            }
    save()
    print(f"  done monsters: {len(result['monsters'])}/341", flush=True)
    print(f"ALL DONE! Saved {out_path} ({out_path.stat().st_size} bytes)", flush=True)


if __name__ == "__main__":
    main()
