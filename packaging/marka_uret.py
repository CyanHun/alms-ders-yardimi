"""Cyan marka gorsellerini (logo, simge, banner, afis, uygulama arka plani) SVG olarak uretir.

Kullanim: python packaging/marka_uret.py <cikti_klasoru>
Uygulamanin kullandigi dosyalar desktop/ui/marka/ altindadir.
"""
import sys, os, math, random
D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "marka")
os.makedirs(D, exist_ok=True)
FONT = "Segoe UI Variable Display, Segoe UI, system-ui, sans-serif"

# ---------- orbit isareti (0-100 kutu)
def spark(x, y, r, fill="#f0fdff"):
    k = r * .16
    return (f'<path fill="{fill}" d="M{x},{y-r} C{x+k},{y-k} {x+k},{y-k} {x+r},{y} '
            f'C{x+k},{y+k} {x+k},{y+k} {x},{y+r} C{x-k},{y+k} {x-k},{y+k} {x-r},{y} '
            f'C{x-k},{y-k} {x-k},{y-k} {x},{y-r}Z"/>')
def mark(uid, accent="star", glow=True):
    a = math.radians(42); r = 30
    x1, y1 = 50 + r * math.cos(a), 50 - r * math.sin(a)
    x2, y2 = x1, 50 + r * math.sin(a)
    g = (f'<defs><linearGradient id="rg{uid}" x1="0" y1="0" x2="0.4" y2="1">'
         f'<stop offset="0" stop-color="#67e8f9"/><stop offset=".45" stop-color="#22d3ee"/><stop offset="1" stop-color="#06b6d4"/></linearGradient>'
         f'<filter id="gl{uid}" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="2.2" result="b"/>'
         f'<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>')
    f = f' filter="url(#gl{uid})"' if glow else ""
    g += f'<g transform="translate(-3.6,0)"{f}><path d="M{x1:.2f},{y1:.2f} A{r},{r} 0 1,0 {x2:.2f},{y2:.2f}" fill="none" stroke="url(#rg{uid})" stroke-width="7.5" stroke-linecap="round"/>'
    cx, cy = 83, 50
    if accent == "star":
        g += spark(cx, cy, 8.5)
    elif accent == "play":
        g += f'<path fill="#f0fdff" d="M{cx-4.5},{cy-7} L{cx+6.5},{cy} L{cx-4.5},{cy+7}Z" stroke="#f0fdff" stroke-width="1.6" stroke-linejoin="round"/>'
    elif accent == "grid":
        for i, (dx, dy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            c = "#f0fdff" if i == 0 else "#a78bfa"
            g += f'<rect x="{cx+dx*3.6-3}" y="{cy+dy*3.6-3}" width="6" height="6" rx="1.4" fill="{c}"/>'
    elif accent == "pulse":
        g += (f'<polyline fill="none" stroke="#5eead4" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" '
              f'points="{cx-9},{cy} {cx-4},{cy} {cx-1.5},{cy-7} {cx+2},{cy+6} {cx+4.5},{cy} {cx+9},{cy}"/>')
    return g + "</g>"
def place(cx, cy, size, inner):
    return f'<g transform="translate({cx-size/2:.1f},{cy-size/2:.1f}) scale({size/100:.4f})">{inner}</g>'

# ---------- Samanyolu arka plani
def galaxy(uid, w, h, seed=7, band=True, consts=True, density=1.0):
    R = random.Random(seed)
    o = (f'<defs><radialGradient id="sp{uid}" cx="78%" cy="18%" r="95%"><stop offset="0" stop-color="#0f2147"/>'
         f'<stop offset=".55" stop-color="#070c20"/><stop offset="1" stop-color="#03050d"/></radialGradient>'
         f'<radialGradient id="nc{uid}"><stop offset="0" stop-color="#22d3ee" stop-opacity=".30"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></radialGradient>'
         f'<radialGradient id="nv{uid}"><stop offset="0" stop-color="#7c3aed" stop-opacity=".32"/><stop offset="1" stop-color="#7c3aed" stop-opacity="0"/></radialGradient>'
         f'<linearGradient id="mw{uid}" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#22d3ee" stop-opacity="0"/>'
         f'<stop offset=".35" stop-color="#38bdf8" stop-opacity=".22"/><stop offset=".6" stop-color="#6366f1" stop-opacity=".34"/>'
         f'<stop offset=".85" stop-color="#22d3ee" stop-opacity=".18"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></linearGradient>'
         f'<filter id="bl{uid}" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="{max(w,h)*.018:.1f}"/></filter>'
         f'<filter id="bl2{uid}"><feGaussianBlur stdDeviation="{max(w,h)*.006:.1f}"/></filter></defs>')
    o += f'<rect width="{w}" height="{h}" fill="url(#sp{uid})"/>'
    o += f'<ellipse cx="{w*.82}" cy="{h*.2}" rx="{w*.35}" ry="{h*.55}" fill="url(#nc{uid})"/>'
    o += f'<ellipse cx="{w*.62}" cy="{h*.95}" rx="{w*.4}" ry="{h*.5}" fill="url(#nv{uid})"/>'
    # band: (x0,y0)->(x1,y1) diagonal from lower-middle to upper-right
    bx0, by0, bx1, by1 = w * .38, h * 1.1, w * 1.05, -h * .1
    if band:
        th = h * .30
        nx, ny = (by1 - by0), -(bx1 - bx0); L = math.hypot(nx, ny); nx, ny = nx / L * th, ny / L * th
        o += (f'<path filter="url(#bl{uid})" fill="url(#mw{uid})" d="M{bx0-nx},{by0-ny} '
              f'Q{(bx0+bx1)/2 - nx*1.6},{(by0+by1)/2 - ny*1.6} {bx1-nx},{by1-ny} L{bx1+nx*.6},{by1+ny*.6} '
              f'Q{(bx0+bx1)/2 + nx*.9},{(by0+by1)/2 + ny*.9} {bx0+nx*.6},{by0+ny*.6}Z"/>')
        # cekirdek parlak serit
        o += (f'<path filter="url(#bl2{uid})" fill="none" stroke="#a5f3fc" stroke-opacity=".10" stroke-width="{th*.35:.1f}" '
              f'd="M{bx0},{by0} Q{(bx0+bx1)/2 - nx*.5},{(by0+by1)/2 - ny*.5} {bx1},{by1}"/>')
        # serit boyunca yildiz tozu
        for _ in range(int(520 * density)):
            t = R.random(); d = R.gauss(0, .38)
            mx = bx0 + (bx1 - bx0) * t - nx * .5 * 4 * t * (1 - t); my = by0 + (by1 - by0) * t - ny * .5 * 4 * t * (1 - t)
            x, y = mx + nx * d, my + ny * d
            if 0 <= x <= w and 0 <= y <= h:
                o += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{R.choice([.5,.6,.7,.9,1.1])}" fill="#e0f7ff" opacity="{R.uniform(.25,.85):.2f}"/>'
    for _ in range(int(w * h / 2600 * density)):
        o += f'<circle cx="{R.uniform(0,w):.1f}" cy="{R.uniform(0,h):.1f}" r="{R.choice([.5,.7,.9,1.2,1.5])}" fill="#fff" opacity="{R.uniform(.15,.75):.2f}"/>'
    for _ in range(max(3, int(w * h / 90000))):
        x, y = R.uniform(w * .05, w * .95), R.uniform(h * .05, h * .95)
        o += f'<g opacity="{R.uniform(.5,.9):.2f}">{spark(x, y, R.uniform(3,6), "#cffafe")}</g>'
    if consts:
        m = min(w, h); ox, oy = w - m * .34, m * .1
        pts = [(ox, oy), (ox + m*.07, oy + m*.13), (ox + m*.15, oy + m*.08), (ox + m*.2, oy + m*.26), (ox + m*.27, oy + m*.2)]
        o += '<polyline fill="none" stroke="#9fb4d8" stroke-opacity=".28" stroke-width="1" points="' + " ".join(f"{a:.0f},{b:.0f}" for a, b in pts) + '"/>'
        o += "".join(f'<circle cx="{a:.0f}" cy="{b:.0f}" r="2.3" fill="#dff6ff" opacity=".6"/>' for a, b in pts)
        pts2 = [(w - m*.62, h - m*.2), (w - m*.52, h - m*.3), (w - m*.42, h - m*.22)]
        o += '<polyline fill="none" stroke="#9fb4d8" stroke-opacity=".2" stroke-width="1" stroke-dasharray="3 4" points="' + " ".join(f"{a:.0f},{b:.0f}" for a, b in pts2) + '"/>'
        o += "".join(f'<circle cx="{a:.0f}" cy="{b:.0f}" r="1.8" fill="#dff6ff" opacity=".5"/>' for a, b in pts2)
    return o
def halo(uid, cx, cy, r):
    return (f'<defs><radialGradient id="ha{uid}"><stop offset="0" stop-color="#22d3ee" stop-opacity=".28"/>'
            f'<stop offset=".5" stop-color="#22d3ee" stop-opacity=".08"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></radialGradient></defs>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#ha{uid})"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r*.62:.0f}" fill="none" stroke="#7dd3fc" stroke-opacity=".14" stroke-dasharray="2 7"/>')
def svg(name, w, h, body):
    open(os.path.join(D, name), "w", encoding="utf-8").write(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="{FONT}">{body}</svg>')

def _stars(R, w, h, n, palette=("#ffffff", "#cfe8ff", "#ffe9c4", "#bfeaff")):
    o = ""
    for _ in range(n):
        r = R.choice([.5, .6, .7, .8, 1.0, 1.2, 1.5])
        o += f'<circle cx="{R.uniform(0,w):.1f}" cy="{R.uniform(0,h):.1f}" r="{r}" fill="{R.choice(palette)}" opacity="{R.uniform(.25,.95):.2f}"/>'
    return o


def _bright(R, w, h, n, uid):
    o = (f'<defs><radialGradient id="bs{uid}"><stop offset="0" stop-color="#fff"/><stop offset=".25" stop-color="#bfeaff" stop-opacity=".55"/>'
         f'<stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></radialGradient></defs>')
    for _ in range(n):
        x, y, r = R.uniform(40, w - 40), R.uniform(40, h - 40), R.uniform(5, 13)
        o += f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r*2.6:.0f}" fill="url(#bs{uid})" opacity=".8"/>'
        o += f'<circle cx="{x:.0f}" cy="{y:.0f}" r="1.6" fill="#fff"/>'
        if R.random() < .55:
            k = r * 1.6
            o += (f'<path d="M{x-k:.0f},{y:.0f} H{x+k:.0f} M{x:.0f},{y-k:.0f} V{y+k:.0f}" stroke="#e0f7ff" stroke-width=".8" opacity=".55"/>')
    return o


def nebula_bg(w=1920, h=1080, seed=9):
    """Gercek uzay hissi: yogun yildiz alani + turbulans bulutlari (mor/pembe, cyan, mavi) + parlak yildizlar."""
    R = random.Random(seed)
    def cloud(uid, cx, cy, rx, ry, rgb, freq, sd, k=2.4, c=.78):
        return (f'<defs><filter id="f{uid}" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="{freq}" numOctaves="5" seed="{sd}"/>'
                f'<feColorMatrix type="matrix" values="0 0 0 0 {rgb[0]}  0 0 0 0 {rgb[1]}  0 0 0 0 {rgb[2]}  {k} 0 0 0 -{c}"/></filter>'
                f'<radialGradient id="g{uid}"><stop offset="0" stop-color="#fff"/><stop offset=".55" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#000"/></radialGradient>'
                f'<mask id="m{uid}"><ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#g{uid})"/></mask></defs>'
                f'<rect width="{w}" height="{h}" filter="url(#f{uid})" mask="url(#m{uid})"/>')
    o = (f'<defs><radialGradient id="bgn" cx="50%" cy="45%" r="80%"><stop offset="0" stop-color="#0b0820"/><stop offset="1" stop-color="#03020a"/></radialGradient></defs>'
         f'<rect width="{w}" height="{h}" fill="url(#bgn)"/>')
    o += cloud("a", w * .78, h * .26, w * .5, h * .55, (.82, .22, .95), "0.0032 0.0055", seed, 2.6, .80)
    o += cloud("b", w * .2, h * .82, w * .52, h * .5, (.13, .83, .93), "0.0045 0.0075", seed + 3, 2.4, .86)
    o += cloud("c", w * .5, h * .5, w * .55, h * .6, (.36, .34, 1.0), "0.0028 0.0048", seed + 7, 2.0, .82)
    o += cloud("d", w * .08, h * .12, w * .32, h * .4, (.95, .35, .70), "0.006 0.009", seed + 11, 2.2, .88)
    o += _stars(R, w, h, 1700) + _bright(R, w, h, 26, "n")
    return o


def gece_bg(w=1920, h=1080, seed=4):
    """Cyan Gece: karanlik gece gokyuzu; seyrek ince yildizlar, soluk Samanyolu seridi, ufukta cyan isik."""
    R = random.Random(seed)
    o = (f'<defs><linearGradient id="gk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#02040a"/><stop offset=".7" stop-color="#050a16"/>'
         f'<stop offset="1" stop-color="#07101f"/></linearGradient>'
         f'<radialGradient id="uf" cx="50%" cy="108%" r="70%"><stop offset="0" stop-color="#22d3ee" stop-opacity=".22"/><stop offset=".5" stop-color="#0e7490" stop-opacity=".08"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>'
         f'<filter id="bl"><feGaussianBlur stdDeviation="38"/></filter></defs>'
         f'<rect width="{w}" height="{h}" fill="url(#gk)"/><rect width="{w}" height="{h}" fill="url(#uf)"/>'
         f'<path filter="url(#bl)" d="M{w*.25},{h*1.1} Q{w*.6},{h*.55} {w*1.05},{h*-.05} L{w*1.1},{h*.2} Q{w*.7},{h*.8} {w*.45},{h*1.15}Z" fill="#7dd3fc" opacity=".11"/>')
    o += _stars(R, w, h, 1100, ("#ffffff", "#bfe9ff", "#dbeafe")) + _bright(R, w, h, 7, "g")
    return o


for _n, _b in (("nebula.svg", nebula_bg()), ("gece.svg", gece_bg())):
    open(os.path.join(D, _n), "w", encoding="utf-8").write(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">' + _b + "</svg>")
# 0 uygulama arka plani (tam ekran Samanyolu)
open(os.path.join(D, "galaksi.svg"), "w", encoding="utf-8").write(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">'
    + galaxy("g", 1920, 1080, seed=17, density=.9) + "</svg>")
# 1 cekirdek isaret (seffaf)
svg("cyan-logo.svg", 100, 100, mark("m"))
# 2 uygulama simgesi
ic = (f'<defs><clipPath id="cl"><rect width="512" height="512" rx="116"/></clipPath></defs><g clip-path="url(#cl)">'
      + galaxy("i", 512, 512, seed=3, consts=False, density=.7) + halo("i", 256, 256, 230) + place(256, 256, 400, mark("i")) +
      '</g><rect x="1.5" y="1.5" width="509" height="509" rx="115" fill="none" stroke="#67e8f9" stroke-opacity=".25" stroke-width="3"/>')
svg("cyan-simge.svg", 512, 512, ic)
# 3 GitHub banner
W, H = 1500, 500
b = galaxy("b", W, H, seed=11) + halo("b", 250, 250, 260) + place(250, 250, 330, mark("b"))
b += (f'<text x="470" y="270" fill="#eef7ff" font-size="150" font-weight="700" letter-spacing="-3">Cyan</text>'
      f'<text x="476" y="335" fill="#94a9cc" font-size="36">Kendi araçların, kendi evrenin</text>')
svg("banner-cyan.svg", W, H, b)
# 4 Cyan Ders banner
b = galaxy("d", W, H, seed=21) + halo("d", 250, 250, 260) + place(250, 250, 330, mark("d", "play"))
b += (f'<text x="470" y="262" fill="#eef7ff" font-size="128" font-weight="700" letter-spacing="-2">Cyan Ders</text>'
      f'<text x="476" y="330" fill="#94a9cc" font-size="34">Derslerin, senin ritminde.</text>')
svg("banner-cyan-ders.svg", W, H, b)
# 5 afis
W2, H2 = 1080, 1620
p = galaxy("p", W2, H2, seed=5, density=1.2) + halo("p", 540, 700, 470) + place(540, 700, 600, mark("p"))
p += (f'<text x="540" y="1330" text-anchor="middle" fill="#eef7ff" font-size="150" font-weight="700" letter-spacing="28">CYAN</text>'
      f'<text x="540" y="1400" text-anchor="middle" fill="#94a9cc" font-size="38">Kendi araçların, kendi evrenin</text>')
svg("afis-cyan.svg", W2, H2, p)
# 6 urun ailesi
W3, H3 = 1600, 560
f = galaxy("f", W3, H3, seed=31)
for i, (n, a) in enumerate((("Cyan", "star"), ("Cyan Ders", "play"), ("Cyan Panel", "grid"), ("Cyan Pulse", "pulse"))):
    x = 60 + i * 380
    f += (f'<rect x="{x}" y="60" width="340" height="420" rx="28" fill="#0b1430" fill-opacity=".55" stroke="#7dd3fc" stroke-opacity=".18"/>'
          + halo(f"f{i}", x + 170, 230, 150) + place(x + 170, 230, 230, mark(f"f{i}", a)) +
          f'<text x="{x+170}" y="420" text-anchor="middle" fill="#eef7ff" font-size="40" font-weight="600">{n}</text>')
svg("urun-ailesi.svg", W3, H3, f)
print("Cikti:", os.path.abspath(D))
