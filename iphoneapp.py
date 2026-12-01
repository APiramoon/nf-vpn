"""iPhone web app (Safari -> Add to Home Screen). Login: the page gets a one-time code, the user presses Start on the
bot (t.me/<bot>?start=i_<code>), the page then receives a session token that stays on the phone. The config is the
same one the bot / Telegram mini app gives this Telegram account (freevpn.config_for_telegram)."""
import re
import secrets
import time

import db

CODE_RE = re.compile(r"^[A-Za-z0-9]{8,20}$")
TOKEN_RE = re.compile(r"^[a-f0-9]{40}$")
CODE_LIFE = 15 * 60
_codes = {}  # code -> [created_at, tg_id (0 until confirmed)]


def _clean():
    now = time.time()
    for c in [c for c, v in _codes.items() if now - v[0] > CODE_LIFE]:
        _codes.pop(c, None)


def login_start(bot_username):
    if not bot_username:
        return 503, {"error": "ربات هنوز آماده نیست؛ چند دقیقه دیگه دوباره امتحان کن"}
    _clean()
    if len(_codes) > 20000:
        return 429, {"error": "کمی بعد دوباره امتحان کن"}
    code = "".join(ch for ch in secrets.token_urlsafe(16) if ch.isalnum())[:12]
    _codes[code] = [time.time(), 0]
    return 200, {"code": code, "link": f"https://t.me/{bot_username}?start=i_{code}"}


def confirm(code, tg_id):
    """The user pressed Start in the bot. Returns False if the code is unknown / expired."""
    v = _codes.get(code) if CODE_RE.match(code or "") else None
    if not v or time.time() - v[0] > CODE_LIFE:
        return False
    v[1] = int(tg_id)
    return True


def poll(code):
    v = _codes.get(code) if CODE_RE.match(code or "") else None
    if not v or time.time() - v[0] > CODE_LIFE:
        return 410, {"error": "این ورود منقضی شد؛ دوباره «ورود با تلگرام» رو بزن", "expired": True}
    if not v[1]:
        return 200, {"wait": True}
    _codes.pop(code, None)
    token = secrets.token_hex(20)
    db.iphone_session_add(token, v[1])
    return 200, {"session": token}


def user(token):
    return db.iphone_session_get(token) if TOKEN_RE.match(token or "") else 0


def logout(token):
    if TOKEN_RE.match(token or ""):
        db.iphone_session_del(token)
