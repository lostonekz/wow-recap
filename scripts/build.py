"""facts.json + story.json + images.json -> index.html

  build.py <run folder>     write index.html (one file, pictures inside), check it, and print what to publish
  build.py serve            serve the recap folder on 127.0.0.1:8797 for 10 minutes, to look at pages
"""
import base64, datetime as dt, html, json, pathlib, re, sys
import review as V
import wowlog as W

H = lambda s: html.escape(str(s), quote=False)
kk = lambda v: f'{v / 1e6:.2f}M' if v >= 1e6 else f'{v / 1000:.0f}k' if v >= 10000 else f'{v:,}'
CLASS = lambda c: (c or 'Adventurer').capitalize()


def uri(folder, n):
    f = folder / n
    return f"data:image/{'jpeg' if f.suffix == '.jpg' else f.suffix[1:]};base64,{base64.b64encode(f.read_bytes()).decode()}" if f.is_file() else ''


def surnames(players, page):
    """Pages get shared, so full character names stay off them."""
    text = re.sub(r'base64,[A-Za-z0-9+/=]+', '', page); out = []
    for p in players:
        bits = p['full'].split('-')
        if len(bits) > 1 and p['name'] == bits[0] != bits[1] and re.search(rf'\b{re.escape(bits[1])}\b', text): out.append(f"a surname is on the page ({p['name']}'s)")
    return out


def effect(u):
    """'Increases spell damage by up to 20 for 1 hour.' -> '+20 spell damage'."""
    for pat, out in ((r'maximum health by (\d+)', '+{} health'), (r'[Ii]ncreases armor by (\d+)', '+{} armor'), (r'(Strength|Agility|Intellect|Spirit|Stamina) by (\d+)', '+{1} {0}'),
                     (r'healing done by spells and effects by up to (\d+)', '+{} healing'), (r'spell damage and healing by up to (\d+)', '+{} spell damage'),
                     (r'spell (\w+) damage by up to (\d+)', '+{1} {0} damage'), (r'spell damage by up to (\d+)', '+{} spell damage'),
                     (r'restores (\d+) mana to the caster', '+{} mana per 5s'), (r'[Rr]egenerate (\d+) mana', '+{} mana per 5s'), (r'weapon damage by (\d+)', '+{} weapon damage'),
                     (r'damage of a blunt weapon by (\d+)', '+{} weapon damage'), (r'critical chance on a melee weapon by (\d+)', '+{}% melee crit')):
        if m := re.search(pat, u): return out.format(*(g.capitalize() if g in ('shadow', 'fire', 'frost', 'holy', 'nature') else g for g in m.groups()))
    return u.split('.')[0]


def compare(x):
    """Tonight against the last time this dungeon was run, and the best so far."""
    h = V.history(x)
    if not h: return ''
    now, last, d = V.numbers(x), V.numbers(h[0]), dt.datetime.fromtimestamp(h[0]['start'])

    def row(label, a, b, low=False, unit=''):
        diff = round(a - b); good = diff < 0 if low else diff > 0
        return f'<tr><td>{H(label)}</td><td>{b:,}{unit}</td><td>{a:,}{unit}</td><td class="{"" if not diff else "up" if good else "dn"}">{f"{diff:+,}{unit}" if diff else "same"}</td></tr>'
    body = row('Time inside', now['minutes'], last['minutes'], True, ' min') + row('Group DPS', now['dps'], last['dps']) + row('Deaths', now['deaths'], last['deaths'], True) + row('Wipes', now['wipes'], last['wipes'], True) + row('Interrupts', now['kicks'], last['kicks'])
    old = {p['full']: p for p in h[0]['players']}; who = ''
    for p in x['players']:
        q = old.get(p['full'])
        if not q: continue
        key = 'healing' if p['role'] == 'healer' else 'damage'
        who += row(f"{p['name']}, {'healing' if key == 'healing' else 'damage'} per second", round(p[key] / x['fight_secs']), round(q[key] / h[0]['fight_secs']))
    best = min(h + [x], key=lambda y: y['minutes']); same = dt.datetime.fromtimestamp(x['start']).date() == d.date()
    note = 'This is the fastest so far.' if best is x else f"It matches the fastest so far, {best['minutes']} min." if best['minutes'] == x['minutes'] else f"The fastest is still {best['minutes']} min, on {best['date']}."
    head = f'<tr><th></th><th>{f'{d:%H:%M} run' if same else f'{d.day} {d:%b}'}</th><th>This run</th><th>Change</th></tr>'
    return (f'<section class="band"><div class="wrap"><h2>Against last time</h2><p class="sub">Run number {len(h) + 1} of this dungeon on record. {note} Per-second numbers count fighting time only.</p>'
            f'<div class="g2"><table class="cmp">{head}{body}</table><table class="cmp">{head}{who}</table></div></div></section>')


