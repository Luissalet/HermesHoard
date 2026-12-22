"""Reading a photo: when and where it was taken, how good it is and which others show the same.

Only Pillow is needed. HEIC files (some phones) open when ``pillow-heif`` is installed; without it they are kept as they
came and simply have no small copy.
"""
from __future__ import annotations

import math
import threading
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps, ImageStat

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:  # noqa: BLE001 - optional: only for HEIC photos
    pillow_heif = None

Image.MAX_IMAGE_PIXELS = 260_000_000
WIDTHS = (320, 640, 1280, 2400)
WORKING = threading.Semaphore(2)               # a phone sends twenty photos at once: the service has 2 GB for everything
LAPLACE = ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=128)


def _degrees(values, ref):
    try:
        d, m, s = (float(v) for v in values)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    out = d + m / 60 + s / 3600
    return None if math.isnan(out) else -out if str(ref).strip("\0 ").upper() in ("S", "W") else out


def facts(path):
    """``{width, height, local?, offset?, lat?, lon?, camera?}`` as the file says; what it does not say is not there."""
    with Image.open(path) as im:
        exif = im.getexif()
        width, height = im.size
        if exif.get(0x0112) in (5, 6, 7, 8):
            width, height = height, width
        out = {"width": width, "height": height}
        inner = exif.get_ifd(0x8769)
        for value in (inner.get(0x9003), inner.get(0x9004), exif.get(0x0132)):
            try:
                out["local"] = datetime.strptime(str(value).strip("\0 ")[:19], "%Y:%m:%d %H:%M:%S").isoformat()
                break
            except ValueError:
                continue
        zone = str(inner.get(0x9011) or inner.get(0x9010) or "").strip("\0 ")
        if len(zone) == 6 and zone[0] in "+-" and zone[1:3].isdigit() and zone[4:].isdigit():
            out["offset"] = (int(zone[1:3]) * 60 + int(zone[4:])) * (-1 if zone[0] == "-" else 1)
        gps = exif.get_ifd(0x8825)
        lat, lon = _degrees(gps.get(2), gps.get(1)), _degrees(gps.get(4), gps.get(3))
        if lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180 and (abs(lat) > 1e-6 or abs(lon) > 1e-6):
            out["lat"], out["lon"] = round(lat, 6), round(lon, 6)
        camera = " ".join(str(exif.get(k) or "").strip("\0 ") for k in (0x010F, 0x0110)).strip()
        if camera:
            out["camera"] = camera[:80]
    return out


def copy(path, cache, sha, width):
    """A smaller upright copy, made once. ``None`` when the file cannot be read as a picture."""
    width = next((w for w in WIDTHS if w >= width), WIDTHS[-1])
    target = Path(cache) / f"{sha}-{width}.jpg"
    if target.exists():
        return target
    try:
        with WORKING, Image.open(path) as im:
            im.draft("RGB", (width * 2, width * 2))
            im = ImageOps.exif_transpose(im)
            if im.mode not in ("RGB", "L"):
                flat = Image.new("RGB", im.size, "white")
                rgba = im.convert("RGBA")
                flat.paste(rgba, mask=rgba.getchannel("A"))
                im = flat
            im.thumbnail((width, width * 3), Image.Resampling.LANCZOS)
            part = target.with_suffix(f".{threading.get_ident()}.part")
            im.convert("RGB").save(part, "JPEG", quality=90 if width >= 2400 else 82, optimize=True, progressive=width > 640)
            part.replace(target)
    except Exception:  # noqa: BLE001 - a file that is not a picture after all, or damaged: it is kept as it came
        return None
    return target


def look(path):
    """What choosing needs to know: sharpness where it is sharpest, light, a mark of its shapes and one of its colours."""
    with WORKING, Image.open(path) as im:
        im.draft("RGB", (1400, 1400))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((720, 720), Image.Resampling.BILINEAR)
    grey = im.convert("L")
    w, h = grey.size
    edges = grey.filter(LAPLACE).crop((2, 2, w - 2, h - 2))              # the filter leaves the rim as it was
    w, h = edges.size
    tiles = []
    for row in range(5):
        for col in range(5):
            box = (w * col // 5, h * row // 5, w * (col + 1) // 5, h * (row + 1) // 5)
            tiles.append((ImageStat.Stat(edges.crop(box)).var[0], col, row))
    best = sorted(tiles, reverse=True)
    sharp = sum(v for v, _, _ in best[:5]) / 5
    weight = sum(v for v, _, _ in best[:7]) or 1.0
    focus = [round(sum(v * (c + .5) / 5 for v, c, _ in best[:7]) / weight, 3), round(sum(v * (r + .5) / 5 for v, _, r in best[:7]) / weight, 3)]
    histogram, total = grey.histogram(), grey.width * grey.height
    stat = ImageStat.Stat(grey)
    small = grey.resize((9, 8), Image.Resampling.BILINEAR).tobytes()
    shape = 0
    for row in range(8):
        for col in range(8):
            shape = shape << 1 | (small[row * 9 + col] > small[row * 9 + col + 1])
    colours = im.resize((4, 4), Image.Resampling.BOX).convert("YCbCr").tobytes()
    tones = ImageStat.Stat(im.resize((48, 48), Image.Resampling.BOX).convert("YCbCr"))
    colour = tones.stddev[1] + tones.stddev[2] + .4 * (abs(tones.mean[1] - 128) + abs(tones.mean[2] - 128))
    return {"sharp": round(sharp, 1), "light": round(stat.mean[0], 1), "contrast": round(stat.stddev[0], 1), "dark": round(sum(histogram[:12]) / total, 3),
            "burnt": round(sum(histogram[250:]) / total, 3), "colour": round(colour, 1), "shape": f"{shape:016x}", "colours": colours.hex(), "focus": focus}


def distance(a, b):
    """0 = the same picture, 1 = nothing in common."""
    if not a.get("shape") or not b.get("shape"):
        return 1.0
    shapes = bin(int(a["shape"], 16) ^ int(b["shape"], 16)).count("1") / 32
    one, two = bytes.fromhex(a["colours"]), bytes.fromhex(b["colours"])
    colours = sum(abs(x - y) for x, y in zip(one, two)) / (len(one) or 1) / 40
    return min(1.0, .5 * min(1.0, shapes) + .5 * min(1.0, colours))


def quality(mark):
    """0 to 1. A blurred, black or burnt photo falls; a normal one stays near the top so that variety decides."""
    if not mark:
        return .4
    sharp = max(0.0, min(.9, (math.log10(1 + mark.get("sharp", 0)) - 1.2) / 2)) / .9
    contrast, colour = min(1.0, mark.get("contrast", 0) / 50), min(1.0, mark.get("colour", 12) / 24)
    # leaves and gravel are all edges: past a point more of them is not more focus
    lost = max(0.0, mark.get("dark", 0) - .3) + 1.4 * max(0.0, mark.get("burnt", 0) - .06) + min(.2, max(0.0, mark.get("sharp", 0) - 2600) / 14000)
    return max(0.0, min(1.0, .55 * sharp + .2 * contrast + .25 * colour - lost))
