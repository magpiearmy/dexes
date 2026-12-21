from PIL import Image, ImageDraw
import sys
out = sys.argv[1]
def draw(size, pad):
    S = 1024
    im = Image.new("RGB", (S, S), "#1d5fa6")
    d = ImageDraw.Draw(im)
    c = S / 2
    r = S * (0.5 - pad)
    # gem: top table + crown + pavilion
    top_y, mid_y, bot_y = c - r * 0.62, c - r * 0.18, c + r * 0.78
    tl, tr = c - r * 0.42, c + r * 0.42
    ml, mr = c - r * 0.82, c + r * 0.82
    gem = [(tl, top_y), (tr, top_y), (mr, mid_y), (c, bot_y), (ml, mid_y)]
    d.polygon(gem, fill="#eaf4ff", outline="#0e2f55", width=int(S * 0.018))
    # facets
    d.polygon([(tl, top_y), (c - r * 0.14, mid_y), (ml, mid_y)], fill="#b9dafc")
    d.polygon([(tr, top_y), (c + r * 0.14, mid_y), (mr, mid_y)], fill="#8cc0f5")
    d.polygon([(c - r * 0.14, mid_y), (c, bot_y), (ml, mid_y)], fill="#cfe6ff")
    d.polygon([(c + r * 0.14, mid_y), (c, bot_y), (mr, mid_y)], fill="#6fa9e8")
    w = int(S * 0.012)
    for a, b in [((tl, top_y), (c - r * 0.14, mid_y)), ((tr, top_y), (c + r * 0.14, mid_y)), ((ml, mid_y), (mr, mid_y)),
                 ((c - r * 0.14, mid_y), (c, bot_y)), ((c + r * 0.14, mid_y), (c, bot_y))]:
        d.line([a, b], fill="#0e2f55", width=w)
    d.polygon(gem, outline="#0e2f55", width=int(S * 0.02))
    return im.resize((size, size), Image.LANCZOS)
draw(192, 0.12).save(out + "/icon-192.png")
draw(512, 0.12).save(out + "/icon-512.png")
draw(512, 0.22).save(out + "/icon-512-maskable.png")
