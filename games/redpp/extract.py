#!/usr/bin/env python3
"""Extract Pokémon Red++ data for the movesets dex.

    python3 -I games/redpp/extract.py <red++ source dir> games/redpp/data.json [hard]

Reads the Red++ (pokered-based) disassembly. Everything that the source states
directly is computed here. Wording that the source can't give us (move effect
descriptions, how gifts and one-off encounters are obtained, friendly area
names) comes from curated.json next to this script.
"""
import json
import os
import re
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
from dexlib import catch_row  # noqa: E402
from collections import OrderedDict, defaultdict

SRC = sys.argv[1]
OUT = sys.argv[2]
HARD = len(sys.argv) > 3 and sys.argv[3] == "hard"
HERE = os.path.dirname(os.path.abspath(__file__))
CUR = json.load(open(os.path.join(HERE, "curated.json"), encoding="utf-8"))


def P(*a):
    return os.path.join(SRC, *a)


def pre(path):
    """Lines of an asm file with the Normal/Hard ROM blocks resolved."""
    out, stack, active = [], [], True
    for raw in open(path, encoding="utf-8", errors="replace"):
        s = raw.split(";")[0].strip()
        m = re.match(r'^IF\s+(!?)DEF\((\w+)\)', s, re.I)
        if m:
            cond = (m.group(2) == "_HARD" and HARD) != (m.group(1) == "!")
            stack.append((active, cond))
            active = active and cond
            continue
        if re.match(r'^ELSE\b', s, re.I) and stack:
            parent, cond = stack[-1]
            active = parent and not cond
            continue
        if re.match(r'^ENDC\b', s, re.I) and stack:
            active = stack.pop()[0]
            continue
        if active:
            out.append(raw.rstrip("\n"))
    return out


def code(l):
    q = False
    for i, c in enumerate(l):
        if c == '"':
            q = not q
        elif c == ";" and not q:
            return l[:i].strip()
    return l.strip()


def comment(l):
    return l.split(";", 1)[1].strip() if ";" in l else ""


def consts(path):
    names = []
    for l in pre(path):
        m = re.match(r'^\s*const\s+(\w+)', code(l))
        if m:
            names.append(m.group(1))
    return names


def strings(path):
    out = []
    for l in pre(path):
        m = re.match(r'^\s*db\s+"(.*)"', l)
        if m:
            out.append(m.group(1).split("@")[0].replace("_", " "))
    return out


TYPE = {"NORMAL": "Normal", "FIGHTING": "Fighting", "FLYING": "Flying", "POISON": "Poison", "GROUND": "Ground",
        "ROCK": "Rock", "BUG": "Bug", "GHOST": "Ghost", "STEEL": "Steel", "FIRE": "Fire", "WATER": "Water",
        "GRASS": "Grass", "ELECTRIC": "Electric", "PSYCHIC": "Psychic", "ICE": "Ice", "DRAGON": "Dragon",
        "DARK": "Dark", "FAIRY": "Fairy", "UNK_TYPE": "???"}

# ------------------------------------------------------------------- species
SPC = consts(P("constants/pokemon_constants.asm"))
NAMES = strings(P("text/monster_names.asm"))
bs_files = [re.search(r'baseStats/(\w+)\.asm', l).group(1) for l in pre(P("data/base_stats.asm")) if "INCLUDE" in l]
assert len(bs_files) == len(SPC), (len(bs_files), len(SPC))


MISPLACED = []


def base(fname):
    lines = [code(l) for l in pre(P("data/baseStats", fname + ".asm"))]
    dbs = [l[3:].strip() for l in lines if l.startswith("db ")]
    # tmlearn / m_tutor: each line is one byte covering 8 numbers; a number sets bit (n-1) % 8 of
    # that line's byte, so what the ROM gets is line*8 + (n-1)%8 + 1 (even if the source wrote
    # a number belonging to another byte).
    got = {"tmlearn": [], "m_tutor": []}
    line = {"tmlearn": 0, "m_tutor": 0}
    intended = []
    for c in lines:
        m = re.match(r'(tmlearn|m_tutor)\s+(.*)', c)
        if not m:
            continue
        kind = m.group(1)
        for x in m.group(2).split(","):
            n = int(x)
            if n:
                got[kind].append(line[kind] * 8 + (n - 1) % 8 + 1)
                if got[kind][-1] != n:
                    intended.append((kind, n, got[kind][-1]))
        line[kind] += 1
    tm, tu = got["tmlearn"], got["m_tutor"]
    if intended:
        MISPLACED.append((fname, intended))
    t1, t2 = TYPE[dbs[6]], TYPE[dbs[7]]
    return {"stats": [int(x) for x in dbs[1:6]], "types": [t1] + ([t2] if t2 != t1 else []),
            "catch": int(dbs[8]), "tm": sorted(set(tm)), "tu": sorted(set(tu))}


