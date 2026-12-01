import base64
import io
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contact_wrangler import core, pipeline, vcard  # noqa: E402


def jpeg(size=(40, 40), color=(200, 80, 30)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


SMALL = jpeg()
BIG = jpeg((1600, 1600), (20, 120, 200))


def fold(b64: str) -> str:
    return "\n ".join(b64[i:i + 74] for i in range(0, len(b64), 74))


ICLOUD = f"""BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.1//EN
N:Whitfield;Dana;;;
FN:Dana Whitfield
ORG:Brightline Studio;
item1.TEL;type=CELL;type=VOICE;type=pref:(201) 555-0123
item1.X-ABLabel:mobile
EMAIL;type=INTERNET;type=WORK:dana@brightline.co
PHOTO;ENCODING=b;TYPE=JPEG:{fold(SMALL)}
REV:2025-06-01T10:00:00Z
UID:AAA-111
END:VCARD
BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.1//EN
N:Chen;Mike;;;
FN:Mike Chen
TEL;type=HOME:415 555 1234
UID:BBB-222
END:VCARD
BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.1//EN
N:SHAH;PRIYA;;;
FN:PRIYA SHAH
EMAIL;type=INTERNET:Priya@Brightline.co
TEL:2125550188
NOTE:Old coworker from Acme\\, met 2019
UID:CCC-333
END:VCARD
BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.1//EN
N:;;;;
FN:
ORG:Ace Plumbing;
TEL:6502530000
UID:DDD-444
END:VCARD
BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.1//EN
N:;Empty;;;
FN:Empty Person
UID:EEE-555
END:VCARD
BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.1//EN
N:Okafor;Ann;;;
FN:Ann Okafor
TEL;type=HOME:(415) 867-5309
UID:GGG-777
END:VCARD
BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.1//EN
X-ADDRESSBOOKSERVER-KIND:group
N:Soccer
FN:Soccer
X-ADDRESSBOOKSERVER-MEMBER:urn:uuid:BBB-222
UID:GROUP-1
END:VCARD
"""

GOOGLE = f"""BEGIN:VCARD
VERSION:3.0
FN:Dana Whitfield
N:Whitfield;Dana;;;
EMAIL;TYPE=INTERNET:dana@brightline.co
TEL;TYPE=CELL:+1 201-555-9921
TITLE:Design Director
PHOTO:https://example.invalid/photo/dana.jpg
CATEGORIES:myContacts,Work
END:VCARD
BEGIN:VCARD
VERSION:3.0
FN:Michael Chen
N:Chen;Michael;;;
TEL;TYPE=CELL:+14155551234
EMAIL;TYPE=INTERNET:mike@chenelectric.com
PHOTO;ENCODING=b;TYPE=JPEG:{fold(BIG)}
CATEGORIES:myContacts
END:VCARD
BEGIN:VCARD
VERSION:3.0
FN:Ben Okafor
N:Okafor;Ben;;;
TEL;TYPE=HOME:415-867-5309
CATEGORIES:myContacts
END:VCARD
BEGIN:VCARD
VERSION:3.0
FN:5550198844
TEL:5550198844
CATEGORIES:myContacts
END:VCARD
"""

V21 = """BEGIN:VCARD
VERSION:2.1
N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:M=C3=BCller;J=C3=BCrgen;;;
FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:J=C3=BCrgen M=C3=BCller
TEL;CELL;PREF:+49 30 901820
END:VCARD
"""


def run(tmp_path, *texts, **kw):
    files = []
    for i, t in enumerate(texts):
        f = tmp_path / f"in{i}.vcf"
        f.write_bytes(t.replace("\n", "\r\n").encode("utf-8"))
        files.append(str(f))
    out = tmp_path / "out"
    summary = pipeline.run(files, str(out), core.Options(), download_photos=False, progress=lambda m: None, **kw)
    cards = vcard.parse((out / "contacts-clean.vcf").read_bytes())
    return summary, {core.display_name(c): c for c in cards}, out


def test_parse_basics():
    cards = vcard.parse(ICLOUD)
    assert len(cards) == 7
    dana = cards[0]
    tel = dana.first("TEL")
    assert tel.label() == "mobile"
    assert "PREF" in tel.types
    data, url = vcard.binary_value(dana.first("PHOTO"))
    assert data[:3] == b"\xff\xd8\xff" and url is None


def test_quoted_printable_v21():
    c = vcard.parse(V21)[0]
    assert c.text("FN") == "Jürgen Müller"
    assert "CELL" in c.first("TEL").types


def test_sources_detected(tmp_path):
    s, _, _ = run(tmp_path, ICLOUD, GOOGLE)
    assert s["by_source"] == {"iCloud": 6, "Google": 4}


def test_cross_account_merge_and_conflicting_phone(tmp_path):
    s, cards, _ = run(tmp_path, ICLOUD, GOOGLE)
    dana = cards["Dana Whitfield"]
    phones = sorted(vcard.unescape(p.value) for p in dana.get("TEL"))
    # both numbers kept: the iCloud one and the newer Google one
    assert phones == ["+1 201-555-0123", "+1 201-555-9921"]
    assert dana.text("TITLE") == "Design Director"
    assert dana.text("ORG").startswith("Brightline")
    assert len(dana.get("EMAIL")) == 1
    assert dana.first("TEL").label() == "mobile"           # iCloud custom label survives
    assert "Work" in dana.text("CATEGORIES") and "myContacts" not in dana.text("CATEGORIES")


def test_nickname_merges_when_phone_matches_and_best_name_wins(tmp_path):
    _, cards, _ = run(tmp_path, ICLOUD, GOOGLE)
    assert "Mike Chen" not in cards and "Michael Chen" in cards
    mike = cards["Michael Chen"]
    assert len(mike.get("TEL")) == 1
    assert "Soccer" in mike.text("CATEGORIES")            # iCloud group became a label
    data, _ = vcard.binary_value(mike.first("PHOTO"))
    assert len(data) <= 200_000                           # big photo shrunk for iCloud


def test_shared_landline_different_names_not_merged(tmp_path):
    s, cards, _ = run(tmp_path, ICLOUD, GOOGLE)
    assert "Ann Okafor" in cards and "Ben Okafor" in cards
    assert s["possible"] >= 1


def test_fixes_and_defects(tmp_path):
    s, cards, out = run(tmp_path, ICLOUD, GOOGLE)
    assert "Priya Shah" in cards                           # ALL CAPS fixed
    assert cards["Priya Shah"].text("NOTE") == "Old coworker from Acme, met 2019"
    assert "Ace Plumbing" in cards                         # nameless -> company name
    assert "Empty Person" not in cards                     # set aside
    assert (out / "set-aside-empty.vcf").exists()
    report = (out / "report.html").read_text(encoding="utf-8")
    assert "phone number looks wrong" in report and "5550198844" in report


def test_linked_photo_dropped_when_not_downloading(tmp_path):
    _, cards, _ = run(tmp_path, ICLOUD, GOOGLE)
    # Dana had an embedded iCloud photo AND a Google link: the embedded one is kept
    data, url = vcard.binary_value(cards["Dana Whitfield"].first("PHOTO"))
    assert data and not url


def test_round_trip_is_stable(tmp_path):
    _, cards, out = run(tmp_path, ICLOUD, GOOGLE)
    again = vcard.parse((out / "contacts-clean.vcf").read_bytes())
    assert len(again) == len(cards)
    text = (out / "contacts-clean.vcf").read_bytes().decode("utf-8")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


def test_scale_1500_contacts(tmp_path):
    many = "".join(
        f"BEGIN:VCARD\nVERSION:3.0\nFN:Person {i}\nN:{i};Person;;;\nTEL:+1 212 555 {i % 10000:04d}\nEND:VCARD\n" for i in range(1500))
    s, cards, _ = run(tmp_path, many, many)
    assert s["input_total"] == 3000 and s["output_total"] == 1500


def test_stray_blank_lines_do_not_break_photos():
    text = ICLOUD.replace("\n", "\r\r\n")   # what a double line-ending conversion produces
    data, _ = vcard.binary_value(vcard.parse(text)[0].first("PHOTO"))
    assert data and data[:3] == b"\xff\xd8\xff"
