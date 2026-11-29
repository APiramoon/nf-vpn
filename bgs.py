"""App backgrounds: a gallery of photos users can pick as the app's background.

On first run the server downloads a starter set of free photos (Unsplash License: free to use, no attribution needed).
The admin can add more (or delete any) from the bot. Each background has a full image and a small thumbnail.
"""
import asyncio
import json
import logging
import os
import re
import time

import config as C
import db

log = logging.getLogger("bgs")
DIR = os.path.join(C.DATA_DIR, "bg")
NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,80}$")
CATS = {"nature": "طبیعت", "car": "ماشین", "other": "دیگه"}

# (unsplash photo id, name, category) — all "Free to use under the Unsplash License"
SEED = [
    ("LdCpEcMQgQI", "دریاچه‌ی کوهستان", "nature"),
    ("DISagP91FhY", "طلوع کوهستان", "nature"),
    ("rXVFCA3fQ4I", "دریاچه‌ی ایسلند", "nature"),
    ("8L0yrvtPO08", "دریاچه‌ی آلپ", "nature"),
    ("UZOpP-YHe9Q", "شفق قطبی", "nature"),
    ("R3pUGn5YiTg", "شب‌های نروژ", "nature"),
    ("uhoILl3HUZM", "شفق و جنگل", "nature"),
    ("0G8ajF-LquI", "غروب ساحل", "nature"),
    ("WNvS1zE_mCg", "غروب دریا", "nature"),
    ("rTLU6m356Io", "نخل‌ها در غروب", "nature"),
    ("RtNDyJH1h3E", "پورشه‌ی سبز", "car"),
    ("p30-rE8JwKg", "اسپرت‌های زرد", "car"),
    ("SKJeNB4yG7E", "کلاسیک قرمز", "car"),
    ("Mo256-xGBHU", "نور آبی شب", "car"),
    ("amU9vLxBj9U", "شب زوریخ", "car"),
    ("oxcV7DVUJTs", "ماشین و ماه", "car"),
    ("Hf3DDEXNdxY", "چراغ‌های عقب", "car"),
]


def _load():
    try:
        v = json.loads(db.get_setting("bg_list", "") or "[]")
        return v if isinstance(v, list) else []
    except ValueError:
        return []


def _store(lst):
    db.set_setting("bg_list", json.dumps(lst, ensure_ascii=False))


def items():
    """For the app: [{id, n (name), c (category), u (full url), t (thumbnail url)}]."""
    base = C.public_base()
    if not base:
        return []
    out = []
    for b in _load():
        if os.path.isfile(os.path.join(DIR, b["full"])) and os.path.isfile(os.path.join(DIR, b["thumb"])):
            out.append({"id": b["id"], "n": b["name"], "c": b.get("cat", "other"),
                        "u": base + "/free/bg/" + b["full"], "t": base + "/free/bg/" + b["thumb"]})
    return out


def all_items():
    return _load()


def path(name):
    if not NAME_RE.match(name or ""):
        return None
    p = os.path.join(DIR, name)
    return p if os.path.isfile(p) else None


def _is_image(data):
    return bool(data) and (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[8:12] == b"WEBP")


def _ext(data):
    return "png" if data[:4] == b"\x89PNG" else "webp" if data[8:12] == b"WEBP" else "jpg"


def add(name, cat, full, thumb, bid=None):
    if not (_is_image(full) and _is_image(thumb)):
        raise ValueError("not an image")
    os.makedirs(DIR, exist_ok=True)
    bid = bid or "b%d" % int(time.time() * 1000)
    fn, tn = "%s.%s" % (bid, _ext(full)), "%s_t.%s" % (bid, _ext(thumb))
    with open(os.path.join(DIR, fn), "wb") as f:
        f.write(full)
    with open(os.path.join(DIR, tn), "wb") as f:
        f.write(thumb)
    lst = [b for b in _load() if b["id"] != bid]
    lst.append({"id": bid, "name": (name or "پس‌زمینه")[:40], "cat": cat if cat in CATS else "other", "full": fn, "thumb": tn})
    _store(lst)
    return bid


def remove(bid):
    lst = _load()
    keep = [b for b in lst if b["id"] != bid]
    for b in lst:
        if b["id"] == bid:
            for k in ("full", "thumb"):
                try:
                    os.remove(os.path.join(DIR, b[k]))
                except OSError:
                    pass
            # a deleted starter photo must not come back on the next start
            if b.get("seed"):
                gone = set((db.get_setting("bg_seed_gone", "") or "").split(","))
                gone.add(b["seed"])
                db.set_setting("bg_seed_gone", ",".join(x for x in gone if x))
    _store(keep)
    return len(keep) != len(lst)


async def _get(url):
    import httpc
    code, _, data = await httpc.request("GET", url, timeout=90)
    if code != 200 or not _is_image(data):
        raise OSError("download %s -> %s" % (url, code))
    return data


async def seed():
    """Downloads the starter photos that aren't here yet (retried on every start until all are in)."""
    have = {b.get("seed") for b in _load()}
    gone = set((db.get_setting("bg_seed_gone", "") or "").split(","))
    for uid, name, cat in SEED:
        if uid in have or uid in gone:
            continue
        try:
            full = await _get("https://unsplash.com/photos/%s/download?force=true&w=1080" % uid)
            thumb = await _get("https://unsplash.com/photos/%s/download?force=true&w=300" % uid)
            bid = add(name, cat, full, thumb, bid="s_" + re.sub(r"[^A-Za-z0-9_]", "_", uid))
            lst = _load()
            for b in lst:
                if b["id"] == bid:
                    b["seed"] = uid
            _store(lst)
            log.info("background %s downloaded (%d KB)", uid, len(full) // 1024)
        except Exception as e:  # network trouble: try again next start
            log.warning("background %s: %s", uid, e)
        await asyncio.sleep(1)
