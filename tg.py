"""Minimal Telegram Bot API client."""
import json
import logging

import httpc

API = "https://api.telegram.org"


class TgError(Exception):
    pass


class Bot:
    def __init__(self, token, api=API):
        self.base = f"{api}/bot{token}/"

    async def call(self, method, http_timeout=60, files=None, **params):
        params = {k: v for k, v in params.items() if v is not None}
        try:
            if files:
                fields = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)) for k, v in params.items()}
                body, ctype = httpc.multipart(fields, files)
                code, _, raw = await httpc.request("POST", self.base + method, body, {"Content-Type": ctype}, timeout=http_timeout)
                try:
                    js = json.loads(raw.decode())
                except ValueError:
                    js = {"ok": False, "description": raw[:200].decode(errors="ignore")}
            else:
                code, js = await httpc.json_request("POST", self.base + method, params, timeout=http_timeout)
        except OSError as e:
            raise TgError(f"{method}: network {e}")
        if not isinstance(js, dict) or not js.get("ok"):
            raise TgError(f"{method}: {(js or {}).get('description') if isinstance(js, dict) else js}")
        return js["result"]

    async def send(self, chat_id, text, kb=None, **kw):
        return await self.call("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML", reply_markup=kb,
                               link_preview_options={"is_disabled": True}, **kw)

    async def edit(self, chat_id, message_id, text, kb=None):
        try:
            return await self.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text, parse_mode="HTML",
                                   reply_markup=kb, link_preview_options={"is_disabled": True})
        except TgError as e:
            if "not modified" in str(e):
                return None
            return await self.send(chat_id, text, kb)

    async def answer(self, cb_id, text=None, alert=False):
        try:
            await self.call("answerCallbackQuery", callback_query_id=cb_id, text=text, show_alert=alert)
        except TgError as e:
            logging.debug("answer: %s", e)

    async def send_document(self, chat_id, path=None, file_id=None, filename="file", caption=None, kb=None):
        if file_id:
            return await self.call("sendDocument", chat_id=chat_id, document=file_id, caption=caption, parse_mode="HTML", reply_markup=kb)
        with open(path, "rb") as f:
            data = f.read()
        return await self.call("sendDocument", http_timeout=300, chat_id=chat_id, caption=caption, parse_mode="HTML", reply_markup=kb,
                               files={"document": (filename, data, "application/vnd.android.package-archive")})


def kb(rows):
    """rows: [[(text, callback_data | url | ("webapp", url))]] -> inline keyboard."""
    out = []
    for row in rows:
        r = []
        for item in row:
            text, act = item[0], item[1]
            if isinstance(act, tuple) and act[0] == "webapp":
                r.append({"text": text, "web_app": {"url": act[1]}})
            elif isinstance(act, str) and act.startswith(("http://", "https://", "tg://")):
                r.append({"text": text, "url": act})
            else:
                r.append({"text": text, "callback_data": act})
        out.append(r)
    return {"inline_keyboard": out}