def deaths(x):
    if not x['deaths']: return ''
    order = sorted(x['deaths'], key=lambda d: (not (d['wipe'] and d['first']), d['at']))[:4]; out = ''
    for d in sorted(order, key=lambda d: d['at']):
        name = {p['name']: p for p in x['players']}[d['who']]; ev = [(h['s'], 0, h) for h in d['hits']] + [(h['s'], 1, h) for h in d['heals']]
        rows = ''.join(f'<li><span class="s">-{s:.1f}s</span><span{" class=h" if heal else ""}>' + (f"{H(h['from'])} heals {h['amt']:,}, {H(h['spell'])}" if heal else f"{H(h['from'])}, {H(h['spell'])} {h['amt']:,}")
                       + '</span>' + (f'<span class="b"><i style="width:{h["hp"]}%"></i></span>' if not heal and h['hp'] is not None else '<span></span>') + '</li>' for s, heal, h in sorted(ev, key=lambda e: -e[0]))
        say = f"Took {d['taken']:,} and was healed for {d['healed']:,} in the last 10 seconds."
        if d['ready']: say += ' ' + ' and '.join(d['ready']) + (' were' if len(d['ready']) > 1 else ' was') + ' off cooldown.'
        if not d['potion']: say += ' No healing potion or Healthstone in the two minutes before.'
        where = f" on {d['boss']}" if d['boss'] and d['boss'] != d['killer'] else ''; by = f", killed by {d['killer']}" if d['killer'] else ''
        out += f'<div><h3 style="color:{name["color"]}">{d["at"][:5]} {H(d["who"])}{H(by)}{H(where)}{", first to fall in the wipe" if d["wipe"] and d["first"] else ""}</h3><p>{H(say)}</p><ul class="tl">{rows}</ul></div>'
    more = len(x['deaths']) - len(order)
    return f'<section class="band alt"><div class="wrap"><h2>How we died</h2><p class="sub">The last 10 seconds before each death. Bars show health after the hit.{f" {more} more not shown." if more else ""}</p><div class="die">{out}</div></div></section>'


