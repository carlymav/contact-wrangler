"""Run the whole cleanup: read files -> match -> merge -> photos -> tidy -> write."""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import core, photos, report, vcard
from .vcard import unescape

GOOGLE_MAX_CONTACTS = 2500        # Google allows 3,000 per import; leave headroom
GOOGLE_MAX_BYTES = 18_000_000     # Google's import limit is 20 MB


def detect_source(text: str, filename: str) -> str:
    head = text[:200_000]
    if re.search(r"PRODID:[^\r\n]*(apple|icloud|mac os)", head, re.I) or "X-ABUID" in head or "X-ADDRESSBOOKSERVER" in head:
        return "iCloud"
    if re.search(r"PRODID:[^\r\n]*google", head, re.I) or re.search(r"CATEGORIES:[^\r\n]*myContacts", head):
        return "Google"
    return Path(filename).stem


def collect_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(x for x in p.rglob("*") if x.suffix.lower() in (".vcf", ".vcard"))
        elif p.suffix.lower() in (".vcf", ".vcard"):
            files.append(p)
    return files


def run(paths: list[str], out_dir: str, opts: core.Options | None = None,
        download_photos: bool = True, progress=print) -> dict:
    opts = opts or core.Options()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 1. read
    cards: list[vcard.Card] = []
    by_source: dict[str, int] = {}
    for f in collect_files(paths):
        data = f.read_bytes()
        text = vcard._decode_bytes(data)
        src = detect_source(text, f.name)
        got = vcard.parse(text, src)
        progress(f"Read {len(got)} cards from {f.name} ({src})")
        cards += got
    if not cards:
        raise ValueError("No contacts found. Choose the .vcf files you exported from iCloud and Google.")

    # iCloud groups -> labels
    memberships: dict[str, set[str]] = {}
    people = []
    for c in cards:
        if core.is_group_card(c):
            gname = c.text("FN") or c.text("N").replace(";", " ").strip()
            for m in c.get("X-ADDRESSBOOKSERVER-MEMBER") + c.get("MEMBER"):
                uid = unescape(m.value).lower().replace("urn:uuid:", "").strip()
                memberships.setdefault(uid, set()).add(gname)
        else:
            people.append(c)
            by_source[c.source] = by_source.get(c.source, 0) + 1

    # 2. match
    records = [core.make_record(c, i, opts) for i, c in enumerate(people)]
    progress(f"Comparing {len(records)} contacts…")
    groups, reasons, possible = core.find_groups(records, opts)

    # 3. merge
    results: list[vcard.Card] = []
    rid_to_out: dict[int, int] = {}
    group_members: list[list[core.Record]] = []
    group_why: list[list[str]] = []
    for g in groups:
        members = [records[i] for i in g]
        results.append(core.merge_group(members, opts, memberships))
        for i in g:
            rid_to_out[i] = len(results) - 1
        group_members.append(members)
        group_why.append(sorted({w for (a, b), w in reasons.items() if a in g}))

    # 4. photos
    progress("Processing photos…")
    photo_stats = photos.process(results, download_photos, progress)

    # 5. tidy
    notes, attention, keep, removed = [], [], [], []
    fix_count = 0
    for card in results:
        fixes, problems = core.tidy(card, opts)
        fix_count += len(fixes)
        notes.append((fixes, problems))
        if opts.separate_empty and core.is_empty(card):
            removed.append(card)
            continue
        keep.append(card)
        if problems:
            attention.append((card, problems))

    keep.sort(key=lambda c: core.display_name(c).lower())

    # 6. write
    outputs = []
    main = out / "contacts-clean.vcf"
    text = vcard.write(keep)
    main.write_text(text, encoding="utf-8", newline="")
    outputs.append(main.name)
    if len(keep) > GOOGLE_MAX_CONTACTS or len(text.encode()) > GOOGLE_MAX_BYTES:
        parts, cur, size = [], [], 0
        for c in keep:
            s = len(vcard.write([c]).encode())
            if cur and (len(cur) >= GOOGLE_MAX_CONTACTS or size + s > GOOGLE_MAX_BYTES):
                parts.append(cur)
                cur, size = [], 0
            cur.append(c)
            size += s
        parts.append(cur)
        for i, part in enumerate(parts, 1):
            name = f"contacts-clean-google-part{i}-of-{len(parts)}.vcf"
            (out / name).write_text(vcard.write(part), encoding="utf-8", newline="")
            outputs.append(name)
    if removed:
        (out / "set-aside-empty.vcf").write_text(vcard.write(removed), encoding="utf-8", newline="")
        outputs.append("set-aside-empty.vcf")

    merges = []
    for idx, members in enumerate(group_members):
        if len(members) > 1:
            merges.append((results[idx], members, group_why[idx], notes[idx]))
    seen_pairs = set()
    poss_cards = []
    for a, b, why in possible:
        oa, ob = rid_to_out[a], rid_to_out[b]
        key = (min(oa, ob), max(oa, ob))
        if oa == ob or key in seen_pairs:
            continue
        seen_pairs.add(key)
        poss_cards.append((results[oa], results[ob], why))

    summary = {
        "input_total": len(people), "by_source": by_source, "output_total": len(keep),
        "merged_groups": len(merges), "duplicates_removed": len(people) - len(results),
        "fixes": fix_count, "attention": len(attention), "set_aside": len(removed),
        "possible": len(poss_cards), "photos": photo_stats, "outputs": outputs,
        "groups_converted": len({g for s in memberships.values() for g in s}),
    }
    progress("Writing report…")
    html = report.build(summary, merges, poss_cards, attention, removed, outputs)
    (out / "report.html").write_text(html, encoding="utf-8")
    summary["report"] = str(out / "report.html")
    progress(f"Done: {len(people)} contacts → {len(keep)} clean contacts. "
             f"{summary['duplicates_removed']} duplicates merged, {fix_count} fixes, {len(attention)} need a look.")
    return summary


def open_path(path: str):
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        import webbrowser
        webbrowser.open(Path(path).resolve().as_uri())
