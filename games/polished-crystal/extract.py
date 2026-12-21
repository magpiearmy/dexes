#!/usr/bin/env python3
"""Extract Pokémon Polished Crystal data for the movesets dex.

    python3 -I games/polished-crystal/extract.py <polishedcrystal source dir> games/polished-crystal/data.json [faithful]

Reads the Polished Crystal disassembly (standard build unless "faithful" is given).
"""
import glob
import json
import os
import re
import sys
from collections import OrderedDict, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
from dexlib import catch_row  # noqa: E402

SRC = sys.argv[1]
OUT = sys.argv[2]
FLAGS = {"FAITHFUL"} if len(sys.argv) > 3 and sys.argv[3] == "faithful" else set()


def P(*a):
    return os.path.join(SRC, *a)


def pre(path):
    """Read an asm file, resolving `if DEF(X)` / `if !DEF(X)` blocks; drop comments."""
    out = []
    stack = []  # each: [active_now, any_taken, parent_active, known]
    active = True
    for raw in open(path, encoding="utf-8"):
        line = raw.rstrip("\n")
        s = line.split(";")[0].strip() if not line.strip().startswith(("text", "next", "line", "cont", "para", "li ", "rawchar")) and '"' not in line else line.strip()
        m = re.match(r'^(el)?if\s+(!?)DEF\((\w+)\)\s*$', s)
        if m and not m.group(1):
            cond = (m.group(3) in FLAGS) != (m.group(2) == "!")
            stack.append([active and cond, cond, active, True])
            active = active and cond
            continue
        if re.match(r'^if\b', s):
            stack.append([active, True, active, False])
            continue
        if s == "else" and stack:
            top = stack[-1]
            if top[3]:
                top[0] = top[2] and not top[1]
                top[1] = True
                active = top[0]
            continue
        if s == "endc" and stack:
            top = stack.pop()
            active = top[2]
            continue
        if active:
            out.append(line)
    return out


def code(line):
    """Strip a comment (outside strings)."""
    q = False
    for i, c in enumerate(line):
        if c == '"':
            q = not q
        elif c == ";" and not q:
            return line[:i].strip()
    return line.strip()


def comment(line):
    q = False
    for i, c in enumerate(line):
        if c == '"':
            q = not q
        elif c == ";" and not q:
            return line[i + 1:].strip()
    return ""


def args(s):
    return [a.strip() for a in s.split(",")]


# ---------------------------------------------------------------- constants
def consts(path):
    """Ordered constant names from a const_def file (first const_def block onward)."""
    names = []
    for l in pre(path):
        c = code(l)
        m = re.match(r'^const\s+(\w+)', c)
        if m:
            names.append(m.group(1))
        elif re.match(r'^const_skip', c):
            names.append(None)
    return names


TYPE_NAMES = {"NORMAL": "Normal", "FIGHTING": "Fighting", "FLYING": "Flying", "POISON": "Poison", "GROUND": "Ground",
              "ROCK": "Rock", "BUG": "Bug", "GHOST": "Ghost", "STEEL": "Steel", "FIRE": "Fire", "WATER": "Water",
              "GRASS": "Grass", "ELECTRIC": "Electric", "PSYCHIC": "Psychic", "ICE": "Ice", "DRAGON": "Dragon",
              "DARK": "Dark", "FAIRY": "Fairy", "UNKNOWN_T": "???"}
CAT = {"PHYSICAL": "Physical", "SPECIAL": "Special", "STATUS": "Status"}


def textblocks(path):
    """label -> joined text for text/next/line/cont blocks (several labels may share one block)."""
    res = {}
    pending = []
    cur = None
    for l in pre(path):
        c = l.strip()
        m = re.match(r'^(\w+):\s*(.*)$', c)
        if m and not c.startswith(("text", "next")):
            lab, rest = m.group(1), m.group(2)
            if cur is not None and cur[1]:
                pending = []
            pending.append(lab)
            cur = None
            rm = re.match(r'rawchar\s+"(.*)"', rest)
            if rm:
                for p in pending:
                    res[p] = rm.group(1).split("@")[0]
                pending = []
            continue
        m = re.match(r'^(text|next|line|cont|para)\s+"(.*)"', c)
        if m:
            if cur is None:
                cur = [list(pending), []]
                pending = []
            cur[1].append(m.group(2))
            continue
        if c.startswith("done") and cur:
            t = ""
            for part in cur[1]:
                if t and not t.endswith("-"):
                    t += " "
                elif t.endswith("-") and part and part[0].islower():
                    t = t[:-1]
                t += part
            for lab in cur[0]:
                res[lab] = t
            cur = None
    return res


def fix_text(s):
    s = s.replace("#", "Poké").replace("'", "’").replace("<PK><MN>", "Pokémon").replace("¯", "")
    return s


# ------------------------------------------------------------------ species
species_consts = consts(P("constants/pokemon_constants.asm"))
# stop at EGG.. include later species
SPC = []
for n in species_consts:
    SPC.append(n)
    if n == "ANNIHILAPE":
        break
# SPC[0] is BULBASAUR (const_def 1), None entries are const_skip (index 0x100)
species_index = {n: i + 1 for i, n in enumerate(SPC) if n}

