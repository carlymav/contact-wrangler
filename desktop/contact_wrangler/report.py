"""The HTML report: what was merged, what was fixed, what needs a look."""
from __future__ import annotations

import html
from datetime import datetime

from .core import display_name
from .photos import thumbnail_data_uri
from .vcard import Card, unescape

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#111418);--ink:light-dark(#15171a,#eceef1);--mute:light-dark(#5f6670,#a2a9b3);
--line:light-dark(#e3e5e9,#2b3038);--card:light-dark(#f7f7f9,#1a1e24);--acc:#e8641c;--ok:#1f9d55;--warn:#c2410c}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px max(4vw,16px) 60px}
h1{font-size:34px;line-height:1.1;margin:0 0 4px;letter-spacing:-.02em}
h2{font-size:22px;margin:36px 0 10px;letter-spacing:-.01em}
.sub{color:var(--mute);margin:0 0 20px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:18px 0}
.stat{background:var(--card);border-radius:12px;padding:12px 14px}
.stat b{display:block;font-size:28px;line-height:1.1;font-variant-numeric:tabular-nums}
.stat span{color:var(--mute);font-size:13px}
.steps{background:var(--card);border-radius:12px;padding:14px 18px}
.steps li{margin:6px 0}
input[type=search]{width:100%;max-width:420px;font:inherit;font-size:16px;padding:9px 12px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--ink);margin:6px 0 4px}
.grp{border:1px solid var(--line);border-radius:12px;padding:12px;margin:10px 0}
.why{font-size:13px;color:var(--mute);margin:0 0 8px}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px}
.c{display:flex;gap:10px;background:var(--card);border-radius:10px;padding:10px}
.c.res{outline:2px solid var(--ok)}
.av{flex:none;width:44px;height:44px;border-radius:50%;background:var(--line);object-fit:cover;display:grid;place-items:center;font-weight:600;color:var(--mute)}
.c div{font-size:13px;color:var(--mute);overflow-wrap:anywhere}
.c b{display:block;color:var(--ink);font-size:15px}
.tag{display:inline-block;font-size:11px;font-weight:700;border-radius:5px;padding:0 6px;margin-right:4px;color:#fff;background:#6b7280}
.tag.icloud{background:#2f8cff}.tag.google{background:#ea4335}.tag.merged{background:var(--ok)}
ul.p{margin:4px 0 0;padding-left:18px;font-size:13px}
ul.p li.bad{color:var(--warn)}
details{margin:8px 0}
summary{cursor:pointer;font-weight:600}
.small{font-size:13px;color:var(--mute)}
"""

JS = """
const q=document.getElementById('q');
q&&q.addEventListener('input',()=>{const v=q.value.toLowerCase();
document.querySelectorAll('[data-s]').forEach(e=>{e.hidden=v&&!e.dataset.s.includes(v)})});
"""


def _e(s: str) -> str:
    return html.escape(s or "", quote=True)


def _src_tag(src: str) -> str:
    cls = src.lower() if src.lower() in ("icloud", "google", "merged") else ""
    return f'<span class="tag {cls}">{_e(src)}</span>'


def _card_html(card: Card, src: str, result: bool = False, notes=None) -> str:
    name = display_name(card)
    thumb = thumbnail_data_uri(card)
    av = f'<img class="av" src="{thumb}" alt="">' if thumb else f'<span class="av">{_e(name[:1].upper())}</span>'
    lines = []
    org = card.text("ORG").replace(";", " ").strip()
    if org:
        lines.append(_e(org))
    for p in card.get("TEL"):
        lines.append(_e(unescape(p.value)))
    for p in card.get("EMAIL"):
        lines.append(_e(unescape(p.value)))
    cats = card.text("CATEGORIES")
    if cats:
        lines.append("Labels: " + _e(cats))
    body = "<br>".join(lines)
    extra = ""
    if notes:
        fixes, problems = notes
        items = [f"<li>{_e(f)}</li>" for f in fixes] + [f'<li class="bad">{_e(p)}</li>' for p in problems]
        if items:
            extra = f'<ul class="p">{"".join(items)}</ul>'
    return (f'<div class="c{" res" if result else ""}">{av}<div>{_src_tag(src)}<b>{_e(name)}</b>{body}{extra}</div></div>')


def _search_text(*cards: Card) -> str:
    bits = []
    for c in cards:
        bits.append(display_name(c))
        bits += [unescape(p.value) for p in c.get("TEL") + c.get("EMAIL")]
    return _e(" ".join(bits).lower())


def build(summary: dict, merges, possible, attention, removed, outputs: list[str]) -> str:
    s = summary
    stats = [
        (s["input_total"], "contacts read"),
        (s["output_total"], "contacts in your clean file"),
        (s["merged_groups"], "duplicates merged"),
        (s["fixes"], "automatic fixes"),
        (len(attention), "need a look"),
        (s["photos"]["photos"], "with photos"),
    ]
    by_src = ", ".join(f"{n} from {src}" for src, n in s["by_source"].items())
    out = [f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>Contact Wrangler report</title><style>{CSS}</style><main>",
           f"<h1>Contact cleanup report</h1><p class=sub>{_e(datetime.now().strftime('%d %b %Y, %H:%M'))} · {_e(by_src)}</p>",
           '<div class="stats">' + "".join(f'<div class="stat"><b>{n}</b><span>{_e(t)}</span></div>' for n, t in stats) + "</div>"]

    ph = s["photos"]
    def were(n):
        return f"{n} was" if n == 1 else f"{n} were"
    photo_note = f"{ph['photos']} contact{'' if ph['photos'] == 1 else 's'} with a photo"
    if ph["downloaded"]:
        photo_note += f"; {were(ph['downloaded'])} downloaded from Google links"
    if ph["download_failed"]:
        photo_note += f"; {ph['download_failed']} linked photo{'' if ph['download_failed'] == 1 else 's'} couldn’t be downloaded"
    if ph["shrunk"]:
        photo_note += f"; {were(ph['shrunk'])} made smaller so iCloud accepts them"
    out.append(f"<p class=small>{_e(photo_note)}. Files written: {_e(', '.join(outputs))}.</p>")

    out.append("""<h2>Next steps</h2><ol class="steps">
<li>Skim the sections below. Nothing has been changed in iCloud or Google yet.</li>
<li>Choose <b>one home</b> for your contacts (Google is usually best if you use Gmail).</li>
<li>In that account, delete the old contacts first, otherwise importing doubles everything up. Google keeps deleted contacts in Trash for 30 days and has <i>Undo changes</i>.</li>
<li>Import the clean file: <b>Google</b>: contacts.google.com → Import. <b>iCloud</b>: icloud.com/contacts → + → Import Contact.</li>
<li>Your original export files are your backup. Keep them.</li></ol>""")

    out.append('<input type="search" id="q" placeholder="Find a name, number or email in this report">')

    out.append(f"<h2>Merged duplicates ({len(merges)})</h2><p class=sub>Each group became one contact (green outline).</p>")
    if len(merges) > 60:
        out.append(f"<details><summary>Show all {len(merges)} merged groups</summary>")
    for result, members, why, notes in merges:
        out.append(f'<div class="grp" data-s="{_search_text(result, *[m.card for m in members])}">'
                   f'<p class="why">{_e("; ".join(why))}</p><div class="row">'
                   + "".join(_card_html(m.card, m.source) for m in members)
                   + _card_html(result, "merged", True, notes) + "</div></div>")
    if len(merges) > 60:
        out.append("</details>")

    out.append(f"<h2>Possible duplicates, not merged ({len(possible)})</h2><p class=sub>These looked alike but the rules weren’t sure. "
               "They’re kept as separate contacts. If they are the same person, merge them after importing (Google Contacts → Merge &amp; fix).</p>")
    for a, b, why in possible:
        out.append(f'<div class="grp" data-s="{_search_text(a, b)}"><p class="why">{_e(why)}</p><div class="row">'
                   + _card_html(a, "clean") + _card_html(b, "clean") + "</div></div>")

    out.append(f"<h2>Needs a look ({len(attention)})</h2><p class=sub>Kept in your clean file, but something seems off.</p><div class='row'>")
    for card, problems in attention:
        out.append(f'<div data-s="{_search_text(card)}">' + _card_html(card, "clean", notes=([], problems)) + "</div>")
    out.append("</div>")

    if removed:
        out.append(f"<h2>Set aside: empty contacts ({len(removed)})</h2><p class=sub>No phone, email or address. They’re in "
                   "<b>set-aside-empty.vcf</b> instead of your clean file, in case you want any back.</p><div class='row'>")
        for card in removed:
            out.append(f'<div data-s="{_search_text(card)}">' + _card_html(card, "empty") + "</div>")
        out.append("</div>")

    out.append(f"</main><script>{JS}</script></html>")
    return "".join(out)
