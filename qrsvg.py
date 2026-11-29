"""QR code as an SVG string (uses qrencoder.py, MIT — Kazuhiko Arase / Open End AB)."""
import qrencoder as _q


def svg(text, border=3, dark="#0f172a", light="#ffffff"):
    qr = _q.QRCode(None, _q.QRErrorCorrectLevel.M)
    qr.addData(text)
    qr.make()
    n = qr.getModuleCount()
    size = n + border * 2
    path = []
    for r in range(n):
        c = 0
        while c < n:
            if qr.isDark(r, c):
                s = c
                while c < n and qr.isDark(r, c):
                    c += 1
                path.append(f"M{s + border} {r + border}h{c - s}v1h-{c - s}z")
            else:
                c += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
            f'<rect width="{size}" height="{size}" fill="{light}"/><path fill="{dark}" d="{"".join(path)}"/></svg>')