names_raw = []
for l in pre(P("data/pokemon/names.asm")):
    m = re.search(r'rawchar\s+"(.*)"', l)
    if m:
        names_raw.append(m.group(1).split("@")[0])
SPNAME = {}
for n, i in species_index.items():
    SPNAME[n] = names_raw[i].replace("Mr.Mime", "Mr. Mime").replace("Mr.Rime", "Mr. Rime").replace("Dudunsparc", "Dudunsparce").replace("'", "’")

# base stats include order = BaseData order (species + non-cosmetic variants)
bs_files = []
for l in open(P("data/pokemon/base_stats.asm"), encoding="utf-8"):
    m = re.match(r'\s*INCLUDE "data/pokemon/base_stats/(\w+)\.asm"', l)
    if m:
        bs_files.append(m.group(1))

ptr_evos = [code(l).split()[1] for l in pre(P("data/pokemon/evos_attacks_pointers.asm")) if code(l).startswith("dw ")]
ptr_eggs = [code(l).split()[1] for l in pre(P("data/pokemon/egg_move_pointers.asm")) if code(l).startswith("dw ")]
assert len(bs_files) == len(ptr_evos), (len(bs_files), len(ptr_evos))

FORM_SUFFIX = {"alolan": ("ALOLAN_FORM", "Alolan"), "galarian": ("GALARIAN_FORM", "Galarian"),
               "hisuian": ("HISUIAN_FORM", "Hisuian"), "paldean": ("PALDEAN_FORM", "Paldean")}


def ability_name_table():
    names = consts(P("constants/ability_constants.asm"))
    tb = textblocks(P("data/abilities/names.asm"))
    labs = [code(l).split()[1] for l in pre(P("data/abilities/names.asm")) if code(l).startswith("dw ")]
    dtb = textblocks(P("data/abilities/descriptions.asm"))
    dlabs = [code(l).split()[1] for l in pre(P("data/abilities/descriptions.asm")) if code(l).startswith("dw ")]
    out = {}
    for i, n in enumerate(names):
        if n and i < len(labs):
            out[n] = (fix_text(tb.get(labs[i], n.title())), fix_text(dtb.get(dlabs[i], "")) if i < len(dlabs) else "")
    return out


ABIL = ability_name_table()

# items
item_consts = consts(P("constants/item_constants.asm"))
item_names = []
for l in pre(P("data/items/names.asm")):
    m = re.match(r'\s*li\s+"(.*)"', l)
    if m:
        item_names.append(m.group(1))
ITEM = {}
# item constants start at NO_ITEM (0) then PARK_BALL... names list begins with Park Ball
ic = [c for c in item_consts]
k0 = ic.index("NO_ITEM") if "NO_ITEM" in ic else 0
for j, nm in enumerate(item_names):
    if j and k0 + j < len(ic) and ic[k0 + j]:
        ITEM[ic[k0 + j]] = fix_text(nm)
ITEM["NO_ITEM"] = ""
for kc in ["LINKING_CORD", "KINGS_ROCK", "THUNDERSTONE", "ODD_SOUVENIR"]:
    assert kc in ITEM, kc


def item_name(c):
    return ITEM.get(c, c.replace("_", " ").title())


def parse_base(fname):
    lines = [code(l) for l in pre(P("data/pokemon/base_stats", fname + ".asm"))]
    lines = [l for l in lines if l]
    d = {}
    dbs = [l for l in lines if l.startswith("db ") or l.startswith("dn ")]
    d["stats"] = [int(x) for x in args(dbs[0][3:])]
    t = args(dbs[1][3:])
    d["types"] = [TYPE_NAMES[t[0]]] + ([TYPE_NAMES[t[1]]] if t[1] != t[0] else [])
    d["catch"] = int(dbs[2][3:])
    it = args(dbs[4][3:])
    if it[0] == "ALWAYS_ITEM_2":
        d["items"] = [item_name(it[1]) + " (always)"]
    elif it[0] == it[1] and it[0] != "NO_ITEM":
        d["items"] = [item_name(it[0]) + " (55%)"]
    else:
        d["items"] = [item_name(it[0]) + " (50%)"] * (it[0] != "NO_ITEM") + [item_name(it[1]) + " (5%)"] * (it[1] != "NO_ITEM")
    d["items_raw"] = args(dbs[4][3:])
    gh = args(dbs[5][3:])
    d["gender"] = gh[0]
    d["hatch"] = gh[1]
    eg = args([l for l in lines if l.startswith("dn ")][1][3:])
    d["egg"] = [e.replace("EGG_", "") for e in eg]
    ab = [l for l in lines if l.startswith("abilities_for")][0]
    a = args(ab[len("abilities_for"):])
    d["abil"] = a[1:]
    tm = [l for l in lines if l.startswith("tmhm")]
    d["tmhm"] = [("PSYCHIC_M" if x == "PSYCHIC" else x) for x in args(tm[0][4:])] if tm and tm[0][4:].strip() else []
    return d


