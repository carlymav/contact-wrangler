"""Normalising names, phone numbers and emails so they can be compared."""
from __future__ import annotations

import re
import unicodedata

import phonenumbers

# Common English nicknames -> canonical first name (both directions resolve to the same key).
_NICK_GROUPS = [
    "alexander alex al alec sandy", "alexandra alex alexa sandra sandy lexi", "andrew andy drew",
    "anthony tony", "barbara barb babs", "benjamin ben benny", "catherine katherine kathy kate katie cathy kat",
    "charles charlie chuck chas", "christopher chris kit", "christine christina chris tina", "daniel dan danny",
    "david dave davey", "deborah debra deb debbie", "donald don donny", "edward ed eddie ted ned",
    "elizabeth liz beth betty lizzie eliza libby", "frederick fred freddie", "gerald gerry jerry",
    "gregory greg", "james jim jimmy jamie", "jennifer jen jenny", "jessica jess jessie", "john jack johnny jon",
    "jonathan jon jonny", "joseph joe joey", "joshua josh", "kenneth ken kenny", "lawrence larry",
    "margaret maggie meg peggy marge", "matthew matt", "michael mike mikey mick", "nicholas nick nicky",
    "patricia pat patty trish", "patrick pat paddy", "peter pete", "rebecca becky becca", "richard rick dick rich ricky",
    "robert rob bob bobby robbie bert", "ronald ron ronnie", "samantha sam sammy", "samuel sam sammy",
    "stephen steven steve", "susan sue susie suzy", "theodore ted teddy theo", "thomas tom tommy",
    "timothy tim timmy", "victoria vicky tori", "william will bill billy willy liam", "zachary zach zack",
]
NICKNAMES: dict[str, str] = {}
for _g in _NICK_GROUPS:
    _names = _g.split()
    for _n in _names:
        NICKNAMES.setdefault(_n, _names[0])


def fold(s: str) -> str:
    """Lower-case, strip accents and punctuation, collapse spaces."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^\w\s]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def name_key(name: str) -> str:
    return fold(name)


def first_name_key(first: str) -> str:
    f = fold(first).split(" ")[0] if first else ""
    return NICKNAMES.get(f, f)


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def email_key(email: str) -> str:
    e = email.strip().strip("<>").lower()
    if e.startswith("mailto:"):
        e = e[7:]
    return e


def email_valid(email: str) -> bool:
    return bool(EMAIL_RE.match(email_key(email)))


def looks_like_phone(s: str) -> bool:
    digits = re.sub(r"\D", "", s)
    return len(digits) >= 7 and len(digits) >= len(re.sub(r"\s", "", s)) * 0.6


class Phone:
    __slots__ = ("raw", "key", "valid", "formatted")

    def __init__(self, raw: str, region: str, style: str = "international"):
        self.raw = raw.strip()
        self.valid = False
        self.formatted = self.raw
        digits = re.sub(r"[^\d+]", "", self.raw)
        self.key = digits.lstrip("+") or self.raw.lower()
        try:
            cleaned = re.sub(r"(?i)(ext\.?|x|#)\s*(\d+)$", r" ext. \2", self.raw)
            num = phonenumbers.parse(cleaned, region)
            if phonenumbers.is_possible_number(num):
                self.key = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
                if num.extension:
                    self.key += f"x{num.extension}"
                self.valid = phonenumbers.is_valid_number(num)
                fmt = (phonenumbers.PhoneNumberFormat.NATIONAL if style == "national"
                       else phonenumbers.PhoneNumberFormat.INTERNATIONAL)
                if self.valid:
                    self.formatted = phonenumbers.format_number(num, fmt)
        except phonenumbers.NumberParseException:
            pass


_LOWER_WORDS = {"de", "da", "del", "della", "der", "den", "van", "von", "la", "le", "du", "di", "bin", "al"}


def smart_title(s: str) -> str:
    """Fix ALL CAPS or all lower-case names: 'MARY O'NEIL-MCDONALD' -> 'Mary O'Neil-McDonald'."""
    def word(w: str, first: bool) -> str:
        lw = w.lower()
        if not first and lw in _LOWER_WORDS:
            return lw
        parts = re.split(r"([-'’])", lw)
        out = []
        for p in parts:
            if p in "-'’" or not p:
                out.append(p)
                continue
            t = p[:1].upper() + p[1:]
            if re.match(r"^mc[a-z]", p):
                t = "Mc" + p[2:3].upper() + p[3:]
            out.append(t)
        res = "".join(out)
        if re.fullmatch(r"(?i)(ii|iii|iv|vi|vii|viii|md|phd|dds|cpa)", w):
            res = w.upper() if len(w) <= 4 else res
        return res
    words = s.split(" ")
    return " ".join(word(w, i == 0) for i, w in enumerate(words))


def bad_case(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    if len(letters) < 2:
        return False
    return s == s.upper() or s == s.lower()