def better(x, tips):
    r = x['review']; top = [c for c in r['casts'] if c[1]][:7]; most = max([c[2] + c[3] for c in top] or [1])
    if not tips and not top: return ''
    bars = ''.join(f'<div class="bar" style="--n:8.5em"><span class="n">{H(s)}</span><div class="t"><i style="width:{100 * stop / most}%;background:#6fdc8c"></i><i style="width:{100 * land / most}%;background:#e5594f"></i></div><span class="v">{land}</span></div>' for s, start, stop, land, dmg in top)
    t = ''.join(f'<li><b>{H(a)}</b><span>{H(b)}</span></li>' for a, b in tips); n = sum(c[3] for c in top)
    total = x['end'] - x['start']; long = r['breaks'][0] if r['breaks'] else None
    pace = f"The group fought for {round(x['fight_secs'] / 60)} of the {x['minutes']} minutes, over {r['pulls']} pulls." + (f" The longest break was {long['secs'] // 60}:{long['secs'] % 60:02d}, at {long['at'][:5]}{' after ' + long['after'] if long['after'] else ''}." if long else '')
    sub = '<p class="sub">Only spells the group interrupted at least once are counted, so each of these can be stopped.</p>' if top else ''  # no bars, nothing to explain
    right = (f'<h3>Casts we could have stopped</h3><div class="key"><span style="--c:#6fdc8c">Interrupted</span><span style="--c:#e5594f">Went off, {n} in all</span></div>{bars}' if top else '') + f'<h3 class="sp">Pace</h3><p>{H(pace)}</p>'
    return f'<section class="band alt"><div class="wrap"><h2>Next time</h2>{sub}<div class="g2"><ul class="tips">{t}</ul><div>{right}</div></div></div></section>'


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
        lv = f"Level {p['entered']} to {p['level']}" if p['entered'] and p['level'] and p['entered'] < p['level'] else f"Level {p['level']}{'+' if p.get('level_old') else ''}" if p['level'] else ''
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
            + (', and the official Armory (levels; one with a + was last updated there before the run ended, so the real level may be higher)' if any(p.get('level_at') for p in P) else '')
            + '. Damage includes overkill. Healing leaves out overhealing. Lowest health includes health warlocks spent on Life Tap. Weapon oils and stones only show when applied, so one put on just before entering could be missed. '
            + f"DPS lost is an estimate: each item\'s bonus, put through the spell scaling on Wowhead and the hits, crits and armor in the log, over the {round(x['fight_secs'] / 60)} minutes the group spent fighting. Each item is counted on its own, and pets and abilities with no published scaling are left out. Armor and health items add survival, not DPS. "
            + 'Character pictures are from the official Armory. Enemy, item and dungeon pictures are from Wowhead. World of Warcraft images are © Blizzard Entertainment. This is a fan page.')
    data = {'players': [{k: v for k, v in p.items() if k not in ('full', 'casts', 'class', 'entered', 'level', 'level_at', 'level_old', 'ilvl')} for p in P], 'bosses': [{k: v for k, v in b.items() if k != 'mobs'} for b in x['bosses']],
            'crew': crew, 'figs': [[str(a) for a in f[:2]] + f[2:] for f in figs], 'loot': x['has_chat_log'], 'per_minute': x['per_minute'], 'start': x['start'], 'hurt': x['hurt'],
            'interrupts': x['interrupts'], 'trace': x.get('trace'), 'feature': kind, 'moments': sorted(s.get('moments', []), key=lambda m: (m[0] < x['from'], m[0]))}
    data['img'] = {n: uri(folder, n) for n in sorted(set(re.findall(r'img/[\w.\-]+\.\w+', json.dumps(data))))}  # each picture once, so the page is a single file
    pal = {'bg': '#101418', 'bg2': '#181e24', 'ink': '#eef1f2', 'acc': '#ffb454', **s.get('palette', {})}
    count = {1: 'Solo', 2: 'The two', 3: 'The three', 4: 'The four', 5: 'The five'}.get(len(P), 'The group')
    k, n = V.twin(x); title = s.get('title') or f"{x['dungeon']}, {d.day} {d:%b}" + (f', run {k}' if n > 1 else '')
    search = f"A one-page team recap of a {x['dungeon']} dungeon run in WoW Forever. The group stands in the dungeon at the top, then a card per player with level, highlights, top abilities, loot won and missing consumables, followed by group damage and healing, each boss with a picture and its drops, damage per minute and key moments. A dark page like an illustrated raid log."
    rep = {'TITLE': H(title), 'SEARCH': html.escape(search), 'VARS': ';'.join(f'--{k}:{v}' for k, v in pal.items() if re.fullmatch(r'#[0-9a-fA-F]{6}', v) and k in ('bg', 'bg2', 'ink', 'acc')), 'COLS': str(min(5, len(P))),
           'BG': f'<img src="@@{im["background"]}@@" alt="">' if im.get('background') else '', 'NAME': H(x['dungeon']), 'WHEN': when, 'FIND': H(s.get('find', '')), 'TEAMHEAD': count, 'TEAMNOTE': note,
           'BOSSES': '<section class="band"><div class="wrap"><h2>Bosses' + (' and who got the drops' if x['has_chat_log'] else '') + '</h2><p class="sub">Pull time, fight length, and each player\'s share of the damage.</p><div class="key"></div><div id="bosses"></div></div></section>' if x['bosses'] else '',
           'COMPARE': compare(x), 'DEATHS': deaths(x), 'BETTER': better(x, s.get('tips', [])), 'FEATURE': feature, 'FOOT': foot, 'DATA': json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')}
    page = re.sub(r'__([A-Z]+)__', lambda m: rep.get(m[1], m[0]), (W.SKILL / 'assets/template.html').read_text(encoding='utf-8'))
    page = re.sub(r'@@(img/[\w.\-]+)@@', lambda m: uri(folder, m[1]), page)
    # checks
    if not s.get('find'): err.append('story.json has no "find" (the one-sentence result)')
    who = {p['name'] for p in P}
    if len(s.get('tips', [])) > 3: err.append('keep "tips" to three')
    if not s.get('tips'): err.append('story.json has no "tips": two or three ["What to do", "why, with the number"]')
    err += surnames(P, page)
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