# moves ---------------------------------------------------------------
move_consts = consts(P("constants/move_constants.asm"))
mc = [c for c in move_consts if c]
# NO_MOVE first
assert mc[0] == "NO_MOVE", mc[:3]
moves_list = []
for l in pre(P("data/moves/moves.asm")):
    c = code(l)
    if c.startswith("move "):
        moves_list.append(args(c[5:]))
move_names = []
for l in pre(P("data/moves/names.asm")):
    m = re.match(r'\s*li\s+"(.*)"', l)
    if m:
        move_names.append(m.group(1))
desc_labels = [code(l).split()[1] for l in pre(P("data/moves/descriptions.asm")) if code(l).startswith("dw ")]
desc_tb = textblocks(P("data/moves/descriptions.asm"))
prio = {}
for l in pre(P("data/moves/priorities.asm")):
    c = code(l)
    m = re.match(r'db\s+(\w+),\s*(-?\d+)', c)
    if m and m.group(1) != "NO_MOVE":
        prio[m.group(1)] = int(m.group(2))
MOVES = OrderedDict()
DESCS = []
for i, mv in enumerate(moves_list):
    const = mc[i + 1]
    anim, eff, pw, ty, acc, pp, chance, cat = mv[:8]
    pw = int(pw)
    acc = int(acc)
    chance = int(chance)
    desc = fix_text(desc_tb.get(desc_labels[i], ""))
    if chance and chance < 100:
        desc = (desc + " " if desc else "") + "(" + str(chance) + "% chance)"
    if desc not in DESCS:
        DESCS.append(desc)
    MOVES[const] = [fix_text(move_names[i]), TYPE_NAMES[ty], CAT[cat], pw, acc, int(pp), DESCS.index(desc), prio.get(const, 0)]
assert len(moves_list) == len(move_names), (len(moves_list), len(move_names))

# TM / HM / tutor ------------------------------------------------------
TMS, TUS = [], []
for l in pre(P("data/moves/tmhm_moves.asm")):
    c = code(l)
    m = re.match(r'db\s+(\w+)', c)
    if m and m.group(1) != "0":
        cm = comment(l)
        mm = re.match(r'(TM\d+|HM\d+|MT\d+)\s*\((.*)\)', cm)
        if not mm:
            continue
        tag, loc = mm.group(1), mm.group(2).replace("Natioal", "National").replace("'", "’")
        if tag.startswith("MT"):
            TUS.append([m.group(1), loc])
        else:
            TMS.append([tag, m.group(1), loc])
TMIDX = {x[1]: i + 1 for i, x in enumerate(TMS)}
TUIDX = {x[0]: i + 1 for i, x in enumerate(TUS)}

# evos / attacks ---------------------------------------------------------
EVOS = {}
curlab = None
for l in pre(P("data/pokemon/evos_attacks.asm")):
    c = code(l)
    m = re.match(r'^evos_attacks\s+(\w+)', c)
    if m:
        curlab = [m.group(1) + "EvosAttacks"]
        EVOS[curlab[0]] = {"evo": [], "lv": []}
        continue
    m = re.match(r'^(\w+EvosAttacks):$', c)
    if m and curlab:
        curlab.append(m.group(1))
        EVOS[m.group(1)] = {"evo": [], "lv": []}
        continue
    if curlab is None:
        continue
    if c.startswith("evo_data"):
        for lb in curlab:
            EVOS[lb]["evo"].append(args(c[len("evo_data"):]))
    elif c.startswith("learnset"):
        a = args(c[len("learnset"):])
        for lb in curlab:
            EVOS[lb]["lv"].append((int(a[0]), a[1]))

EGGS = {}
curlab = None
for l in pre(P("data/pokemon/egg_moves.asm")):
    c = code(l)
    m = re.match(r'^(\w+EggSpeciesMoves):', c)
    if m:
        curlab = m.group(1)
        EGGS.setdefault(curlab, [])
        continue
    m = re.match(r'^db\s+(\w+)$', c)
    if m and curlab and m.group(1) != "$ff":
        EGGS[curlab].append(m.group(1))
    if c == "db $ff":
        curlab = None
# egg move labels may be chained (several labels sharing one list)
# handle "Label1:\nLabel2:" by propagating
lab_order = []
for l in pre(P("data/pokemon/egg_moves.asm")):
    m = re.match(r'^(\w+EggSpeciesMoves):', code(l))
    if m:
        lab_order.append(m.group(1))
for i in range(len(lab_order) - 1, -1, -1):
    if not EGGS.get(lab_order[i]) and i + 1 < len(lab_order):
        EGGS[lab_order[i]] = EGGS[lab_order[i + 1]]

