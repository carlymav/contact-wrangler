"""Contact photos: download linked photos and shrink big ones.

iCloud rejects contact photos larger than about 224 KB, so every photo is
kept under ~200 KB (and at most 720 px), which also keeps files small enough
for Google's 20 MB import limit.
"""
from __future__ import annotations

import base64
import io
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageOps

from .vcard import Card, binary_value

MAX_BYTES = 200_000
MAX_SIDE = 720


def shrink(data: bytes) -> bytes | None:
    """Return a JPEG under MAX_BYTES, the original if it's already fine, or None if unreadable."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        return None
    if len(data) <= MAX_BYTES and max(img.size) <= MAX_SIDE and img.format in ("JPEG", "PNG"):
        return data
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
        img = bg
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    for q in (88, 80, 70, 60, 50):
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=q, optimize=True)
        if buf.tell() <= MAX_BYTES:
            return buf.getvalue()
        if q == 60:
            img.thumbnail((480, 480))
    return buf.getvalue()


def _download(url: str, timeout: float = 15) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ContactWrangler/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(5_000_000)
        Image.open(io.BytesIO(data)).verify()
        return data
    except Exception:
        return None


def process(cards: list[Card], download: bool = True, progress=None) -> dict[str, int]:
    """Embed and shrink photos in place. Returns counts for the report."""
    stats = {"photos": 0, "downloaded": 0, "download_failed": 0, "shrunk": 0, "unreadable": 0}
    todo: list[tuple[Card, str]] = []
    for card in cards:
        p = card.first("PHOTO")
        if not p:
            continue
        data, url = binary_value(p)
        if url:
            todo.append((card, url))
            continue
        _embed(card, data, stats)

    if todo and download:
        if progress:
            progress(f"Downloading {len(todo)} linked photos…")
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda t: _download(t[1]), todo))
        for (card, url), data in zip(todo, results):
            if data:
                stats["downloaded"] += 1
                _embed(card, data, stats)
            else:
                stats["download_failed"] += 1
                card.props = [p for p in card.props if p.name != "PHOTO"]
    else:
        for card, _ in todo:
            card.props = [p for p in card.props if p.name != "PHOTO"]
    return stats


def _embed(card: Card, data: bytes | None, stats: dict[str, int]):
    p = card.first("PHOTO")
    small = shrink(data) if data else None
    if not small:
        stats["unreadable"] += 1
        card.props = [x for x in card.props if x.name != "PHOTO"]
        return
    if small is not data:
        stats["shrunk"] += 1
    kind = "PNG" if small[:8] == b"\x89PNG\r\n\x1a\n" else "JPEG"
    p.params = {"ENCODING": ["b"], "TYPE": [kind]}
    p.value = base64.b64encode(small).decode()
    stats["photos"] += 1


def thumbnail_data_uri(card: Card, size: int = 72) -> str | None:
    p = card.first("PHOTO")
    if not p:
        return None
    data, _ = binary_value(p)
    if not data:
        return None
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((size, size))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=75)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return None
