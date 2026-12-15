"""facts.json + story.json + images.json -> index.html

  build.py <run folder>     write index.html (one file, pictures inside), check it, and print what to publish
  build.py serve            serve the recap folder on 127.0.0.1:8797 for 10 minutes, to look at pages
"""
import base64, datetime as dt, html, json, pathlib, re, sys
import wowlog as W

H = lambda s: html.escape(str(s), quote=False)
kk = lambda v: f'{v / 1000:.0f}k' if v >= 10000 else f'{v:,}'
CLASS = lambda c: (c or 'Adventurer').capitalize()


def effect(u):
    """'Increases spell damage by up to 20 for 1 hour.' -> '+20 spell damage'."""
    for pat, out in ((r'maximum health by (\d+)', '+{} health'), (r'[Ii]ncreases armor by (\d+)', '+{} armor'), (r'(Strength|Agility|Intellect|Spirit|Stamina) by (\d+)', '+{1} {0}'),
                     (r'healing done by spells and effects by up to (\d+)', '+{} healing'), (r'spell damage and healing by up to (\d+)', '+{} spell damage'),
                     (r'spell (\w+) damage by up to (\d+)', '+{1} {0} damage'), (r'spell damage by up to (\d+)', '+{} spell damage'),
                     (r'restores (\d+) mana to the caster', '+{} mana per 5s'), (r'[Rr]egenerate (\d+) mana', '+{} mana per 5s'), (r'weapon damage by (\d+)', '+{} weapon damage'),
                     (r'damage of a blunt weapon by (\d+)', '+{} weapon damage'), (r'critical chance on a melee weapon by (\d+)', '+{}% melee crit')):
        if m := re.search(pat, u): return out.format(*(g.capitalize() if g in ('shadow', 'fire', 'frost', 'holy', 'nature') else g for g in m.groups()))
    return u.split('.')[0]