# ---------------------------------------------------------------- entries
ENT = []  # list of dicts
KEY = {}  # (SPECIES, FORMNAME or None) -> entry index
base_count = sum(1 for x in SPC if x)
for idx, fname in enumerate(bs_files):
    if fname == "egg":
        continue
    b = parse_base(fname)
    # species constant
    sp, form, label = None, None, None
    if idx < len(SPC):
        sp = SPC[idx]
        if sp is None or sp == "EGG":
            continue
        name = SPNAME[sp]
    else:
        f = fname
        for suf, (fc, adj) in FORM_SUFFIX.items():
            if f.endswith("_" + suf) or ("_" + suf + "_") in f:
                base = f.split("_" + suf)[0]
                extra = f.split("_" + suf)[1].strip("_")
                sp = base.upper()
                form = fc
                name = adj + " " + SPNAME.get(sp, base.title())
                if extra == "fire":
                    form, name = "TAUROS_PALDEAN_FIRE_FORM", "Paldean Tauros (Blaze)"
                elif extra == "water":
                    form, name = "TAUROS_PALDEAN_WATER_FORM", "Paldean Tauros (Aqua)"
                elif sp == "TAUROS":
                    name = "Paldean Tauros (Combat)"
                break
        else:
            if fname == "gyarados":
                sp, form, name = "GYARADOS", "GYARADOS_RED_FORM", "Red Gyarados"
            elif fname == "mewtwo_armored":
                sp, form, name = "MEWTWO", "MEWTWO_ARMORED_FORM", "Armored Mewtwo"
            elif fname == "dudunsparce":
                sp, form, name = "DUDUNSPARCE", "DUDUNSPARCE_THREE_SEGMENT_FORM", "Dudunsparce (Three-Segment)"
            elif fname == "ursaluna_bloodmoon":
                sp, form, name = "URSALUNA", "URSALUNA_BLOODMOON_FORM", "Bloodmoon Ursaluna"
            else:
                raise SystemExit("unknown variant " + fname)
    ev = EVOS[ptr_evos[idx]]
    eg = EGGS.get(ptr_eggs[idx], []) if idx < len(ptr_eggs) else []
    e = dict(b, sp=sp, form=form, name=name, file=fname, evo=ev["evo"], lv=ev["lv"], eggm=eg, idx=idx)
    ENT.append(e)

# Drop variants identical to their plain form (e.g. Red Gyarados, three-segment Dudunsparce)
plain = {e["sp"]: e for e in ENT if e["form"] is None}
keep = []
for e in ENT:
    if e["form"]:
        p = plain[e["sp"]]
        if all(e[k] == p[k] for k in ["stats", "types", "abil", "tmhm", "lv", "eggm"]):
            e["alias_of"] = p
            continue
    keep.append(e)
ALIAS = [e for e in ENT if "alias_of" in e]
ENT = keep

# ordering: New Pokédex order, variants right after their plain form
dex_order = []
for l in pre(P("data/pokemon/dex_order_new.asm")):
    c = code(l)
    m = re.match(r'dp\s+(\w+)', c)
    if m:
        dex_order.append(m.group(1))
dexno = {s: i + 1 for i, s in enumerate(dex_order)}
ENT.sort(key=lambda e: (dexno[e["sp"]], 0 if e["form"] is None else 1, e["idx"]))
for i, e in enumerate(ENT):
    e["i"] = i
    KEY[(e["sp"], e["form"])] = i
for e in ALIAS:
    KEY[(e["sp"], e["form"])] = KEY[(e["sp"], None)]
NAMEOF = {(e["sp"], e["form"]): e["name"] for e in ENT}


def ent_for(sp, form=None):
    """Map a species + form constant to an entry index (cosmetic forms -> plain)."""
    if form:
        form = form.split("|")[-1].strip()
        if form in ("PLAIN_FORM", "NO_FORM", "MALE", "FEMALE"):
            form = None
    if (sp, form) in KEY:
        return KEY[(sp, form)]
    return KEY.get((sp, None))


def nm(sp, form=None):
    k = ent_for(sp, form)
    return ENT[k]["name"] if k is not None else SPNAME.get(sp, sp)



# ================================================================ locations
FIX = {"Mount ": "Mt. ", "Digletts": "Diglett’s", "Dragons Den": "Dragon’s Den", "Pokemon": "Pokémon",
       "Pokecenter": "Pokémon Center", "Poke Center": "Pokémon Center", "Elms Lab": "Elm’s Lab", "Oaks Lab": "Oak’s Lab",
       "Manias House": "Mania’s House", "Players House": "Player’s House", "Day Care": "Day-Care",
       " Ne": " NE", " Nw": " NW", " Se": " SE", " Sw": " SW", "Ss Aqua": "S.S. Aqua", "Tin Tower Roof": "Tin Tower roof", " Of ": " of ", " The ": " the "}


def fixname(s):
    s = re.sub(r'\b(\d+)F\b', r'\1F', s)
    s = re.sub(r'\bB(\d+)f\b', r'B\1F', s)
    s = re.sub(r'\b(\d+)f\b', r'\1F', s)
    for a, b in FIX.items():
        s = s.replace(a, b)
    return s


def mapname(c):
    return fixname(" ".join(w.capitalize() for w in c.split("_")))


def camelname(f):
    s = re.sub(r'(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z][a-z])|(?<=[A-Z])(?=[A-Z][a-z])', " ", f)
    s = re.sub(r'(?<=[0-9]) (?=F\b)', "", s)
    return fixname(s)


LOC = defaultdict(list)  # entry index -> list of (method, area, levels, pct-note, order)
BADGE = "LEVEL_FROM_BADGES"


