#!/usr/bin/env python3
"""Build one game's dex from the shared template.

    python3 tools/build.py <game>            # e.g. redpp, polished-crystal
    python3 tools/build.py --all

Reads games/<game>/{config.json,data.json,footer.html,icons/} and writes
dist/<worker>/public/, ready for `cf deploy public` from dist/<worker>/.
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fill(text, values):
    for k, v in values.items():
        text = text.replace("%%" + k + "%%", str(v))
    assert "%%" not in text.replace("%%%%", ""), "unfilled placeholder"
    return text


def build(game):
    gdir = os.path.join(ROOT, "games", game)
    cfg = json.load(open(os.path.join(gdir, "config.json"), encoding="utf-8"))
    data = json.load(open(os.path.join(gdir, "data.json"), encoding="utf-8"))
    data.setdefault("A", {})
    for key in ("D", "M", "E", "TM", "TU"):
        assert key in data, "data.json is missing " + key
    if any(len(d) > 8 and d[8] for d in data["D"]):
        assert len(cfg["tabs"]) == 4, "games with egg moves need four tab labels"
    footer = open(os.path.join(gdir, "footer.html"), encoding="utf-8").read().strip()

    page_cfg = {"storageKey": cfg["storageKey"], "tabs": cfg["tabs"]}
    values = {
        "TITLE": cfg["title"], "HEADING": cfg["heading"], "SHORT_NAME": cfg["shortName"],
        "ACCENT": cfg["accent"], "ACCENT_DARK": cfg["accentDark"], "FOOTER": footer,
        "ADDRESS": cfg["address"],
        "DATA": json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        "CFG": json.dumps(page_cfg, ensure_ascii=False, separators=(",", ":")),
    }
    tdir = os.path.join(ROOT, "template")
    page = open(os.path.join(tdir, "index.html"), encoding="utf-8").read()
    # Fill the data last so text inside the data is never treated as a placeholder.
    data_text = values.pop("DATA")
    page = fill(page.replace("%%DATA%%", "\0DATA\0"), values).replace("\0DATA\0", data_text)

    sw = fill(open(os.path.join(tdir, "sw.js"), encoding="utf-8").read(),
              {"CACHE_PREFIX": cfg["cachePrefix"], "VERSION": "v" + str(cfg["version"]), "APP_NAME": cfg["appName"]})

    man = json.load(open(os.path.join(tdir, "manifest.webmanifest"), encoding="utf-8"))
    man.update({"name": cfg["appName"], "short_name": cfg["shortName"], "description": cfg["description"],
                "theme_color": cfg["accent"]})

    out = os.path.join(ROOT, "dist", cfg["worker"], "public")
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(os.path.join(gdir, "icons"), os.path.join(out, "icons"))
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(page)
    open(os.path.join(out, "sw.js"), "w", encoding="utf-8").write(sw)
    with open(os.path.join(out, "manifest.webmanifest"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("built", game, "v" + str(cfg["version"]), "->", os.path.relpath(out, ROOT),
          "(%d Pokémon, %d KB)" % (len(data["D"]), len(page.encode()) // 1024))


if __name__ == "__main__":
    games = sorted(os.listdir(os.path.join(ROOT, "games"))) if sys.argv[1:] == ["--all"] else sys.argv[1:]
    if not games:
        sys.exit(__doc__)
    for g in games:
        build(g)
