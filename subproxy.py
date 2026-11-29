"""Serves subscriptions on our own domain: /s/<random token> -> fetches the user's real subscription from the panel and
returns it with neutral names, so free users never see the panel's domain or its sub link."""
import base64
import json
import logging
import time
from urllib.parse import quote, urlparse

import config as C
import db
from panel import PanelError

_path_cache = {}  # token -> (time, sub path)
PASS_HEADERS = ("subscription-userinfo", "profile-update-interval", "content-type")


def _panel():
    import freevpn
    return freevpn.FREE


def public_url(username):
    """Our own sub link for this panel user, or "" when PUBLIC_HOST isn't set."""
    base = C.public_base()
    return f"{base}/s/{db.sub_token_for(username)}" if base else ""


def label():
    import freevpn
    return f"{freevpn.settings()['location']} NUFiLTER"


def rename_links(body: bytes, label: str):
    """Base64 link lists get every remark replaced by `label N` (the panel's names often contain its domain)."""
    try:
        text = base64.b64decode(body.strip() + b"=" * (-len(body.strip()) % 4)).decode()
    except Exception:
        return body
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines or not all("://" in l for l in lines):
        return body
    out = []
    try:
        import freevpn
        import xrayconf
        lines = xrayconf.add_pcs_all(lines, freevpn.settings()["pcs"])
    except Exception:
        pass
    for i, l in enumerate(lines, 1):
        name = label if len(lines) == 1 else f"{label} {i}"
        if l.startswith("vmess://"):
            try:
                raw = l[8:]
                j = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)).decode())
                j["ps"] = name
                l = "vmess://" + base64.b64encode(json.dumps(j, ensure_ascii=False).encode()).decode()
            except Exception:
                pass
        else:
            l = l.split("#", 1)[0] + "#" + quote(name)
        out.append(l)
    return base64.b64encode("\n".join(out).encode())


async def handle(token, user_agent=""):
    """Returns (status, headers, body)."""
    row = db.sub_lookup(token)
    if not row:
        return 404, {}, b"not found"
    p = _panel()
    if not p:
        return 404, {}, b"not found"
    try:
        hit = _path_cache.get(token)
        if not hit or time.time() - hit[0] > 600:
            user = await p.get_user(row["username"])
            if not user:
                db.sub_forget(row["username"])
                return 404, {}, b"not found"
            path = urlparse(user.get("subscription_url", "")).path
            _path_cache[token] = (time.time(), path)
        else:
            path = hit[1]
        code, headers, body = await p.fetch_sub(path, user_agent)
    except (PanelError, Exception) as e:
        logging.warning("sub proxy %s: %s", row["username"], e)
        return 502, {}, b"try again later"
    if code != 200:
        _path_cache.pop(token, None)
        return 502, {}, b"try again later"
    low = {k.lower(): v for k, v in headers.items()}
    out = {k: low[k] for k in PASS_HEADERS if k in low}
    out["profile-title"] = "base64:" + base64.b64encode(b"NUFiLTER").decode()
    out.setdefault("profile-update-interval", "12")
    return 200, out, rename_links(body, label())


def rename_list(links, label="NUFiLTER"):
    """Same renaming for a plain list of links (what we show in Telegram / the mini app)."""
    links = [l for l in (links or []) if l]
    if not links:
        return []
    out = rename_links(base64.b64encode("\n".join(links).encode()), label)
    try:
        return base64.b64decode(out).decode().splitlines()
    except Exception:
        return links