def lvl(x):
    x = x.replace(" ", "")
    if x.startswith(BADGE):
        off = int(x[len(BADGE):] or 0)
        return ("B", off)
    return int(x)


def add(sp, form, method, area, level, pct, when=None):
    k = ent_for(sp, form)
    if k is None:
        return
    LOC[k].append((method, area, level, pct, when))


def parse_wild(path, kind, method):
    cur = None
    slot = 0
    lines = [code(l) for l in pre(path)]
    for c in lines:
        m = re.match(r'def_(grass|water)_wildmons\s+(\w+)', c)
        if m:
            cur = m.group(2)
            slot = 0
            continue
        if c.startswith("end_"):
            cur = None
            continue
        m = re.match(r'wildmon\s+(.*)', c)
        if m and cur:
            a = args(m.group(1))
            lv, sp, form = a[0], a[1], a[2] if len(a) > 2 else None
            if kind == "grass":
                t, j = divmod(slot, 7)
                pct = [30, 30, 20, 10, 5, 3, 2][j]
                when = ["morning", "day", "night"][t]
            else:
                pct = [60, 30, 10][slot]
                when = None
            add(sp, form, method, mapname(cur), lvl(lv), pct, when)
            slot += 1


parse_wild(P("data/wild/johto_grass.asm"), "grass", "Grass/cave")
parse_wild(P("data/wild/kanto_grass.asm"), "grass", "Grass/cave")
parse_wild(P("data/wild/orange_grass.asm"), "grass", "Grass/cave")
parse_wild(P("data/wild/johto_water.asm"), "water", "Surf")
parse_wild(P("data/wild/kanto_water.asm"), "water", "Surf")
parse_wild(P("data/wild/orange_water.asm"), "water", "Surf")
parse_wild(P("data/wild/swarm_grass.asm"), "grass", "Swarm")
parse_wild(P("data/wild/swarm_water.asm"), "water", "Swarm (Surf)")


def pct_eval(expr):
    e = expr.replace("percent", "* 255 // 100").replace(" ", "")
    # "(65+5)*255//100" style; evaluate safely
    if not re.fullmatch(r'[0-9()+\-*/]+', e):
        raise ValueError(expr)
    return eval(e)


# fishing
fish_groups = []
for l in pre(P("data/wild/fish.asm")):
    c = code(l)
    m = re.match(r'fishgroup\s+(.*)', c)
    if m:
        a = args(m.group(1))
        fish_groups.append(a[2:5])
fish_consts = [c for c in consts(P("constants/map_data_constants.asm")) if c and c.startswith("FISHGROUP_")] or None
if not fish_consts:
    for f in glob.glob(P("constants/*.asm")):
        cs = [c for c in consts(f) if c and c.startswith("FISHGROUP_")]
        if cs:
            fish_consts = cs
            break
fish_consts = [c for c in fish_consts if c != "FISHGROUP_NONE"]
assert len(fish_consts) == len(fish_groups), (fish_consts, len(fish_groups))
fish_tables = defaultdict(list)
labs, last_lab = [], False
for l in pre(P("data/wild/fish.asm")):
    c = code(l)
    if not c:
        continue
    m = re.match(r'^(\.\w+):$', c)
    if m:
        labs = labs + [m.group(1)] if last_lab else [m.group(1)]
        last_lab = True
        continue
    last_lab = False
    m = re.match(r'fishentry\s+(.*)', c)
    if m and labs:
        a = args(m.group(1))
        thr = pct_eval(a[0])
        if len(a) == 4:
            sp, form, lv = a[1], a[2], a[3]
        else:
            sp, form, lv = a[1], None, a[2]
        for lb in labs:
            fish_tables[lb].append((thr, sp, form, lv))
fish_maps = defaultdict(list)
for l in pre(P("data/wild/fishmon_maps.asm")):
    c = code(l)
    m = re.match(r'fishmon_map\s+(\w+),\s*(\w+)', c)
    if m:
        fish_maps[m.group(2)].append(mapname(m.group(1)))
SWARMFISH = {"FISHGROUP_QWILFISH_SWARM": "Qwilfish swarm", "FISHGROUP_REMORAID_SWARM": "Remoraid swarm"}
SWARM_HOME = {"FISHGROUP_QWILFISH_SWARM": "FISHGROUP_QWILFISH", "FISHGROUP_REMORAID_SWARM": "FISHGROUP_REMORAID"}
for gi, gc in enumerate(fish_consts):
    areas = fish_maps.get(gc) or fish_maps.get(SWARM_HOME.get(gc, ""), [])
    if not areas:
        continue
    for rod, lab in zip(["Old Rod", "Good Rod", "Super Rod"], fish_groups[gi]):
        prev = -1
        for thr, sp, form, lv in fish_tables[lab]:
            share = (thr - prev) / 256 * 100
            prev = thr
            meth = rod + (" (" + SWARMFISH[gc] + ")" if gc in SWARMFISH else "")
            for a in areas:
                if sp == "0":
                    add("CORSOLA", None, meth, a, int(lv), share, "morning/day")
                    add("STARYU", None, meth, a, int(lv), share, "evening/night")
                else:
                    add(sp, form, meth, a, int(lv), share)

