"""Read and write vCard files (versions 2.1, 3.0 and 4.0).

Values are kept in their escaped form (as they appear in the file, after
unfolding and quoted-printable decoding) so that properties we don't
understand are written back out unchanged. Use the helpers ``text()`` and
``components()`` to get unescaped values.
"""
from __future__ import annotations

import base64
import binascii
import quopri
import re
from dataclasses import dataclass, field

BINARY_PROPS = {"PHOTO", "LOGO", "SOUND", "KEY"}


@dataclass
class Prop:
    name: str                      # upper-case, e.g. "TEL"
    params: dict[str, list[str]]   # upper-case keys, e.g. {"TYPE": ["CELL", "PREF"]}
    value: str                     # escaped value (binary props: base64 text or URI)
    companions: list["Prop"] = field(default_factory=list)  # e.g. X-ABLabel in the same item group

    @property
    def types(self) -> list[str]:
        return [t.upper() for t in self.params.get("TYPE", [])]

    def label(self) -> str | None:
        for c in self.companions:
            if c.name == "X-ABLABEL":
                return unescape(c.value)
        return None


@dataclass
class Card:
    props: list[Prop]
    source: str = ""     # e.g. "iCloud", "Google" or a file name
    index: int = 0       # position within its source file

    def get(self, name: str) -> list[Prop]:
        return [p for p in self.props if p.name == name]

    def first(self, name: str) -> Prop | None:
        for p in self.props:
            if p.name == name:
                return p
        return None

    def text(self, name: str) -> str:
        p = self.first(name)
        return unescape(p.value).strip() if p else ""


# ---------------------------------------------------------------- escaping