# ------------------------------------------------------------------- moves
MC = consts(P("constants/move_constants.asm"))
move_rows = [code(l) for l in pre(P("data/moves.asm")) if re.match(r'^move\s+\w', code(l))]
move_names = strings(P("text/move_names.asm"))
cats = [m.group(1) for m in (re.match(r'^\s*db\s+(PHYSICAL|SPECIAL|OTHER_M)', l)
                             for l in pre(P("engine/battle/physical_special_split.asm"))) if m][1:]
# Priority: the moves checked before the speed comparison in core.asm go first; Counter goes last.
core = open(P("engine/battle/core.asm"), encoding="utf-8").read()
PRIO = {m: 1 for m in re.findall(r'cp\s+(\w+)\s*\n\s*jr\s+(?:z,\s*\.PriorityMoveUsed|nz,\s*\.playerDidNotUsePriorityMove)', core)}
PRIO["COUNTER"] = -1

ALL_MOVES = OrderedDict()
for i, row in enumerate(move_rows):
    a = [x.strip() for x in re.sub(r'^move\s+', '', row).split(",")]
    k = MC[i]
    ALL_MOVES[k] = {"name": move_names[i], "effect": a[1], "power": int(a[2]), "type": TYPE[a[3]],
                    "acc": int(a[4]), "pp": int(a[5]),
                    "cat": {"PHYSICAL": "Physical", "SPECIAL": "Special", "OTHER_M": "Status"}[cats[i]],
                    "prio": PRIO.get(k, 0)}

# ------------------------------------------------------------------- TMs / tutors
TMS, n = [], 0
for l in pre(P("data/tms.asm")):
    m = re.match(r'^\s*db\s+(\w+)', code(l))
    if m and m.group(1) != "0":
        n += 1
        if m.group(1) in CUR["tm_exclude"]:
            continue
        tag = "TM%02d" % n if n <= CUR["num_tms"] else "HM%02d" % (n - CUR["num_tms"])
        TMS.append([tag, m.group(1), CUR["tm_location_overrides"].get(m.group(1), comment(l))])
TUS = []
for l in pre(P("data/move_tutors.asm")):
    m = re.match(r'^\s*db\s+(\w+)', code(l))
    if m and m.group(1) != "0":
        TUS.append([m.group(1), CUR["tutor_location_overrides"].get(m.group(1), comment(l))])

# ------------------------------------------------------------------- learnsets and evolutions
ptrs = [code(l).split()[1] for l in pre(P("data/evos_moves.asm")) if code(l).startswith("dw ")]
blocks, cur, part = {}, None, None
for l in pre(P("data/evos_moves.asm")):
    c = code(l)
    m = re.match(r'^(\w+_EvosMoves):', c)
    if m:
        cur, part = m.group(1), "evo"
        blocks[cur] = {"evo": [], "lv": []}
        continue
    if not cur or not c.startswith("db "):
        continue
    a = [x.strip() for x in c[3:].split(",")]
    if a == ["0"]:
        if part == "evo":
            part = "lv"
        else:
            cur = None
        continue
    if part == "evo":
        blocks[cur]["evo"].append(a)
    else:
        blocks[cur]["lv"].append((int(a[0]), a[1]))


def item_name(c):
    return " ".join(w.capitalize() for w in c.split("_"))


def map_name(c):
    return CUR["map_names"].get(c) or " ".join(w.capitalize() for w in c.split("_"))


def evo_text(ev):
    """(into-text, from-text, target constant, merge key)"""
    t = ev[0]
    if t == "EV_LEVEL":
        return "Lv " + ev[1], "Level up at Lv " + ev[1], ev[2]
    if t == "EV_ITEM":
        it = item_name(ev[1])
        return it, "Use " + ("an " if it[0] in "AEIOU" else "a ") + it, ev[3]
    if t == "EV_TRADE":
        return "Trade", "Trade", ev[2]
    if t == "EV_MAP":
        w = CUR["evo_map_text"].get(ev[1], "Level up at " + map_name(ev[1]))
        return w, w, ev[2]
    if t == "EV_MOVE":
        mv = ALL_MOVES[ev[1]]["name"]
        return "Knows " + mv, "Level up while knowing " + mv, ev[2]
    if t == "EV_TYROGUE":
        w = {"ATK_HIGHER": "Attack > Defense", "DEF_HIGHER": "Defense > Attack", "BOTH_EQUAL": "Attack = Defense"}[ev[2]]
        return "Lv " + ev[1] + ", " + w, "Level up at Lv " + ev[1] + " (" + w + ")", ev[3]
    raise SystemExit("unknown evolution " + str(ev))


