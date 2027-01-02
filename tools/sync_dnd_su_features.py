#!/usr/bin/env python3
"""Sync all class features, Warlock Eldritch Invocations, Sorcerer Metamagic,
Divine/Primal Orders, species traits, and remaining items from next.dnd.su
into solo/data/dnd_su_ru.json.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solo.nat20_wizard import _frame
from tools.sync_dnd_su import fetch, strip_html, norm_key, extract_embedded_json_items, extract_html_list_items


def clean_desc(s: str) -> str:
    s = str(s or "").replace("\r", "")
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


def main():
    p = Path("solo/data/dnd_su_ru.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    data.setdefault("features", {})

    loader, _, _ = _frame()
    nat_features = {s: loader.get_feature(s) for s in loader.list_slugs("features")}
    feat_by_norm = {}
    for s, doc in nat_features.items():
        feat_by_norm[norm_key(s)] = s
        en = str(getattr(doc, "name", "") or "")
        if en:
            feat_by_norm[norm_key(en)] = s

    # Collect (name_ru, name_en, desc, url, slug_hint) from all 12 class pages + 10 species pages
    extracted = []

    print("Scanning 12 class pages on next.dnd.su...", flush=True)
    for cslug in loader.list_slugs("classes"):
        url = f"https://next.dnd.su/class/{cslug}"
        chtml = fetch(f"/class/{cslug}")

        # 1) Warlock Eldritch Invocations
        for m in re.finditer(
            r'<div[^>]*class="class__warlock__invocation"[^>]*>(.*?)</div>',
            chtml,
            re.S,
        ):
            blk = m.group(1)
            mh = re.search(r'<h4[^>]*title="([^"]+)"[^>]*id=[\'"](?:invocation\.)?([^\'"]+)[\'"][^>]*>(.*?)</h4>', blk, re.S)
            if not mh:
                mh = re.search(r'<h4[^>]*title="([^"]+)"[^>]*>(.*?)</h4>', blk, re.S)
                if not mh:
                    continue
                en_t, slug_h, ru_t = mh.group(1), norm_key(mh.group(1)), strip_html(mh.group(2))
            else:
                en_t, slug_h, ru_t = mh.group(1), mh.group(2), strip_html(mh.group(3))
            body = clean_desc(strip_html(blk[mh.end():]))
            extracted.append((ru_t, html_lib.unescape(en_t).strip(), body, f"{url}#{slug_h}", slug_h))

        # 2) Class feature blocks: <div class="class__feature" ...> or <h3>/<h4> with title="English Name"
        for m in re.finditer(
            r'<div[^>]*class="[^"]*class__(?:subclass__)?feature[^"]*"[^>]*>(.*?)(?=<div[^>]*class="[^"]*class__(?:subclass__)?feature|<div[^>]*class="class__subclass__holder"|</section>|$)',
            chtml,
            re.S,
        ):
            blk = m.group(1)
            mh = re.search(r'<h[345][^>]*title="([^"]+)"[^>]*>(.*?)</h[345]>', blk, re.S)
            if not mh:
                # also check data-title on wrapper or <strong>Name [En]</strong>
                mh = re.search(r'<h[345][^>]*>(.*?)</h[345]>', blk, re.S)
                if not mh:
                    continue
                raw_h = strip_html(mh.group(1))
                mb = re.match(r"^(.*?)\s*\[([^\]]+)\]", raw_h)
                if not mb:
                    continue
                ru_t, en_t = mb.group(1).strip(), mb.group(2).strip()
            else:
                en_t = html_lib.unescape(mh.group(1)).strip()
                ru_t = strip_html(mh.group(2))
            body = clean_desc(strip_html(blk[mh.end():]))
            extracted.append((ru_t, en_t, body[:1800], url, norm_key(en_t)))

        # 3) Inline h4/h5 sub-options (e.g. Metamagic options, Divine Order, Primal Order, Maneuvers, etc.)
        for m in re.finditer(
            r'<h[45][^>]*title="([^"]+)"[^>]*>(.*?)</h[45]>(.*?)(?=<h[345]\b|<div[^>]*class="class__|$)',
            chtml,
            re.S,
        ):
            en_t = html_lib.unescape(m.group(1)).strip()
            ru_t = strip_html(m.group(2))
            body = clean_desc(strip_html(m.group(3)))
            if ru_t and en_t:
                extracted.append((ru_t, en_t, body[:1600], url, norm_key(en_t)))

        # 4) Bold sub-items like <p><strong>Защитник [Protector].</strong> ...</p> or <li><strong>...</strong>
        for m in re.finditer(
            r'<(?:p|li)[^>]*>\s*<strong>([^<]{2,80})</strong>(.*?)</(?:p|li)>',
            chtml,
            re.S,
        ):
            head = strip_html(m.group(1)).rstrip(".: ")
            rest = clean_desc(strip_html(m.group(2))).lstrip(".: ")
            mb = re.match(r"^(.*?)\s*\[([^\]]+)\]", head)
            if mb:
                ru_t, en_t = mb.group(1).strip(), mb.group(2).strip()
                extracted.append((ru_t, en_t, rest[:1200], url, norm_key(en_t)))

    print(f"  extracted {len(extracted)} raw class feature entries", flush=True)

    # Also scan 10 species pages for racial traits
    print("Scanning 10 species pages on next.dnd.su...", flush=True)
    for sp in ["aasimar", "dragonborn", "dwarf", "elf", "gnome", "goliath", "halfling", "human", "orc", "tiefling"]:
        url = f"https://next.dnd.su/species/{sp}"
        shtml = fetch(f"/species/{sp}")
        for m in re.finditer(
            r'<h[345][^>]*title="([^"]+)"[^>]*>(.*?)</h[345]>(.*?)(?=<h[345]\b|</div>|$)',
            shtml,
            re.S,
        ):
            en_t = html_lib.unescape(m.group(1)).strip()
            ru_t = strip_html(m.group(2))
            body = clean_desc(strip_html(m.group(3)))
            extracted.append((ru_t, en_t, body[:1200], url, norm_key(en_t)))
        for m in re.finditer(
            r'<(?:p|li)[^>]*>\s*<strong>([^<]{2,80})</strong>(.*?)</(?:p|li)>',
            shtml,
            re.S,
        ):
            head = strip_html(m.group(1)).rstrip(".: ")
            rest = clean_desc(strip_html(m.group(2))).lstrip(".: ")
            mb = re.match(r"^(.*?)\s*\[([^\]]+)\]", head)
            if mb:
                extracted.append((mb.group(1).strip(), mb.group(2).strip(), rest[:1200], url, norm_key(mb.group(2))))

    # Match extracted entries to nat20 features
    matched = 0
    for ru_t, en_t, body, url, slug_h in extracted:
        if not ru_t:
            continue
        cands = [norm_key(slug_h), norm_key(en_t)]
        # Also handle "Divine Order: Protector" <-> "Protector" etc.
        hit = None
        for c in cands:
            if not c:
                continue
            hit = feat_by_norm.get(c)
            if hit:
                break
        if not hit:
            # suffix match for "divine-order-protector" / "primal-order-magician" / "metamagic-careful-spell"
            ne = norm_key(en_t)
            if len(ne) >= 5:
                for ns in nat_features:
                    if ns.endswith("-" + ne) or ne.endswith("-" + ns):
                        hit = ns
                        break
        if hit:
            prev = data["features"].get(hit) or {}
            # Prefer longer non-empty description
            best_desc = body if len(body) >= len(prev.get("description", "")) else prev.get("description", "")
            data["features"][hit] = {
                "name_ru": ru_t,
                "name_en": en_t or str(getattr(nat_features[hit], "name", hit)),
                "description": best_desc,
                "url": url,
            }
            matched += 1

    # Also copy feats into features if a feature slug matches a feat (e.g. fighting styles / origin feats)
    for fslug, frow in (data.get("feats") or {}).items():
        if fslug in nat_features and fslug not in data["features"]:
            data["features"][fslug] = dict(frow)

    # Check coverage on Warlock invocations and Sorcerer metamagic specifically
    inv_slugs = [
        "agonizing-blast", "armor-of-shadows", "ascendant-step", "devils-sight",
        "devouring-blade", "eldritch-mind", "eldritch-smite", "eldritch-spear",
        "fiendish-vigor", "gaze-of-two-minds", "gift-of-the-depths", "gift-of-the-protectors",
        "investment-of-the-chain-master", "lessons-of-the-first-ones", "lifedrinker",
        "mask-of-many-faces", "master-of-myriad-forms", "misty-visions", "one-with-shadows",
        "otherworldly-leap", "pact-of-the-blade", "pact-of-the-chain", "pact-of-the-tome",
        "repelling-blast", "thirsting-blade", "visions-of-distant-realms",
        "whispers-of-the-grave", "witch-sight",
    ]
    inv_ok = [s for s in inv_slugs if data["features"].get(s, {}).get("description")]
    inv_miss = [s for s in inv_slugs if s not in inv_ok]
    print(f"Total features in dnd_su_ru.json: {len(data['features'])}/{len(nat_features)}")
    print(f"Warlock invocations with desc: {len(inv_ok)}/{len(inv_slugs)}, missing: {inv_miss}")

    # Check Sorcerer metamagic
    mm_slugs = [s for s in nat_features if s.endswith("-spell")]
    mm_ok = [s for s in mm_slugs if data["features"].get(s, {}).get("description")]
    print(f"Metamagic with desc: {len(mm_ok)}/{len(mm_slugs)}, missing: {[s for s in mm_slugs if s not in mm_ok]}")

    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {p} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