# headbutt / rock smash
tree_sets = defaultdict(lambda: [[], []])
labs, part, last_lab = [], 0, False
for l in pre(P("data/wild/treemons.asm")):
    c = code(l)
    if not c:
        continue
    m = re.match(r'^(TreeMonSet_\w+):$', c)
    if m:
        labs = labs + [m.group(1)] if last_lab else [m.group(1)]
        last_lab = True
        part = 0
        continue
    last_lab = False
    m = re.match(r'tree_mon\s+(.*)', c)
    if m and labs:
        a = args(m.group(1))
        e = (int(a[0]), a[1], a[2], a[3]) if len(a) == 4 else (int(a[0]), a[1], None, a[2])
        for lb in labs:
            tree_sets[lb][part].append(e)
    elif c == "db -1":
        part += 1
tree_consts = []
for f in glob.glob(P("constants/*.asm")):
    cs = [c for c in consts(f) if c and c.startswith("TREEMON_SET_")]
    if cs:
        tree_consts = cs
        break
tree_labels = [code(l).split()[1] for l in pre(P("data/wild/treemons.asm")) if code(l).startswith("dw ")]
tree_maps = defaultdict(list)
for l in pre(P("data/wild/treemon_maps.asm")):
    m = re.match(r'treemon_map\s+(\w+),\s*(\w+)', code(l))
    if m:
        tree_maps[m.group(2)].append(mapname(m.group(1)))
for i, tc in enumerate(tree_consts):
    if i >= len(tree_labels):
        break
    lab = tree_labels[i]
    meth = "Rock Smash" if tc == "TREEMON_SET_ROCK" else "Headbutt"
    for part, tag in [(0, None), (1, "rare trees")]:
        for pc_, sp, form, lv in tree_sets[lab][part]:
            for a in tree_maps.get(tc, []):
                add(sp, form, meth, a, lvl(lv), pc_, tag)

# bug contest
for l in pre(P("data/wild/bug_contest_mons.asm")):
    m = re.match(r'contest_mon\s+(\d+),\s*(\w+),\s*(\d+),\s*(\d+)', code(l))
    if m:
        add(m.group(2), None, "Bug-Catching Contest", "National Park", (int(m.group(3)), int(m.group(4))), int(m.group(1)))

# hidden grottoes
gr_name = None
gr_slot = 0
gr_level = None
for l in pre(P("data/events/hidden_grottoes/grottoes.asm")):
    c = code(l)
    m = re.match(r'^;\s*HIDDENGROTTO_(\w+)', l.strip())
    if m:
        gr_name = mapname(m.group(1))
        gr_slot = 0
        continue
    m = re.match(r'db\s+\d+,\s*\w+,\s*(.+)$', c)
    if m and gr_name:
        gr_level = lvl(m.group(1))
        continue
    m = re.match(r'dp\s+(\w+)(?:,\s*(\w+))?', c)
    if m and gr_name:
        add(m.group(1), m.group(2), "Hidden Grotto", gr_name, gr_level, [37.5, 37.5, 20, 5][gr_slot])
        gr_slot += 1

# gifts, eggs and one-off encounters in map scripts
SPECIAL = defaultdict(list)  # entry -> [(label, text)]
for f in sorted(glob.glob(P("maps/*.asm"))):
    area = camelname(os.path.basename(f)[:-4])
    for l in pre(f):
        c = code(l)
        m = re.match(r'(givepoke|loadwildmon)\s+(.*)', c)
        if m:
            a = args(m.group(2))
            sp = a[0]
            if re.fullmatch(r'\d+', a[1]):
                form, lv = None, int(a[1])
            else:
                form, lv = a[1], int(a[2])
            k = ent_for(sp, form)
            if k is not None:
                SPECIAL[k].append(("Gift" if m.group(1) == "givepoke" else "Static", area, lv))
            continue
        m = re.match(r'giveegg\s+(\w+)', c)
        if m:
            k = ent_for(m.group(1))
            if k is not None:
                SPECIAL[k].append(("Egg gift", area, None))

# roaming beasts
for sp in ["RAIKOU", "ENTEI"]:
    SPECIAL[ent_for(sp)].append(("Roaming", "Johto, after you awaken it at the Burned Tower (Lv 40; Lv 50 if it reappears)", "raw"))

# odd eggs
odd = []
for l in pre(P("data/events/odd_eggs.asm")):
    m = re.match(r'dp\s+(\w+)', code(l))
    if m and m.group(1) not in odd:
        odd.append(m.group(1))
for sp in odd:
    SPECIAL[ent_for(sp)].append(("Odd Egg", "Day-Care, Route 34 (the Day-Care Man’s Odd Egg)", "raw"))