# ------------------------------------------------------------------- entries
ENT = []
for i, (sp, fname) in enumerate(zip(SPC, bs_files)):
    e = dict(base(fname), sp=sp, name=CUR["name_overrides"].get(NAMES[i], NAMES[i]))
    b = blocks[ptrs[i]]
    e["lv"], e["evo"] = b["lv"], b["evo"]
    ENT.append(e)
IDX = {e["sp"]: k for k, e in enumerate(ENT)}
ROWS = defaultdict(list)          # species index -> [(label, text)]
EVO_INTO = defaultdict(list)
EVO_FROM = defaultdict(list)
for k, e in enumerate(ENT):
    for ev in e["evo"]:
        into, frm, tgt = evo_text(ev)
        t = IDX[tgt]
        if into + " → " + ENT[t]["name"] not in EVO_INTO[k]:
            EVO_INTO[k].append(into + " → " + ENT[t]["name"])
        if e["name"] + ": " + frm not in EVO_FROM[t]:
            EVO_FROM[t].append(e["name"] + ": " + frm)

# ------------------------------------------------------------------- wild encounters
MAPS = [m.group(1) for m in (re.match(r'^\s*mapconst\s+(\w+)', l) for l in pre(P("constants/map_constants.asm"))) if m]
SLOTS = [51, 51, 39, 25, 25, 25, 13, 13, 11, 3]  # out of 256, from the encounter slot table


def mon_lists(path):
    """label -> {"grass": [(lv, sp)], "water": [...]} for a wildPokemon file."""
    res, cur, kind = {}, None, None
    for l in pre(path):
        c = code(l)
        m = re.match(r'^(\w+):$', c)
        if m:
            cur = m.group(1)
            res[cur] = {"grass": [], "water": []}
            kind = "grass"   # lists without section comments (rods) count as one list
            continue
        if not cur:
            continue
        if "Grass Mons" in l:
            kind = "grass"
        elif "Water Mons" in l:
            kind = "water"
        mm = re.match(r'^db\s+(\d+)\s*,\s*(\w+)$', c)
        if mm and kind:
            res[cur][kind].append((int(mm.group(1)), mm.group(2)))
    return res


LISTS = {}
for f in sorted(os.listdir(P("data/wildPokemon"))):
    LISTS.update(mon_lists(P("data/wildPokemon", f)))
wptr = [code(l).split()[1] for l in pre(P("data/wild_mons.asm")) if code(l).startswith("dw ")]

LOC = defaultdict(lambda: defaultdict(OrderedDict))  # method -> species -> area -> {"lv": set, "p": float}
for mi, lab in enumerate(wptr):
    if lab == "NoMons" or mi >= len(MAPS):
        continue
    area = map_name(MAPS[mi])
    for kind, meth in (("grass", "Wild grass/cave"), ("water", "Surf")):
        for j, (lv, sp) in enumerate(LISTS[lab][kind]):
            a = LOC[meth][sp].setdefault(area, {"lv": set(), "p": 0.0})
            a["lv"].add(lv)
            a["p"] += SLOTS[j] / 256 * 100


def pct(x):
    return "%.1f%%" % x


def lvtext(lvs):
    lo, hi = min(lvs), max(lvs)
    return "Lv " + (str(lo) if lo == hi else "%d–%d" % (lo, hi))


def joined(areas):
    """[(area, levels, pct)] -> 'A, B (Lv 3–5, 20.0%); C (...)' grouped by identical description,
    ordered by lowest level."""
    groups = OrderedDict()
    for area, lvs, p in areas:
        d = (min(lvs), max(lvs), round(p, 1))
        groups.setdefault(d, []).append(area)
    order = sorted(groups, key=lambda d: (d[0], d[1], d[2]))
    return "; ".join(", ".join(groups[d]) + " (" + lvtext({d[0], d[1]}) + ", " + pct(d[2]) + ")" for d in order)


