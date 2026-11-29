"""Tiny HTTP client (urllib in a thread pool) so the bot needs no pip packages."""
import asyncio
import json
import socket
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

_pool = ThreadPoolExecutor(max_workers=16)

# IPv4 only: a broken IPv6 route makes every Telegram/panel call wait for a timeout first
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, *args, **kw):
    res = _orig_getaddrinfo(host, *args, **kw)
    v4 = [r for r in res if r[0] == socket.AF_INET]
    return v4 or res


socket.getaddrinfo = _ipv4_getaddrinfo


# Cloudflare's "Browser Integrity Check" blocks Python's default User-Agent (error 1010)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def _do(method, url, data=None, headers=None, timeout=30):
    headers = dict(headers or {})
    if not any(k.lower() == "user-agent" for k in headers):
        headers["User-Agent"] = UA
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers.items()), r.read()
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return e.code, dict(e.headers.items()) if e.headers else {}, body


async def request(method, url, data=None, headers=None, timeout=30):
    """Returns (status, headers, body bytes). Network errors raise OSError."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_pool, _do, method, url, data, headers, timeout)


async def json_request(method, url, payload=None, headers=None, timeout=30, form=None):
    h = dict(headers or {})
    data = None
    if form is not None:
        from urllib.parse import urlencode
        data = urlencode(form).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    elif payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode()
        h["Content-Type"] = "application/json"
    h.setdefault("Accept", "application/json")
    code, _, body = await request(method, url, data, h, timeout)
    try:
        js = json.loads(body.decode() or "null")
    except ValueError:
        js = {"raw": body[:300].decode(errors="ignore")}
    return code, js


def multipart(fields, files):
    """fields: {name: str}; files: {name: (filename, bytes, mime)} -> (body, content_type)."""
    b = "----fv" + uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, (fn, data, mime) in files.items():
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\nContent-Type: {mime}\r\n\r\n'.encode())
        out.append(data)
        out.append(b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"
