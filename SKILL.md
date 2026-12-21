---
name: wow-recap
description: Builds an illustrated one-page team recap for each WoW Forever dungeon run of the latest game session, straight from the combat log - the group's characters in the dungeon, a card per player with level, item level, top damage, loot and missing consumables with the estimated DPS each one cost, bosses with pictures and drops, damage per minute, key moments, deaths, what to do better and a comparison with earlier runs - plus a page for the whole night with awards and a priced shopping list, and a picture for Discord. Publishes the pages as private artifacts. Use it whenever Gabriel finishes playing and wants a recap, one-pager, report or summary of a dungeon or of the night ("recap da dungeon", "one pager da run", "gera o recap de hoje", "how did we do tonight"), names a dungeon the crew just ran, asks who missed which consumables, what to buy for the next run, or how a run compares with the last one, even if he does not say "skill".
---

# WoW recap

One page per dungeon run, one page for the night and one picture for Discord, about the whole team and never mainly about one player. The scripts do the numbers, pictures and layout. Your part is the pictures' sources, the story, and checking the result.

`S` below is this skill's `scripts` folder. Run Python from any directory. Everything is written to `~/wow-recaps/<date>-<dungeon>-<time>/`, outside every repo. The scripts only read game files. Never start the game or write to its folders.

## 1. Facts

```
python S/facts.py list          # all runs; * marks the latest night
python S/facts.py make          # facts.json for the latest night. --pick 2,3 for specific runs, --all for everything
```

Pick runs by what was asked: no details means the latest night. Read the printout, it is the material for the story. `CASTS`, `PACE`, `CLOSE CALLS` and `DEATHS` are the material for the tips. `EARLIER RUNS HERE` means the page will get a comparison table by itself.

- `No Nova record`: the addon saves only at logout or `/reload`. Levels then come from the official Armory, which updates on its own clock. `ARMORY LEVELS` prints each one with the time of its last update; a `+` (shown on the page too) means that was before the run ended, so the real level may be higher. Tell him which ones are old. A logout or `/reload` and a rerun gives the exact levels. A character the Armory does not know stays without one.
- No runs at all: combat logging was probably off. Say so; nothing can be rebuilt without the log.
- `No chat log`: `/chatlog` was off, so the loot rolls are gone for good and the pages leave loot out. Tell him to type `/chatlog` at the start of the next session.
- The same dungeon twice in a night gives two pages, titled "run 1" and "run 2" by themselves.
- A wrong role (two healers, an off-tank) is fixed with `roles` in the story, not by editing facts.

## 2. Look things up in the browser

wowhead.com refuses scripts, so open its pages in the browser, one at a time, and only for what is missing. Use Claude in Chrome, or the built-in browser without it. Batch the steps (navigate, wait 1-2 s, read). Return pathnames, not full URLs, and keep each result short.

**Spell scaling**, only if step 1 printed `LOOK UP`. For each id open `https://www.wowhead.com/forever/spell=<id>` and run:

```js
(document.querySelector('#spelldetails')?.innerText||'none').split('Effect').slice(1).join(' ## ').split('Flags')[0].replace(/\s+/g,' ').slice(0,420)
```

Add it to `assets/spells.json` as `"<id>": ["<name>", "<that text>"]` (an empty text means "does not scale") and rerun step 1. The list is kept, so this gets rarer each time.

**Enemy pictures**, for each boss `npc` id in the printout and the enemy of the health chart if there is one. First check the `sources.json` of earlier recaps of the same dungeon, which can be copied. Otherwise open `https://www.wowhead.com/forever/npc=<id>` and run:

```js
document.title.split(' - ')[0]+' '+[...document.images].filter(i=>/webthumbs/.test(i.src)).map(i=>new URL(i.src).pathname)[0]
```

**Dungeon background**: the guide `https://www.wowhead.com/forever/guide/<dungeon-slug>-dungeon-overview-location-rewards` (index at `/forever/guides/dungeons`):

```js
[...document.images].filter(i=>/uploads/.test(i.src)&&i.naturalWidth>700).map(i=>i.alt.slice(0,30)+' '+new URL(i.src).pathname).slice(0,10).join('\n')
```

Prefer a wide view of the place with a calm left side, where the text goes.

Write `<run folder>/sources.json`, each path prefixed with `https://wow.zamimg.com`:

```json
{"background": "https://wow.zamimg.com/uploads/...jpg", "npcs": {"260243": "https://wow.zamimg.com/modelviewer/...webp"}}
```

## 3. Health chart (optional)

If one fight is the story of the night (a wipe, a near-death, an enemy that evaded), chart it:
`python S/facts.py trace <run folder> <Player> "<Enemy>" 21:58:42 21:59:46`

## 4. Pictures

```
python S/images.py <run folder>          # characters from the Armory, item and consumable icons, and sources.json
python S/images.py sheet <run folder>    # then Read <run folder>/sheet.png
```

Look at the sheet: right enemies, right characters, nothing broken. Characters count as dressed for the run, because the recap is made right after it. A missing character falls back to the class icon.

## 5. Story

Write `<run folder>/story.json`:

```json
{
  "find": "One sentence with the result: what happened and the thing people will remember.",
  "palette": {"bg": "#071c25", "bg2": "#0b2833", "ink": "#e6f4f1", "acc": "#ff7a59"},
  "lines": {"Khaga": "Two sentences at most.", "Paulada": "..."},
  "moments": [["21:59", "Khaga drops to 344 health against Zin'aka and lives."]],
  "feature": {"type": "trace", "title": "Zin'aka, the one that got away", "text": "What the chart shows."},
  "tips": [["Stop Flame Spike first", "Only seven were cast, but the four that went off did 3.8k damage."]],
  "roles": {"Name": "tank"},
  "not_missing": {"Name": ["Arcane Elixir"]}
}
```

- `lines`: one per player, all the same weight. Say what that player did for the group, with a number that stands out. Kind but true: these are friends who will read it.
- `moments`: 3 to 6, different people, times as HH:MM.
- `tips`: 1 to 3 things to do better next time, each with the number behind it. About the group, never blaming one player. With a wipe, the first tip is about the wipe.
- `feature.type`: `trace` (needs step 3) or `interrupts`. Leave `feature` out if neither is interesting.
- `palette`: dark colors taken from the background picture, with one bright accent that reads on them.
- `roles` and `not_missing` only when needed, such as when he says someone did use an item.
- Every claim must be in facts.json. If you want to say something that is not there, check the log first.
- The page is in English. First names only: the page gets shared, and the builder fails on surnames.

## 6. Build and look

```
python S/build.py <run folder>     # prints FIX: lines, and the title, icon and file for publishing
python S/build.py serve            # in the background; http://127.0.0.1:8797/<run folder>/index.html
```

Fix every `FIX:` line. View the page at 1240 and 380 px wide: no overlap, no sideways scroll, no missing pictures, no console errors.

The comparison, the deaths and the cast bars appear by themselves when the data is there. "Off cooldown" for a death means that spell was used earlier in the run and its cooldown had passed. It is a hint, not proof it would have helped.

## 7. Publish the runs

Publish each page with the claude-artifacts `publish_files` tool using the printed title, icon and file (read its `guide` topic `pages` first). New pages are private. Keep the returned link and version in `<run folder>/artifact.json`, and republish to the same artifact when that run is redone. Never overwrite a page that others can already see without asking.

## 8. The night page and the Discord picture

Do this after publishing the runs, because the night page links to the address in each `artifact.json`.

```
python S/night.py <date>               # prints award material and the shopping list; needs night.json to build
python S/card.py <run or night folder> # card.png, 1600x900 (needs Pillow)
```

Write `~/wow-recaps/<date>-night/night.json` and run `night.py` again:

```json
{"find": "One sentence for the whole night.", "awards": {"Khaga": ["The wall that hits back", "One or two sentences with the number."]}}
```

One award per player, all different, all true in the printout. Check the page at both widths like the others and publish it with its own `artifact.json`. Look at `card.png`, then send it with SendUserFile. He posts it to Discord himself.

The shopping list takes prices from Auctionator's saved scan, so they are as old as his last scan and the page says from when. If it is more than a few days old, suggest a scan and a `/reload`.

## 9. Reply

Reply with the links first, then the two or three findings worth knowing, then anything missing. Tell him the pages are private until he shares them from the page's own Share menu.

## What the numbers mean

- **Level** is from Nova Instance Tracker and **item level** from the combat log. Without a Nova record the level is from the Armory: `15+` means the Armory last updated that character before the run ended. Missing consumables and the shopping list use that level, so with a `+` they can be a tier low.
- **Missing** means the player had the level for it and the log never shows it. **Food is never logged by this client**, so never claim someone skipped food.
- **DPS lost** is an estimate per item, alone, over the time the group was fighting (not the whole stay). It uses each player's real hits, crits and armor, plus the spell scaling from Wowhead. Armor and health items show "no DPS", healing items show healing per second, mana items show mana. Pets are left out. The method is in `scripts/dps.py`.
- **Shopping list**: enough for a night as long as this one, at the level each player has now. `best value` is the most DPS per gold. Whether all the elixirs stack in Forever is untested.
- Checked against real hits on 14 Dec 2026 for Warlock spells, and attack power per stat for Warrior, Paladin, Shaman and Warlock. **Not checked**: Hunter, Rogue and Druid attack power (taken from classic rules), and any real log from Hunter, Rogue, Mage, Priest or Druid. Say so the first time one of them shows up.
- Damage includes overkill. Healing excludes overhealing. Lowest health includes Life Tap.
- From the chat log only lines starting with `Loot:` are read. The rest is private conversation: never open that file yourself.

## Upkeep

- `python S/dps.py check <Player> "<Consumable>" [hours back]` compares real average hits with and without an item, against the estimate. It needs 15 or more of the same spell on the same target both ways, so a training dummy with combat logging on.
- `python S/prices.py <item>` shows the last seen auction price.
- This folder is the private repo lostonekz/wow-recap. Commit and push after changing it. The recaps in `~/wow-recaps` are not in it: the comparison only knows the runs made on that machine.
- `python S/make_consumables.py` refreshes the consumable list after a patch. The recommended lines per role are `LINES` and `WANT` in `facts.py`.
- `python S/test_recap.py` checks the scripts on made-up logs. Run it after changing any of them.
- Another game folder: set `WOW_FOREVER_DIR`.
- No network: set `WOW_RECAP_OFFLINE` (the tests do). The Armory is then not asked, so its levels and character pictures are left out.