for meth in ("Wild grass/cave", "Surf"):
    for sp, areas in LOC[meth].items():
        ROWS[IDX[sp]].append((meth, joined([(a, v["lv"], v["p"]) for a, v in areas.items()])))

# old and good rods: one list each, used everywhere (old rod: a second list on the sea routes)
for meth, labels in CUR["rods"].items():
    rod_lists = mon_lists(P("data", labels["file"]))
    for lab, area in labels["lists"].items():
        mons = rod_lists[lab]["grass"]
        by = OrderedDict()
        for lv, sp in mons:
            by.setdefault(sp, []).append(lv)
        for sp, lvs in by.items():
            ROWS[IDX[sp]].append((meth, area + " (" + lvtext(lvs) + ", " + pct(len(lvs) / len(mons) * 100) + ")"))

# super rod: per fishing group, every map using it
groups = OrderedDict()
for l in pre(P("data/super_rod.asm")):
    m = re.match(r'^\s*dbw\s+(\w+),\s*(\w+)', code(l))
    if m:
        groups.setdefault(m.group(2), []).append(map_name(m.group(1)))
gtext = open(P("data/super_rod.asm"), encoding="utf-8").read()
for g in sorted(groups, key=lambda g: int(re.sub(r'\D', '', g))):
    body = gtext.split(g + ":")[1].split("FishingGroup")[0]
    mons = [(int(a), b) for a, b in re.findall(r'db\s+(\d+)\s*,\s*(\w+)', body)]
    by = OrderedDict()
    for lv, sp in mons:
        by.setdefault(sp, []).append(lv)
    for sp, lvs in by.items():
        ROWS[IDX[sp]].append(("Super Rod", ", ".join(groups[g]) + " (" + lvtext(lvs) + ", " + pct(len(lvs) / len(mons) * 100) + ")"))

# headbutt: per tree list, every map that uses it (plus forest maps from curated.json)
hb = open(P("engine/overworld/headbutt.asm"), encoding="utf-8").read()
rates = [int(x, 16) for x in re.findall(r'db\s+\$([0-9A-Fa-f]{2}),\s*\$[0-9A-Fa-f]{2}', hb)]
tslots = [rates[0] + 1] + [rates[i] - rates[i - 1] for i in range(1, len(rates))]
tree_maps = OrderedDict()
tree_lists = {}
cur = None
for l in pre(P("data/wildPokemon/tree_mons.asm")):
    c = code(l)
    m = re.match(r'^dw\s+(TreeMons\d+)', c)
    if m:
        name = comment(l).strip()
        if name in MAPS:
            tree_maps.setdefault(m.group(1), []).append(map_name(name))
        continue
    m = re.match(r'^(TreeMons\d+):$', c)
    if m:
        cur = m.group(1)
        tree_lists[cur] = []
        continue
    m = re.match(r'^db\s+(\d+)\s*,\s*(\w+)$', c)
    if m and cur:
        tree_lists[cur].append((int(m.group(1)), m.group(2)))
for t, extra in CUR["headbutt_extra_maps"].items():
    tree_maps.setdefault(t, []).extend(extra)
for t in sorted(tree_lists, key=lambda t: int(t[8:])):
    if t not in tree_maps:   # lists no map uses
        continue
    by = OrderedDict()
    for j, (lv, sp) in enumerate(tree_lists[t]):
        a = by.setdefault(sp, {"lv": set(), "p": 0.0})
        a["lv"].add(lv)
        a["p"] += tslots[j] / 256 * 100
    for sp, a in by.items():
        ROWS[IDX[sp]].append(("Headbutt trees", ", ".join(tree_maps.get(t, [])) + " (" + lvtext(a["lv"]) + ", " + pct(a["p"]) + ")"))

# statics come from curated.json (they're scattered through map objects and scripts)
for nm, text in CUR["static"].items():
    ROWS[[k for k, e in enumerate(ENT) if e["name"] == nm][0]].append(("Static", text))

# gifts and Game Corner prizes
prize_lv = dict((a, int(b)) for a, b in re.findall(r'db\s+(\w+),\s*(\d+)', open(P("data/prize_mon_levels.asm")).read()))
ptxt = open(P("data/prizes.asm"), encoding="utf-8").read()
PRIZE = {}
for k in ("1", "2"):
    ents = re.findall(r'db\s+(\w+)', ptxt.split("PrizeMenuMon%sEntries:" % k)[1].split('db "@"')[0])
    costs = re.findall(r'coins\s+(\d+)', ptxt.split("PrizeMenuMon%sCost:" % k)[1].split('db "@"')[0])
    for sp, c in zip(ents, costs):
        PRIZE[sp] = "Game Corner prize (Lv %d, %s coins)" % (prize_lv[sp], "{:,}".format(int(c)))