def unescape(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def escape(s: str) -> str:
    return (s.replace("\\", "\\\\").replace("\r\n", "\n").replace("\n", "\\n")
             .replace(",", "\\,").replace(";", "\\;"))


def split_unescaped(s: str, sep: str = ";") -> list[str]:
    parts, cur, i = [], [], 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            cur.append(s[i:i + 2])
            i += 2
            continue
        if ch == sep:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


def components(value: str, n: int) -> list[str]:
    parts = [unescape(p).strip() for p in split_unescaped(value, ";")]
    return (parts + [""] * n)[:n]


def join_components(parts: list[str]) -> str:
    return ";".join(escape(p) for p in parts)


# ---------------------------------------------------------------- parsing

def _decode_bytes(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _unfold(text: str) -> list[str]:
    # blank lines carry no meaning; dropping them first keeps folded values (photos) intact
    raw = [l for l in re.split(r"\r\n|\r|\n", text) if l != ""]
    lines: list[str] = []
    for line in raw:
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        elif lines and lines[-1].endswith("=") and "QUOTED-PRINTABLE" in lines[-1].split(":", 1)[0].upper():
            lines[-1] = lines[-1][:-1] + line   # quoted-printable soft line break (vCard 2.1)
        else:
            lines.append(line)
    return [l for l in lines if l.strip()]


def _split_line(line: str) -> tuple[str, str]:
    in_quote = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_quote = not in_quote
        elif ch == ":" and not in_quote:
            return line[:i], line[i + 1:]
    return line, ""


def _parse_params(parts: list[str]) -> dict[str, list[str]]:
    params: dict[str, list[str]] = {}
    for part in parts:
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            vals = [x.strip().strip('"') for x in re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)', v)]
            params.setdefault(k.strip().upper(), []).extend(x for x in vals if x)
        else:  # vCard 2.1 bare parameter, e.g. ";CELL"
            key = part.strip().upper()
            if key in ("QUOTED-PRINTABLE", "BASE64", "B", "8BIT"):
                params.setdefault("ENCODING", []).append(key)
            else:
                params.setdefault("TYPE", []).append(key)
    return params


def _parse_line(line: str) -> tuple[str | None, Prop]:
    head, value = _split_line(line)
    head_parts = head.split(";")
    name = head_parts[0]
    group = None
    if "." in name:
        group, name = name.rsplit(".", 1)
    params = _parse_params(head_parts[1:])
    name = name.upper()
    enc = [e.upper() for e in params.get("ENCODING", [])]
    if "QUOTED-PRINTABLE" in enc:
        charset = (params.get("CHARSET") or ["utf-8"])[0]
        raw = quopri.decodestring(value.encode("latin-1", errors="replace"))
        try:
            value = raw.decode(charset)
        except (LookupError, UnicodeDecodeError):
            value = raw.decode("utf-8", errors="replace")
        params.pop("ENCODING", None)
        params.pop("CHARSET", None)
    params.pop("CHARSET", None)
    return (group.lower() if group else None), Prop(name, params, value)


def parse(data: bytes | str, source: str = "") -> list[Card]:
    text = data if isinstance(data, str) else _decode_bytes(data)
    cards: list[Card] = []
    current: list[tuple[str | None, Prop]] | None = None
    for line in _unfold(text):
        upper = line.strip().upper()
        if upper == "BEGIN:VCARD":
            current = []
            continue
        if upper == "END:VCARD":
            if current is not None:
                cards.append(Card(_attach_groups(current), source, len(cards)))
            current = None
            continue
        if current is None:
            continue
        try:
            current.append(_parse_line(line))
        except Exception:  # a single bad line shouldn't lose the contact
            continue
    return cards


def _attach_groups(items: list[tuple[str | None, Prop]]) -> list[Prop]:
    """Fold item-group companions (item1.X-ABLabel etc.) into their main property."""
    props: list[Prop] = []
    mains: dict[str, Prop] = {}
    pending: dict[str, list[Prop]] = {}
    for group, prop in items:
        if group is None:
            props.append(prop)
            continue
        is_companion = prop.name.startswith("X-AB") and prop.name not in ("X-ABRELATEDNAMES", "X-ABDATE")
        if is_companion:
            if group in mains:
                mains[group].companions.append(prop)
            else:
                pending.setdefault(group, []).append(prop)
            continue
        if group in mains:          # a second main prop in the same group
            props.append(prop)
            continue
        mains[group] = prop
        prop.companions.extend(pending.pop(group, []))
        props.append(prop)
    return props


# ---------------------------------------------------------------- binary values

def binary_value(prop: Prop) -> tuple[bytes | None, str | None]:
    """Return (data, url) for a PHOTO-like property."""
    v = prop.value.strip()
    enc = [e.upper() for e in prop.params.get("ENCODING", [])]
    if v.lower().startswith("data:"):
        try:
            meta, payload = v.split(",", 1)
            return base64.b64decode(payload), None
        except (ValueError, binascii.Error):
            return None, None
    if "B" in enc or "BASE64" in enc:
        try:
            return base64.b64decode(re.sub(r"\s+", "", v)), None
        except binascii.Error:
            return None, None
    if re.match(r"^https?://", v, re.I):
        return None, v
    if v and re.fullmatch(r"[A-Za-z0-9+/=\s]+", v) and len(v) > 100:
        try:
            return base64.b64decode(re.sub(r"\s+", "", v)), None
        except binascii.Error:
            pass
    return None, None


# ---------------------------------------------------------------- writing

def _fold(line: str) -> str:
    out, cur, size = [], [], 0
    limit = 75
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            out.append("".join(cur))
            cur, size, limit = [" "], 1, 75
        cur.append(ch)
        size += n
    out.append("".join(cur))
    return "\r\n".join(out)


def _param_str(params: dict[str, list[str]]) -> str:
    s = ""
    for k, vals in params.items():
        if not vals:
            continue
        safe = [f'"{v}"' if any(c in v for c in ',;:') else v for v in vals]
        s += f";{k}={','.join(safe)}"
    return s


def write(cards: list[Card]) -> str:
    out: list[str] = []
    for card in cards:
        out.append("BEGIN:VCARD")
        out.append("VERSION:3.0")
        item = 0
        for p in card.props:
            if p.name in ("VERSION", "BEGIN", "END"):
                continue
            prefix = ""
            if p.companions:
                item += 1
                prefix = f"item{item}."
            out.append(_fold(f"{prefix}{p.name}{_param_str(p.params)}:{p.value}"))
            for c in p.companions:
                out.append(_fold(f"{prefix}{c.name}{_param_str(c.params)}:{c.value}"))
        out.append("END:VCARD")
    return "\r\n".join(out) + "\r\n"
