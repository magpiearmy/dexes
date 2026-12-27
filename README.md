# Pokémon movesets dexes

Offline-capable, single-page Pokédex web apps for ROM hacks, built from one
shared template. Each game gets its own data, its own settings and its own
Cloudflare Worker.

| Game | Folder | Worker | Live |
| --- | --- | --- | --- |
| Pokémon Red++ (v3) | `games/redpp` | `square-darkness-451d` | https://rpp.dex.astapps.uk |
| Pokémon Polished Crystal 3.2.3 (standard build) | `games/polished-crystal` | `polished-crystal-dex` | https://pc.dex.astapps.uk |

The old `<worker>.5vc6b6z69y.workers.dev` addresses still work. There, the page
shows a note with the new address, taken from `address` in `config.json`.

## Layout

```
template/              shared page, service worker and manifest
  index.html           the app: search, cards, learnset tabs, move/ability pop-ups
  sw.js                offline cache (cache name = cachePrefix + version)
  manifest.webmanifest PWA manifest (name, colours and description filled per game)
games/<game>/
  config.json          title, colours, tab labels, storage/cache names, worker, address, version
  data.json            all game data in the shared format (see below)
  footer.html          the "How to use / Where to find it / About the data" sections
  icons/               icon-192.png, icon-512.png, icon-512-maskable.png
  extract.py           regenerates data.json from the game's source code
  curated.json         (optional) wording the source can't supply, read by extract.py
tools/build.py         combines the template with a game -> dist/<worker>/public/
tools/dexlib.py        helpers shared by the extractors (e.g. catch-rate wording)
dist/                  build output (not committed)
```

## Build

```sh
python3 tools/build.py polished-crystal     # or redpp, or --all
```

The result is in `dist/<worker>/public/`. Open `index.html` through any local
web server to try it (for example `python3 -m http.server -d dist/polished-crystal-dex/public`).

## Deploy

Deploys use the Cloudflare CLI (`npm i -g cf`). The folder that holds `public/`
must be named after the worker.

```sh
cf auth login                      # device-code sign-in
cd dist/polished-crystal-dex
cf deploy public --message "Polished Crystal dex v2"
```

Before each deploy, bump `version` in the game's `config.json`. It becomes the
service worker's cache name, which is how installed copies pick up the update.

## How the template adapts to each game

The template contains no game names, places or rules. Everything game-specific
comes from the game folder: wording and colours from `config.json` and
`footer.html`, and everything else from `data.json`.

Features appear only when a game's data has them, so one page serves both
games:

| Feature | Switched on by |
| --- | --- |
| Six stats (Sp. Atk / Sp. Def) instead of Gen 1 Special | stats arrays with 6 values |
| Abilities row with tap-for-description | entry `[9]` present, plus the `A` table |
| Egg moves tab | any entry with egg moves in `[8]` (needs 4 labels in `tabs`) |
| Pokédex number different from list position | entry `[10]` |
| "Evo" moves learned on evolving | level `Evo` in the level-up string |
| "Never misses" accuracy | move accuracy `-1` |

Per-game wording and look live in `config.json` and `footer.html`. If a
future game needs a feature with real UI of its own, add it to the template
behind a data check like the ones above, so the other games are unaffected.

## Data format (`data.json`)

```jsonc
{
  "D": [                      // Pokémon, in display order
    [
      "Bulbasaur",            // 0 name
      ["Grass", "Poison"],    // 1 types
      [45, 49, 49, 45, 65],   // 2 base stats: HP, Atk, Def, Spe, Special (or SpA, SpD)
      ["Lv 16 → Ivysaur"],    // 3 evolves into: "<method> → <name>"
      "1:TACKLE,7:LEECH_SEED",// 4 level-up moves "level:MOVE_KEY" (level may be "Evo")
      [["Grass/cave", "Route 1 (Lv 3–5, 30%)"], ["Evolves from", "…: Level up at Lv 16"]],
                              // 5 info rows [label, text]; "Evolves from" rows feed the evolution block
      [3, 6, 8],              // 6 TM/HM numbers (1-based index into TM)
      [5],                    // 7 tutor numbers (1-based index into TU)
      ["CHARM"],              // 8 optional: egg move keys
      ["OVERGROW", "CHLOROPHYLL", "THICK_FAT"], // 9 optional: abilities [1, 2, hidden] (null for none)
      1                       // 10 optional: Pokédex number shown on the card
    ]
  ],
  "M": { "TACKLE": ["Tackle", "Normal", "Physical", 40, 100, 35, 0, 0] },
                              // name, type, category, power (0 none, 1 varies), accuracy (-1 never misses),
                              // PP, index into E, priority
  "E": ["Effect description", "…"],
  "TM": [["TM01", "DYNAMICPUNCH", "Where to find it"]],
  "TU": [["AGILITY", "Tutor location"]],
  "A": { "OVERGROW": ["Overgrow", "Powers up Grass moves in a pinch."] }
}
```

## Updating a game's data

Every game has an `extract.py` that rebuilds its `data.json` from an unpacked
copy of the game's source. Run it, then build:

```sh
python3 -I games/redpp/extract.py /path/to/red++-source games/redpp/data.json            # add "hard" for the Hard ROM
python3 -I games/polished-crystal/extract.py /path/to/polishedcrystal-3.2.3 games/polished-crystal/data.json   # add "faithful" for that build
python3 tools/build.py --all
```

Check `git diff games/*/data.json` before deploying, so you see exactly what changed.

**Red++** (`games/redpp`): computes base stats, types, catch rates, learnsets,
evolutions, TM/HM and tutor compatibility, move stats, physical/special split,
priority, wild grass/cave and surf encounters, Old/Good/Super Rod, Headbutt
trees, Game Corner prizes, in-game trades and Day-Care families.
`curated.json` holds what the source doesn't state in words: move effect
descriptions, area names (e.g. `SEAFOAM_ISLANDS_5` is "Seafoam Islands B4F"),
gift and one-off encounter notes, and a few spelling fixes. The extractor
reproduces the dex that was live before it existed.

TM and tutor compatibility follow what the ROM actually gets: each `tmlearn`
line is one byte, so a number written on the wrong line lands on a different
TM. The extractor prints a note for each case (for example Growlithe lists TM33
on the TM25–32 line, so it gets TM25).

**Polished Crystal** (`games/polished-crystal`): computes all of its data,
including abilities, held items, egg moves, evolution moves, time-of-day
encounters, fishing, Headbutt and Rock Smash, swarms, the Bug-Catching
Contest, Hidden Grottoes and the gifts, eggs, trades and one-off encounters in
the map scripts. Roaming Raikou and Entei are written in by hand.

## Adding a new game

1. Copy `games/polished-crystal` (or `games/redpp` for a Gen 1 game) to `games/<new-game>`.
2. Write an `extract.py` that produces `data.json` in the format above. Use
   `tools/dexlib.py` for anything the other dexes already word (such as the
   catch-rate row), and keep hand-written wording in a `curated.json`.
3. Set a new `worker`, `storageKey` and `cachePrefix` in `config.json` so it
   never clashes with another dex, and pick its colours and tab labels.
4. Replace the icons and rewrite `footer.html`.
5. Build, try it locally, then deploy.