for k, e in enumerate(ENT):
    g = CUR["gifts"].get(e["name"])
    p = PRIZE.get(e["sp"])
    if g:
        ROWS[k].append(("Gift / prize", g.replace("{prize}", p or "")))
    elif p:
        ROWS[k].append(("Gift / prize", p))

# in-game trades
for l in pre(P("data/trades.asm")):
    m = re.match(r'^\s*db\s+(\w+),\s*(\w+),\s*\d+,\s*"([^@"]*)', l)
    if m:
        where = comment(l).split(" - ")[0].strip()
        where = CUR["place_fixes"].get(where, where)
        give = ENT[IDX[m.group(1)]]["name"]
        art = "an " if give[0] in "AEIOU" else "a "
        ROWS[IDX[m.group(2)]].append(("Trade", where + ": give " + art + give + " (nickname “" + m.group(3) + "”)"))

# Day-Care: a family's egg is its first stage; babies and legendaries can't breed
blist = [m.group(1) for m in (re.match(r'^\s*db\s+(\w+)', code(l)) for l in pre(P("data/breeding_list.asm"))) if m]
nob = set(re.findall(r'db\s+([A-Z_]+)', open(P("data/no_breed_list.asm")).read())) | \
      set(re.findall(r'db\s+([A-Z_]+)', open(P("data/babymon_list.asm")).read()))
fam = OrderedDict()
for k, egg in enumerate(blist[:len(ENT)]):
    if ENT[k]["sp"] not in nob:
        fam.setdefault(egg, []).append(ENT[k]["name"])
DAYCARE = {}
for egg, members in fam.items():
    lst = members[0] if len(members) == 1 else ", ".join(members[:-1]) + " or " + members[-1]
    DAYCARE[IDX[egg]] = "Leave " + lst + " with the Day-Care Man’s Ditto; the egg hatches at Lv 5"




ORDER = ["Wild grass/cave", "Surf", "Old Rod", "Good Rod", "Super Rod", "Headbutt trees", "Static", "Gift / prize", "Trade"]
CATCHABLE = {"Wild grass/cave", "Surf", "Old Rod", "Good Rod", "Super Rod", "Headbutt trees", "Static"}
D = []
for k, e in enumerate(ENT):
    rows = sorted(ROWS[k], key=lambda r: ORDER.index(r[0]))
    g = [list(r) for r in rows]
    g += [["Evolves from", f] for f in EVO_FROM[k]]
    if k in DAYCARE:
        g.append(["Day-Care", DAYCARE[k]])
    if any(r[0] in CATCHABLE for r in rows):
        g.append(catch_row(e["catch"]))
    tm = [n for n in e["tm"] if n <= len(TMS)]
    D.append([e["name"], e["types"], e["stats"], EVO_INTO[k], ",".join("%d:%s" % x for x in e["lv"]), g, tm, e["tu"]])

# Moves: level-up moves alphabetically, then TM/HM-only and tutor-only moves in list order.
used = sorted({m for e in ENT for _, m in e["lv"]})
used += [t[1] for t in TMS if t[1] not in used]
used += [t[0] for t in TUS if t[0] not in used]
EFF = []
M = OrderedDict()
for k in used:
    mv = ALL_MOVES[k]
    desc = CUR["move_effect_overrides"].get(k, CUR["effects"].get(mv["effect"], ""))
    if desc not in EFF:
        EFF.append(desc)
    M[k] = [mv["name"], mv["type"], mv["cat"], mv["power"], mv["acc"], mv["pp"], EFF.index(desc), mv["prio"]]
missing = sorted({ALL_MOVES[k]["effect"] for k in M} - set(CUR["effects"]))
if missing:
    print("warning: no description for effects", missing)
json.dump({"D": D, "M": M, "E": EFF, "TM": TMS, "TU": TUS, "A": {}}, open(OUT, "w", encoding="utf-8"),
          ensure_ascii=False, separators=(",", ":"))
for f, x in MISPLACED:
    print("note: %s lists %s" % (f, ", ".join("%s %d (the ROM gets %d)" % (k, n, g) for k, n, g in x)))
print("entries", len(D), "moves", len(M), "bytes", os.path.getsize(OUT))
