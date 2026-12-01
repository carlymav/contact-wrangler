"""Matching duplicate contacts and merging them into one.

Rules (applied across every input file, so iCloud and Google copies meet):
  1. Same email address                       -> same person
  2. Same phone number and compatible names   -> same person
     (same number but clearly different names, e.g. a shared home line -> "possible", not merged)
  3. Same full name (two words or more)       -> same person
  4. Nickname match (Mike/Michael + same last name) only merges when rule 1 or 2 also links them;
     otherwise it's listed as a possible duplicate for you to check.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from . import normalize as nz
from .vcard import Card, Prop, binary_value, components, escape, join_components, unescape

SINGLE = {"FN", "N", "ORG", "TITLE", "ROLE", "BDAY", "NICKNAME", "PHOTO", "GENDER", "X-PHONETIC-FIRST-NAME",
          "X-PHONETIC-LAST-NAME", "X-PHONETIC-ORG", "X-ABSHOWAS", "SORT-STRING", "ANNIVERSARY"}
DROP = {"VERSION", "PRODID", "REV", "UID", "X-ABUID", "X-IMAGETYPE", "X-IMAGEHASH", "X-SHARED-PHOTO-DISPLAY-PREF",
        "X-ADDRESSBOOKSERVER-KIND", "X-ADDRESSBOOKSERVER-MEMBER", "KIND", "MEMBER", "CLIENTPIDMAP"}
GOOGLE_INTERNAL_LABELS = {"mycontacts", "starred", "my contacts"}


@dataclass
class Options:
    region: str = "US"                 # default country for numbers without a +country code
    phone_style: str = "international"  # or "national"
    fix_case: bool = True
    merge_same_name: bool = True
    separate_empty: bool = True


@dataclass
class Record:
    card: Card
    rid: int
    name: str = ""
    given: str = ""
    family: str = ""
    org: str = ""
    phones: list[nz.Phone] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    rev: str = ""
    uid: str = ""

    @property
    def source(self) -> str:
        return self.card.source

    @property
    def name_key(self) -> str:
        return nz.name_key(self.name) if self.name and not nz.looks_like_phone(self.name) and "@" not in self.name else ""

    def info_count(self) -> int:
        return len([p for p in self.card.props if p.name not in DROP])


def make_record(card: Card, rid: int, opts: Options) -> Record:
    r = Record(card, rid)
    n = card.first("N")
    if n:
        fam, giv, add, pre, suf = components(n.value, 5)
        r.given, r.family = " ".join(x for x in (giv, add) if x), fam
    r.name = card.text("FN") or " ".join(x for x in (r.given, r.family) if x)
    org = card.first("ORG")
    r.org = components(org.value, 2)[0] if org else ""
    r.phones = [nz.Phone(unescape(p.value), opts.region, opts.phone_style) for p in card.get("TEL") if p.value.strip()]
    r.emails = [nz.email_key(unescape(p.value)) for p in card.get("EMAIL") if p.value.strip()]
    r.rev = card.text("REV")
    r.uid = card.text("UID").lower().replace("urn:uuid:", "")
    return r


def is_group_card(card: Card) -> bool:
    kind = (card.text("X-ADDRESSBOOKSERVER-KIND") or card.text("KIND")).lower()
    return kind == "group"


# ---------------------------------------------------------------- matching

class DSU:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        self.p[max(ra, rb)] = min(ra, rb)
        return True


def names_compatible(a: Record, b: Record) -> bool:
    ka, kb = a.name_key, b.name_key
    if not ka or not kb or ka == kb:
        return True
    if ka in kb.split(" ") or kb in ka.split(" ") or kb.startswith(ka + " ") or ka.startswith(kb + " "):
        return True
    if a.family and b.family and nz.fold(a.family) == nz.fold(b.family):
        fa, fb = nz.first_name_key(a.given), nz.first_name_key(b.given)
        if not fa or not fb or fa == fb or fa[:1] == fb[:1] and (len(fa) == 1 or len(fb) == 1):
            return True
    return False


def find_groups(records: list[Record], opts: Options):
    dsu = DSU(len(records))
    reasons: dict[tuple[int, int], str] = {}
    possible: list[tuple[int, int, str]] = []

    def link(a: int, b: int, why: str):
        if dsu.union(a, b):
            reasons[(min(a, b), max(a, b))] = why

    def index(keyfunc):
        idx: dict[str, list[int]] = {}
        for r in records:
            for k in keyfunc(r):
                if k:
                    idx.setdefault(k, [])
                    if r.rid not in idx[k]:
                        idx[k].append(r.rid)
        return idx

    # 1. email
    for email, ids in index(lambda r: r.emails).items():
        if len({records[i].name_key for i in ids if records[i].name_key}) > 4:
            continue  # a shared/role address used by many people
        for i in ids[1:]:
            link(ids[0], i, f"same email {email}")

    # 2. phone
    for key, ids in index(lambda r: [p.key for p in r.phones if p.valid or len(p.key) >= 10]).items():
        if len({records[i].name_key for i in ids if records[i].name_key}) > 4:
            continue  # office switchboard etc.
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                a, b = records[ids[x]], records[ids[y]]
                fmt = next((p.formatted for p in a.phones if p.key == key), key)
                if names_compatible(a, b):
                    link(a.rid, b.rid, f"same phone {fmt}")
                else:
                    possible.append((a.rid, b.rid, f"share phone {fmt} but have different names"))

    # 3. exact full name
    if opts.merge_same_name:
        for key, ids in index(lambda r: [r.name_key]).items():
            multiword = len(key.split(" ")) >= 2
            for i in ids[1:]:
                a, b = records[ids[0]], records[i]
                if multiword or not (a.phones or a.emails) or not (b.phones or b.emails):
                    link(a.rid, b.rid, f"same name {a.name}")
                else:
                    possible.append((a.rid, b.rid, f"same single-word name “{a.name}”"))

    # 4. nickname + same last name (only suggested)
    nick = index(lambda r: [f"{nz.first_name_key(r.given)}|{nz.fold(r.family)}"] if r.given and r.family else [])
    for key, ids in nick.items():
        for i in ids[1:]:
            possible.append((ids[0], i, "similar names (nickname and same last name)"))

    groups: dict[int, list[int]] = {}
    for r in records:
        groups.setdefault(dsu.find(r.rid), []).append(r.rid)
    possible = [(a, b, why) for a, b, why in possible if dsu.find(a) != dsu.find(b)]
    return list(groups.values()), reasons, possible


# ---------------------------------------------------------------- merging

def _norm_value(p: Prop, opts: Options) -> str:
    if p.name == "TEL":
        return nz.Phone(unescape(p.value), opts.region, opts.phone_style).key
    if p.name == "EMAIL":
        return nz.email_key(unescape(p.value))
    if p.name == "URL":
        return re.sub(r"^https?://(www\.)?|/$", "", unescape(p.value).strip().lower())
    if p.name in ("ADR", "CATEGORIES"):
        return nz.fold(unescape(p.value))
    return re.sub(r"\s+", " ", unescape(p.value).strip().lower())


def _name_score(r: Record) -> tuple:
    if not r.name_key:
        return (0, 0, 0)
    n = r.card.first("N")
    filled = sum(1 for c in components(n.value, 5) if c) if n else 0
    return (1, len(r.name_key.split(" ")), filled + (0 if nz.bad_case(r.name) else 1))


def merge_group(members: list[Record], opts: Options, memberships: dict[str, set[str]]) -> Card:
    # most recently edited first (REV), then the most complete card
    ordered = sorted(members, key=lambda r: (r.rev, r.info_count()), reverse=True)
    best_name = max(ordered, key=_name_score)
    out: list[Prop] = []

    # name
    fn = best_name.card.first("FN")
    n = best_name.card.first("N")
    if n:
        out.append(Prop("N", {}, n.value))
    if fn and fn.value.strip():
        out.append(Prop("FN", {}, fn.value))
    elif best_name.name:
        out.append(Prop("FN", {}, escape(best_name.name)))

    # single-valued fields: first card (newest) that has it
    for name in sorted(SINGLE - {"FN", "N", "PHOTO"}):
        for r in ordered:
            p = r.card.first(name)
            if p and p.value.strip():
                out.append(Prop(p.name, dict(p.params), p.value, list(p.companions)))
                break

    # notes: keep every distinct note
    notes: list[str] = []
    for r in ordered:
        for p in r.card.get("NOTE"):
            t = unescape(p.value).strip()
            if t and not any(t in other for other in notes):
                notes = [o for o in notes if o not in t] + [t]
    if notes:
        out.append(Prop("NOTE", {}, escape("\n---\n".join(notes))))

    # photo: the biggest embedded image, else a link (downloaded later)
    best_photo, best_size, photo_url = None, -1, None
    for r in ordered:
        for p in r.card.get("PHOTO"):
            data, url = binary_value(p)
            if data and len(data) > best_size:
                best_photo, best_size = data, len(data)
            elif url and not photo_url:
                photo_url = url
    if best_photo:
        import base64
        out.append(Prop("PHOTO", {"ENCODING": ["b"], "TYPE": [_img_type(best_photo)]}, base64.b64encode(best_photo).decode()))
    elif photo_url:
        out.append(Prop("PHOTO", {"VALUE": ["uri"]}, photo_url))

    # everything else: combined, without duplicates
    seen: dict[tuple[str, str], Prop] = {}
    for r in ordered:
        for p in r.card.props:
            if p.name in DROP or p.name in SINGLE or p.name == "NOTE":
                continue
            if p.name == "CATEGORIES":
                continue
            if not unescape(p.value).strip():
                continue
            key = (p.name, _norm_value(p, opts))
            if key in seen:
                prev = seen[key]
                types = prev.params.setdefault("TYPE", [])
                for t in p.params.get("TYPE", []):
                    if t.upper() not in [x.upper() for x in types]:
                        types.append(t)
                if not prev.label() and p.label():
                    prev.companions = list(p.companions)
                continue
            np_ = Prop(p.name, {k: list(v) for k, v in p.params.items()}, p.value, list(p.companions))
            seen[key] = np_
            out.append(np_)

    # labels / groups -> CATEGORIES
    cats: list[str] = []
    for r in ordered:
        for p in r.card.get("CATEGORIES"):
            for c in [unescape(x).strip() for x in re.split(r"(?<!\\),", p.value)]:
                if c and c.lower() not in GOOGLE_INTERNAL_LABELS and c not in cats:
                    cats.append(c)
        for g in sorted(memberships.get(r.uid, ())):
            if g not in cats:
                cats.append(g)
    if cats:
        out.append(Prop("CATEGORIES", {}, ",".join(escape(c) for c in cats)))

    out.append(Prop("UID", {}, str(uuid.uuid4()).upper()))
    return Card(out, source="merged")


def _img_type(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if data[:4] == b"GIF8":
        return "GIF"
    return "JPEG"


# ---------------------------------------------------------------- tidying and defects

def tidy(card: Card, opts: Options) -> tuple[list[str], list[str]]:
    """Apply automatic fixes. Returns (fixes made, problems that need a person)."""
    fixes, problems = [], []
    seen_tel = set()
    for p in list(card.props):
        if p.name == "TEL":
            ph = nz.Phone(unescape(p.value), opts.region, opts.phone_style)
            if ph.key in seen_tel:
                card.props.remove(p)
                continue
            seen_tel.add(ph.key)
            if ph.valid:
                if ph.formatted != unescape(p.value).strip():
                    p.value = escape(ph.formatted)
                    fixes.append(f"formatted phone {ph.raw} → {ph.formatted}")
            else:
                problems.append(f"phone number looks wrong: {ph.raw}")
        elif p.name == "EMAIL":
            e = unescape(p.value).strip()
            if e != e.strip("<> ").lower() and nz.email_valid(e):
                p.value = escape(nz.email_key(e))
            if not nz.email_valid(e):
                problems.append(f"email looks wrong: {e}")

    fn = card.first("FN")
    name = unescape(fn.value).strip() if fn else ""
    org = card.first("ORG")
    org_name = components(org.value, 2)[0] if org else ""
    if opts.fix_case and name and nz.bad_case(name) and not nz.looks_like_phone(name) and "@" not in name:
        new = nz.smart_title(name)
        fn.value = escape(new)
        n = card.first("N")
        if n:
            n.value = join_components([nz.smart_title(c) if nz.bad_case(c) else c for c in components(n.value, 5)])
        fixes.append(f"fixed capitals: {name} → {new}")
        name = new
    if not name or nz.looks_like_phone(name) or "@" in name:
        if org_name:
            if fn:
                fn.value = escape(org_name)
            else:
                card.props.insert(0, Prop("FN", {}, escape(org_name)))
            if not card.first("X-ABSHOWAS"):
                card.props.append(Prop("X-ABSHOWAS", {}, "COMPANY"))
            fixes.append(f"no name: used company name “{org_name}”")
        else:
            problems.append("no name")
    has_contact = any(card.get(k) for k in ("TEL", "EMAIL", "ADR"))
    if not has_contact:
        problems.append("no phone, email or address")
    return fixes, problems


def is_empty(card: Card) -> bool:
    return not any(card.get(k) for k in ("TEL", "EMAIL", "ADR", "URL", "IMPP", "X-SOCIALPROFILE"))


def display_name(card: Card) -> str:
    n = card.text("FN")
    if n:
        return n
    tel = card.first("TEL")
    em = card.first("EMAIL")
    return unescape((tel or em).value) if (tel or em) else "(no name)"
