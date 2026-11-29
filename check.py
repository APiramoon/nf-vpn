"""Quick self-test: python3 /opt/freevpn_bot/check.py"""
import asyncio
import ssl
import urllib.request

import config as C


async def main():
    print("panel:", C.FREE_PANEL_URL, "| user:", C.FREE_PANEL_USERNAME or "(empty)")
    import freevpn
    if not freevpn.FREE:
        print("❌ panel username/password missing in .env")
        return
    try:
        await freevpn.FREE._login()
        print("✅ panel login ok")
        inb = await freevpn.FREE.inbounds()
        print("✅ inbounds:", inb)
        print("free admin exists:", await freevpn.FREE.admin_exists(C.FREE_ADMIN))
    except Exception as e:
        print("❌ panel:", e)
    url = C.public_base() + "/health"
    try:
        ctx = ssl.create_default_context()
        import httpc
        rq = urllib.request.Request(url, headers={"User-Agent": httpc.UA})
        print("✅ public", url, urllib.request.urlopen(rq, context=ctx, timeout=15).read().decode())
    except Exception as e:
        print("❌ public", url, e)
    code, d = await freevpn.config_for("selftest000000000000", ip="127.0.0.9", platform="android")
    print("config test:", code, (d.get("error") or f"{len(d.get('configs', []))} configs, limit {d.get('limit', 0) / 2**30:g} GB"))


asyncio.run(main())