# NPC trades
cur_loc = None
wants = None
gives = []
for l in pre(P("data/events/npc_trades.asm")):
    s = l.strip()
    m = re.match(r'^;\s*NPC_TRADE_\w+\s+in\s+(.*)$', s)
    if m:
        cur_loc = m.group(1).strip()
        wants = None
        continue
    m = re.match(r'dp\s+(\w+),\s*(\w+)\s*;\s*(wants|gives)', s)
    if m and cur_loc:
        if m.group(3) == "wants":
            wants = (m.group(1), m.group(2))
        else:
            k = ent_for(m.group(1), m.group(2))
            if k is not None:
                SPECIAL[k].append(("Trade", cur_loc + ": give " + ("any Pokémon" if wants[0] in ("0", "NO_MON") else nm(wants[0], wants[1])), "raw"))

# evolution moves (indexed like BaseData)
evo_moves = [code(l).split()[1] for l in pre(P("data/pokemon/evolution_moves.asm")) if code(l).startswith("db ")]
for e in ENT:
    mv = evo_moves[e["idx"]] if e["idx"] < len(evo_moves) else "NO_MOVE"
    e["evomove"] = None if mv == "NO_MOVE" else mv

# ================================================================ formatting
def pc(x):
    x = round(x, 1)
    return (str(int(x)) if x == int(x) else str(x)) + "%"


def lvtext(levels):
    nums = sorted({l for l in levels if isinstance(l, int)})
    for l in levels:
        if isinstance(l, tuple) and len(l) == 2 and l[0] != "B":
            nums = sorted(set(nums) | {l[0], l[1]})
    out = []
    if nums:
        out.append("Lv " + (str(nums[0]) if nums[0] == nums[-1] else str(nums[0]) + "–" + str(nums[-1])))
    bs = sorted({l[1] for l in levels if isinstance(l, tuple) and l[0] == "B"})
    if bs:
        f = lambda o: "" if o == 0 else (" +" + str(o) if o > 0 else " −" + str(-o))
        out.append("Lv badge-scaled" + (f(bs[0]) if bs[0] == bs[-1] else f(bs[0]) + " to" + f(bs[-1]).replace(" +", " +")))
    return ", ".join(out)


TIMES = ["morning", "day", "night"]


def pcttext(d):
    """d: when -> pct. Returns e.g. '30%' or '30% morning/day, 20% night'."""
    if list(d.keys()) == [None]:
        return pc(d[None])
    if set(d.keys()) == set(TIMES) and len({round(v, 1) for v in d.values()}) == 1:
        return pc(d["morning"])
    groups = OrderedDict()
    for w in TIMES + [k for k in d if k not in TIMES]:
        if w in d:
            groups.setdefault(round(d[w], 1), []).append(w if w else "")
    return ", ".join(pc(v) + (" " + "/".join(ws) if ws != [""] else "") for v, ws in groups.items())


METHOD_ORDER = ["Grass/cave", "Surf", "Swarm", "Old Rod", "Good Rod", "Super Rod", "Old Rod (Qwilfish swarm)",
                "Good Rod (Qwilfish swarm)", "Super Rod (Qwilfish swarm)", "Old Rod (Remoraid swarm)",
                "Good Rod (Remoraid swarm)", "Super Rod (Remoraid swarm)", "Headbutt", "Rock Smash",
                "Hidden Grotto", "Bug-Catching Contest"]


def loc_rows(k):
    rows = []
    by_m = OrderedDict()
    for meth, area, level, pct, when in LOC[k]:
        by_m.setdefault(meth, OrderedDict()).setdefault(area, {"lv": [], "p": defaultdict(float)})
        a = by_m[meth][area]
        a["lv"].append(level)
        a["p"][when] += pct
    for meth in sorted(by_m, key=lambda m: METHOD_ORDER.index(m) if m in METHOD_ORDER else 99):
        groups = OrderedDict()
        for area, a in by_m[meth].items():
            desc = lvtext(a["lv"]) + ", " + pcttext(dict(a["p"]))
            groups.setdefault(desc, []).append(area)
        text = "; ".join(", ".join(areas) + " (" + desc + ")" for desc, areas in groups.items())
        rows.append([meth, text])
    sp = OrderedDict()
    for lab, area, lv in SPECIAL[k]:
        if lv == "raw":
            sp.setdefault(lab, []).append(area)
        else:
            t = area + (" (Lv " + str(lv) + ")" if lv else "")
            if t not in sp.setdefault(lab, []):
                sp[lab].append(t)
    for lab, items in sp.items():
        rows.append([lab, "; ".join(items)])
    return rows


ART_ = lambda w: ("an " if w[0].lower() in "aeiou" else "a ") + w
TIMEW = {"TR_ANYTIME": "", "TR_MORNDAY": " during the day", "TR_EVENITE": " at night"}
STATW = {"ATK_GT_DEF": "Attack > Defense", "ATK_LT_DEF": "Attack < Defense", "ATK_EQ_DEF": "Attack = Defense"}


def mname(c):
    return MOVES[c][0] if c in MOVES else c.replace("_", " ").title()