def build(folder):
    folder = pathlib.Path(folder); load = lambda n: json.loads((folder / n).read_text(encoding='utf-8'))
    x, s = load('facts.json'), load('story.json')
    im = load('images.json') if (folder / 'images.json').exists() else {'icons': {}, 'items': {}, 'players': {}, 'npcs': {}, 'background': None}
    err, P = [], x['players']
    ico = lambda n: im['icons'].get((n or '').lower())
    for p in P:
        p['role'] = s.get('roles', {}).get(p['name'], p['role'])
        p['line'] = s.get('lines', {}).get(p['name'], '')
        if not p['line']: err.append(f"story.json has no line for {p['name']}")
        p['label'] = CLASS(p['class']) + ', ' + {'tank': 'tank', 'healer': 'healer', 'damage': 'damage'}[p['role']]
        lv = f"Level {p['entered']} to {p['level']}" if p['entered'] and p['level'] and p['entered'] < p['level'] else f"Level {p['level']}" if p['level'] else ''
        p['lv'] = ', '.join(z for z in (lv, f"item level {p['ilvl']}" if p['ilvl'] else '') if z)
        pi = im['players'].get(p['name'], {})
        p['avatar'] = pi.get('avatar') or ico(f"classicon_{(p['class'] or '').lower()}")
        drop = set(s.get('not_missing', {}).get(p['name'], []))
        keep = [m for m in p['missing'] if m['name'] not in drop]
        lost = sum(m['lost'] for m in keep if m['kind'] == 'dps'); hps = sum(m['dps'] for m in keep if m['kind'] == 'hps')
        p['lost'] = lost
        p['sum'] = (f"About {lost / x['fight_secs']:.1f} DPS lost, {100 * lost / max(1, p['damage']):.1f}% of their damage" if lost else f"About {hps:.1f} healing per second lost" if hps else '')
        amount = lambda m: {'dps': f"-{m['dps']} DPS" if m['dps'] >= .1 else 'under 0.1 DPS', 'hps': f"-{m['dps']} HPS", 'mana': f"-{m['lost']:,} mana", 'survive': 'no DPS'}[m['kind']]
        p['missing'] = [{'n': amount(m), 'name': m['name'], 'img': ico(m['icon']), 'why': f"First one ran out at {m['ran_out'][:5]}" if m.get('ran_out') else effect(m['use']) + (f", up from {m['instead_of']}" if m.get('instead_of') else '')}
                        for m in keep]
        p['used'] = [{'name': u['name'], 'img': ico(u['icon'])} for u in p['used'] if ico(u['icon'])] if im['icons'] else []
    rolls = [{'name': r['item'], 'who': r['who'], 'roll': r['roll'], 'type': r['type'], 'boss': r['boss'], 'at': r['at'], **im['items'].get(str(r['id']), {'quality': 1, 'img': None})} for r in x['rolls']]
    for p in P: p['won'] = [rolls[i] for i in p['won']]
    done = set()
    for b in x['bosses']:
        b['img'] = im['npcs'].get(str(b['npc'])); b['drops'] = []
        if b['win'] and b['name'] not in done: b['drops'] = [r for r in rolls if r['boss'] == b['name']]; done.add(b['name'])
    # the crew, tank in the middle
    have = [p for p in P if im['players'].get(p['name'], {}).get('full')]
    line = []
    for i, p in enumerate(have): line.insert(len(line) if i % 2 else 0, (i, p))
    size = {'tank': 100, 'damage': 90, 'healer': 86}
    crew = [{'name': p['name'], 'img': im['players'][p['name']]['full'], 'h': size[p['role']], 'z': 20 - i} for i, p in line]
    wins, wipes = len({b['name'] for b in x['bosses'] if b['win']}), sum(not b['win'] for b in x['bosses'])
    tot = lambda k: sum(p[k] for p in P)
    figs = [[wins, ('boss' if wins == 1 else 'bosses') + ' killed, ' + (f"{wipes} wipe{'s' * (wipes > 1)}" if wipes else 'all on the first pull'), 1], [len(x['deaths']), 'player death' + 's' * (len(x['deaths']) != 1), 1],
            [f"{x['minutes']} min", 'in the dungeon'], [kk(tot('damage')), 'group damage'], [kk(tot('healing')), 'group healing'], [tot('kb'), 'killing blows']]
    ft = s.get('feature') or {}; kind = ft.get('type')
    if kind == 'trace' and not x.get('trace'): err.append('feature is "trace" but facts.json has none: run facts.py trace first')
    if kind == 'interrupts' and not x['interrupts']: err.append('feature is "interrupts" but nothing was interrupted')
    inner = ''
    if kind == 'trace' and x.get('trace'):
        pic = im['npcs'].get(str(x['trace']['npc']))
        inner = f'<div class="feat" id="feat"{"" if pic else " style=grid-template-columns:1fr"}><svg role="img" aria-label="Health of {H(x["trace"]["player"])} and the enemy during the fight"></svg>' + (f'<img src="@@{pic}@@" alt="{html.escape(x["trace"]["enemy"])}">' if pic else '') + '</div>'
    elif kind == 'interrupts': inner = '<div id="feat"></div>'
    feature = f"<h2>{H(ft.get('title', ''))}</h2><p class=\"sub\">{H(ft.get('text', ''))}</p>{inner}" if inner else ''
    d = dt.datetime.fromtimestamp(x['start'])
    when = f"{d:%A} {d.day} {d:%b %Y}, {x['from']} to {x['to']}." + (f" Group average level {x['avg_level']}." if x['avg_level'] else '')
    gl = sum(p['lost'] for p in P)
    team = f"For the whole group they come to about {gl / x['fight_secs']:.0f} DPS, or {100 * gl / max(1, tot('damage')):.1f}% of the group\'s damage. " if gl else ''
    note = ('Rolls won are the drops the group rolled on. ' if x['has_chat_log'] else '') + 'Missing consumables are ones each player had the level to use that never showed up in the combat log, with an estimate of what each would have added to that player\'s own hits. ' + team + 'The log does not record food buffs, so food is not judged.'
    foot = ('Sources: the combat log (damage, healing, kills, interrupts, health, boss pulls, item levels, consumables)' + (', the party loot rolls in the chat log' if x['has_chat_log'] else '') + (', and Nova Instance Tracker (levels, entry and exit)' if x['has_nova'] else '')
            + '. Damage includes overkill. Healing leaves out overhealing. Lowest health includes health warlocks spent on Life Tap. Weapon oils and stones only show when applied, so one put on just before entering could be missed. '
            + f"DPS lost is an estimate: each item\'s bonus, put through the spell scaling on Wowhead and the hits, crits and armor in the log, over the {round(x['fight_secs'] / 60)} minutes the group spent fighting. Each item is counted on its own, and pets and abilities with no published scaling are left out. Armor and health items add survival, not DPS. "
            + 'Character pictures are from the official Armory. Enemy, item and dungeon pictures are from Wowhead. World of Warcraft images are © Blizzard Entertainment. This is a fan page.')
    data = {'players': [{k: v for k, v in p.items() if k not in ('full', 'casts', 'class', 'entered', 'level', 'ilvl')} for p in P], 'bosses': [{k: v for k, v in b.items() if k != 'mobs'} for b in x['bosses']],
            'crew': crew, 'figs': [[str(a) for a in f[:2]] + f[2:] for f in figs], 'loot': x['has_chat_log'], 'per_minute': x['per_minute'], 'start': x['start'], 'hurt': x['hurt'],
            'interrupts': x['interrupts'], 'trace': x.get('trace'), 'feature': kind, 'moments': sorted(s.get('moments', []), key=lambda m: (m[0] < x['from'], m[0]))}
    def uri(n):
        f = folder / n
        return f"data:image/{'jpeg' if f.suffix == '.jpg' else f.suffix[1:]};base64,{base64.b64encode(f.read_bytes()).decode()}" if f.exists() else ''
    data['img'] = {n: uri(n) for n in sorted(set(re.findall(r'img/[\w.\-]+\.\w+', json.dumps(data))))}  # each picture once, so the page is a single file
    pal = {'bg': '#101418', 'bg2': '#181e24', 'ink': '#eef1f2', 'acc': '#ffb454', **s.get('palette', {})}
    count = {1: 'Solo', 2: 'The two', 3: 'The three', 4: 'The four', 5: 'The five'}.get(len(P), 'The group')
    title = s.get('title') or f"{x['dungeon']}, {d.day} {d:%b}"
    search = f"A one-page team recap of a {x['dungeon']} dungeon run in WoW Forever. The group stands in the dungeon at the top, then a card per player with level, highlights, top abilities, loot won and missing consumables, followed by group damage and healing, each boss with a picture and its drops, damage per minute and key moments. A dark page like an illustrated raid log."
    rep = {'TITLE': H(title), 'SEARCH': html.escape(search), 'VARS': ';'.join(f'--{k}:{v}' for k, v in pal.items() if re.fullmatch(r'#[0-9a-fA-F]{6}', v) and k in ('bg', 'bg2', 'ink', 'acc')), 'COLS': str(min(5, len(P))),
           'BG': f'<img src="@@{im["background"]}@@" alt="">' if im.get('background') else '', 'NAME': H(x['dungeon']), 'WHEN': when, 'FIND': H(s.get('find', '')), 'TEAMHEAD': count, 'TEAMNOTE': note,
           'BOSSES': '<section class="band"><div class="wrap"><h2>Bosses' + (' and who got the drops' if x['has_chat_log'] else '') + '</h2><p class="sub">Pull time, fight length, and each player\'s share of the damage.</p><div class="key"></div><div id="bosses"></div></div></section>' if x['bosses'] else '',
           'FEATURE': feature, 'FOOT': foot, 'DATA': json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')}
    page = re.sub(r'__([A-Z]+)__', lambda m: rep.get(m[1], m[0]), (W.SKILL / 'assets/template.html').read_text(encoding='utf-8'))
    page = re.sub(r'@@(img/[\w.\-]+)@@', lambda m: uri(m[1]), page)
    # checks
    if not s.get('find'): err.append('story.json has no "find" (the one-sentence result)')
    who = {p['name'] for p in P}
    for p in P:
        sur = p['full'].split('-')[1] if '-' in p['full'] else ''
        if sur and sur != p['name'] and p['name'] == p['full'].split('-')[0] and re.search(rf'\b{re.escape(sur)}\b', page): err.append(f"a surname is on the page ({p['name']}'s)")
    for n in set(s.get('lines', {})) - who: err.append(f'story.json has a line for {n}, who was not in the group')
    for t, _ in s.get('moments', []):
        if not re.fullmatch(r'\d\d:\d\d', t): err.append(f'moment time {t!r} should be HH:MM')
    (folder / 'index.html').write_text(page, encoding='utf-8')
    lost = [n for n, v in data['img'].items() if not v]
    if lost: err.append(f'missing picture files {lost}: run images.py again')
    print(f"{title}: {len(page) // 1024} KB, {len(data['img'])} pictures inside")
    for e in err: print('FIX:', e)
    print(json.dumps({'title': title, 'icon': 'swords', 'files': [{'as': 'index.html', 'path': str((folder / 'index.html').resolve())}]}))
    return 1 if err else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:] == ['serve']:
        import functools, http.server, threading
        s = http.server.ThreadingHTTPServer(('127.0.0.1', 8797), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(W.OUT)))
        threading.Timer(600, s.shutdown).start(); print('http://127.0.0.1:8797/ for 10 minutes', flush=True); s.serve_forever()
    elif len(sys.argv) == 2: sys.exit(build(sys.argv[1]))
    else: raise SystemExit(__doc__)
