"""The image the app shows when it opens (e.g. a greeting); set or removed from the bot."""
import os
import re
import shutil
import time

import config as C
import db

DIR = os.path.join(C.DATA_DIR, "popimg")
SEED = os.path.join(C.HERE, "popimg_seed", "mother.jpg")
NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,80}$")


def seed():
    """First run: the Mother's Day greeting."""
    if db.get_setting("popimg_seeded"):
        return
    db.set_setting("popimg_seeded", "1")
    if os.path.isfile(SEED):
        os.makedirs(DIR, exist_ok=True)
        name = "mother_%d.jpg" % int(time.time())
        shutil.copy(SEED, os.path.join(DIR, name))
        db.set_setting("free_popimg", name)


def current():
    name = db.get_setting("free_popimg", "") or ""
    return name if name and os.path.isfile(os.path.join(DIR, name)) else ""


def url():
    name = current()
    return (C.public_base() + "/free/popimg/" + name) if name and C.public_base() else ""


def path(name):
    if not NAME_RE.match(name or ""):
        return None
    p = os.path.join(DIR, name)
    return p if os.path.isfile(p) else None


def save(data, ext="jpg"):
    os.makedirs(DIR, exist_ok=True)
    name = "pop_%d.%s" % (int(time.time()), ext)
    with open(os.path.join(DIR, name), "wb") as f:
        f.write(data)
    old = current()
    db.set_setting("free_popimg", name)
    if old and old != name:
        try:
            os.remove(os.path.join(DIR, old))
        except OSError:
            pass
    return name


def remove():
    old = current()
    db.set_setting("free_popimg", "")
    if old:
        try:
            os.remove(os.path.join(DIR, old))
        except OSError:
            pass