def evo_desc(ev):
    """Return (into-text, from-text, target-key)."""
    t = ev[0]
    a = ev[1:]
    if t == "EVOLVE_LEVEL":
        tgt = a[1:]
        return "Lv " + a[0], "Level up at Lv " + a[0], tgt
    if t == "EVOLVE_ITEM":
        it = item_name(a[0])
        return it, "Use " + ART_(it), a[1:]
    if t == "EVOLVE_TRADE":
        if a[0] == "LINKING_CORD":
            return "Linking Cord", "Use a Linking Cord", a[1:]
        it = item_name(a[0])
        return "Level up holding " + ART_(it), "Level up holding " + ART_(it), a[1:]
    if t == "EVOLVE_HOLDING":
        it = item_name(a[0])
        w = "Level up holding " + ART_(it) + TIMEW[a[1]]
        return w, w, a[2:]
    if t == "EVOLVE_HAPPINESS":
        w = "High friendship" + TIMEW[a[0]]
        return w, "Level up with high friendship" + TIMEW[a[0]], a[1:]
    if t == "EVOLVE_STAT":
        w = "Lv " + a[0] + " (" + STATW[a[1]] + ")"
        return w, "Level up at Lv " + a[0] + " (" + STATW[a[1]] + ")", a[2:]
    if t == "EVOLVE_LOCATION":
        w = "Level up at " + mapname(a[0])
        return w, w, a[1:]
    if t == "EVOLVE_MOVE":
        w = "Level up while knowing " + mname(a[0])
        return w, w, a[1:]
    if t == "EVOLVE_CRIT":
        w = "Land 3 critical hits in one battle"
        return w, w, a[1:]
    if t == "EVOLVE_PARTY":
        w = "Level up with " + nm(a[0]) + " in the party"
        return w, w, a[1:]
    raise SystemExit("evo " + str(ev))


EVO_INTO = defaultdict(list)
EVO_FROM = defaultdict(list)
for e in ENT:
    for ev in e["evo"]:
        into, frm, tgt = evo_desc(ev)
        k = ent_for(tgt[0], tgt[1] if len(tgt) > 1 else (e["form"] if e["form"] and (tgt[0], e["form"]) in KEY else None))
        if k is None:
            continue
        txt = into + " → " + ENT[k]["name"]
        if txt not in EVO_INTO[e["i"]]:
            EVO_INTO[e["i"]].append(txt)
        f = e["name"] + ": " + frm
        if f not in EVO_FROM[k]:
            EVO_FROM[k].append(f)

GENDER = {"GENDER_F0": "100% male", "GENDER_F12_5": "87.5% male", "GENDER_F25": "75% male", "GENDER_F37_5": "62.5% male",
          "GENDER_F50": "50% male", "GENDER_F62_5": "37.5% male", "GENDER_F75": "25% male", "GENDER_F87_5": "12.5% male",
          "GENDER_F100": "100% female", "GENDER_UNKNOWN": "genderless"}
EGGG = {"MONSTER": "Monster", "WATER_1": "Water 1", "BUG": "Bug", "FLYING": "Flying", "GROUND": "Field", "FAIRY": "Fairy",
        "PLANT": "Grass", "HUMANSHAPE": "Human-Like", "WATER_3": "Water 3", "MINERAL": "Mineral",
        "INDETERMINATE": "Amorphous", "WATER_2": "Water 2", "DITTO": "Ditto", "DRAGON": "Dragon", "NONE": "Undiscovered"}




D = []
for e in ENT:
    k = e["i"]
    g = loc_rows(k)
    for f in EVO_FROM[k]:
        g.append(["Evolves from", f])
    eg = [EGGG.get(x, x.title()) for x in dict.fromkeys(e["egg"])]
    if eg == ["Undiscovered"]:
        g.append(["Breeding", "Can’t breed (" + GENDER[e["gender"]] + ")"])
    else:
        g.append(["Breeding", "Egg group" + ("s " if len(eg) > 1 else " ") + " and ".join(eg) + "; " + GENDER[e["gender"]]])
    if e["items"]:
        g.append(["Wild held item", ", ".join(e["items"])])
    g.append(catch_row(e["catch"]))
    lvs = ([("Evo", e["evomove"])] if e["evomove"] else []) + e["lv"]
    learn = ",".join(str(l) + ":" + m for l, m in lvs)
    tm = sorted(TMIDX[x] for x in dict.fromkeys(e["tmhm"]) if x in TMIDX)
    tu = sorted(TUIDX[x] for x in dict.fromkeys(e["tmhm"]) if x in TUIDX)
    ab = list(dict.fromkeys(e["abil"][:2]))
    ab = ab + [e["abil"][2]] if e["abil"][2] not in ab else ab + [None]
    D.append([e["name"], e["types"], e["stats"], EVO_INTO[k], learn, g, tm, tu, e["eggm"], ab,
              dexno[e["sp"]]])

used_moves = set()
for d in D:
    used_moves |= {x.split(":", 1)[1] for x in d[4].split(",")} | set(d[8])
used_moves |= {x[1] for x in TMS} | {x[0] for x in TUS}
M = {k: v for k, v in MOVES.items() if k in used_moves}
used_ab = {a for d in D for a in d[9] if a}
A = {a: list(ABIL[a]) for a in used_ab}
json.dump({"D": D, "M": M, "E": DESCS, "TM": TMS, "TU": TUS, "A": A}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("entries", len(D), "moves", len(M), "abilities", len(A), "bytes", os.path.getsize(OUT))
