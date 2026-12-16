"""What could have gone better: deaths second by second, casts that got through, breaks between pulls, close calls."""
import collections as C, html, json, re, urllib.request
import wowlog as W

# Buttons that save a life. Only ones the player really pressed during the run are ever called "ready".
SAVES = {'Shield Wall', 'Last Stand', 'Divine Shield', 'Divine Protection', 'Lay on Hands', 'Blessing of Protection', 'Death Coil', "Nature's Swiftness", 'Desperate Prayer', 'Fade',
         'Power Word: Shield', 'Ice Block', 'Ice Barrier', 'Mana Shield', 'Evasion', 'Vanish', 'Feign Death', 'Deterrence', 'Barkskin', 'Frenzied Regeneration', 'Swiftmend', 'Shamanistic Rage', 'Riptide'}
POTION = re.compile(r'Healing Potion|Healthstone|Rejuvenation Potion', re.I)


def cooldown(sid):
    """Seconds, from the spell's Wowhead tooltip, remembered in assets/cooldowns.json. None when unknown."""
    path = W.SKILL / 'assets/cooldowns.json'; known = json.loads(path.read_text()) if path.exists() else {}
    if str(sid) not in known:
        try: tip = json.load(urllib.request.urlopen(urllib.request.Request(f'https://nether.wowhead.com/forever/tooltip/spell/{sid}', headers={'User-Agent': W.UA}), timeout=15)).get('tooltip', '')
        except Exception: return None
        m = re.search(r'([\d.]+) (sec|min|hour)\w* cooldown', html.unescape(re.sub(r'<[^>]+>', ' ', tip)))
        known[str(sid)] = round(float(m[1]) * {'sec': 1, 'min': 60, 'hour': 3600}[m[2]]) if m else 0
        path.write_text(json.dumps(known, indent=0))
    return known[str(sid)] or None


def number(s): return int(s) if s.lstrip('-').isdigit() else 0


def review(R, gname, who, summoned, bosses, suffix):
    hurt, healed, hp, pressed = C.defaultdict(list), C.defaultdict(list), {}, C.defaultdict(dict)
    cast, spells, deaths, close, times, boss_hp = {}, C.defaultdict(C.Counter), [], [], [], C.defaultdict(list)
    for t, ev, f in R:
        if len(f) < 9: continue
        k = 9 if ev.startswith('SWING') else 12; foe = f[1].startswith('Creature') and f[1] not in summoned; me = gname.get(f[5])
        if len(f) > k + 3 and f[k + 2].isdigit() and f[k + 3].isdigit() and int(f[k + 3]):
            if f[k] in gname: hp[gname[f[k]]] = (int(f[k + 2]), int(f[k + 3]))
            elif f[k].startswith('Creature'):
                nm = f[2] if f[k] == f[1] else f[6]; boss_hp[nm].append((t, int(f[k + 2]) / int(f[k + 3])))
        if ev == 'SPELL_CAST_START' and foe: cast[f[1]] = f[10]; spells[f[10]]['started'] += 1
        elif ev == 'SPELL_CAST_SUCCESS':
            if foe and cast.pop(f[1], None) == f[10]: spells[f[10]]['landed'] += 1
            p = gname.get(f[1])
            if p and (f[10] in SAVES or POTION.search(f[10])): pressed[p].setdefault((int(f[9]), f[10]), []).append(t)
        elif ev == 'SPELL_INTERRUPT' and len(f) > 13 and who(f[1]): spells[f[13]]['stopped'] += 1; cast.pop(f[5], None)
        elif ev in W.HEAL and me:
            j = suffix(f, 12)
            if j: eff = number(f[j]) - max(0, number(f[j + 2])); eff > 0 and healed[me].append((t, (who(f[1]) or f[2]), f[10], eff))
        if ev in W.DMG or ev == 'ENVIRONMENTAL_DAMAGE':
            if me or who(f[1]): times.append(t)
            j = suffix(f, k) if ev in W.DMG else None
            if me and j and f[1] != f[5] and not who(f[1]):
                amt = number(f[j]); spell = 'Melee' if k == 9 else f[10]; hurt[me].append([t, f[2], spell, amt, None])
                if foe and k == 12: spells[f[10]]['damage'] += amt
        if me and hurt[me] and me in hp and t - hurt[me][-1][0] < .4 and (ev == 'SWING_DAMAGE_LANDED' or (ev in W.DMG and k == 12)):
            hurt[me][-1][4] = q = round(100 * hp[me][0] / hp[me][1]); lost = sum(h[3] for h in hurt[me] if t - h[0] < 5)
            same = next((c for c in reversed(close) if c['who'] == me and t - c['t'] < 30), None)
            if same and 0 < q < same['pct']: same.update(pct=q, at=W.hms(t), **{'from': h[1] if (h := hurt[me][-1]) else ''})
            if 0 < q < 25 and lost > .25 * hp[me][1] and not same:  # Life Tap alone never counts
                close.append({'t': t, 'at': W.hms(t), 'who': me, 'pct': q, 'from': hurt[me][-1][1]})
        if ev == 'UNIT_DIED' and me:
            hits = [h for h in hurt[me] if t - h[0] <= 10]; b = next((b for b in bosses if b['start'] <= t <= b['end'] + 5), None)
            ready = []
            for (sid, nm), ts in pressed[me].items():
                if POTION.search(nm): continue
                cd = cooldown(sid)
                if cd and all(x + cd < t or x > t for x in ts): ready.append(nm)
            pots = [x for (s, nm), ts in pressed[me].items() if POTION.search(nm) for x in ts if t - 120 < x <= t]
            deaths.append({'at': W.hms(t), 'who': me, 'boss': b and b['name'], 'wipe': bool(b and not b['win']), 'first': not any(d.get('_b') == id(b) for d in deaths) if b else True, '_b': id(b) if b else None,
                           'killer': hits[-1][1] if hits else None, 'spell': hits[-1][2] if hits else None, 'taken': sum(h[3] for h in hits), 'healed': sum(h[3] for h in healed[me] if 0 <= t - h[0] <= 10),
                           'hits': [{'s': round(t - h[0], 1), 'from': h[1], 'spell': h[2], 'amt': h[3], 'hp': h[4]} for h in hits[-8:]],
                           'heals': [{'s': round(t - h[0], 1), 'from': h[1], 'spell': h[2], 'amt': h[3]} for h in healed[me] if 0 <= t - h[0] <= 10][-6:], 'ready': sorted(set(ready)), 'potion': bool(pots)})
    for d in deaths: d.pop('_b')
    for c in close: c.pop('t')
    for b in bosses:
        near = [q for t, q in boss_hp.get(b['name'], []) if b['start'] <= t <= b['end'] + 1]
        b['left'] = 0 if b['win'] else round(100 * near[-1]) if near else None
    times.sort(); gaps = [(y - x, x) for x, y in zip(times, times[1:]) if y - x > 8]
    stop = sorted(([s, c['started'], c['stopped'], c['landed'], c['damage']] for s, c in spells.items() if c['stopped']), key=lambda r: -r[3])
    after = lambda x: next((b['name'] for b in reversed(bosses) if b['win'] and 0 <= x - b['end'] < 45), None)
    return {'deaths': deaths, 'close': close, 'casts': stop, 'pulls': len(gaps) + 1, 'rest_secs': round(sum(g for g, _ in gaps)),
            'breaks': [{'at': W.hms(x), 'secs': round(g), 'after': after(x)} for g, x in sorted(gaps, reverse=True)[:5] if g > 20]}


def history(x):
    """Earlier recaps of the same dungeon on this PC, newest first."""
    out = []
    for p in W.OUT.glob('*/facts.json'):
        try: y = json.loads(p.read_text(encoding='utf-8'))
        except ValueError: continue
        if y.get('instance') == x['instance'] and y['start'] < x['start'] and y.get('fight_secs'): out.append(y)
    return sorted(out, key=lambda y: -y['start'])


def twin(x):
    """(which, how many) when the same dungeon was run more than once that date, so the pages can be told apart."""
    s = []
    for p in W.OUT.glob('*/facts.json'):
        try: y = json.loads(p.read_text(encoding='utf-8'))
        except ValueError: continue
        if y.get('instance') == x['instance'] and y.get('date') == x['date']: s.append(y['start'])
    s = sorted(set(s) | {x['start']})
    return s.index(x['start']) + 1, len(s)


def numbers(x):
    n = lambda k: sum(p[k] for p in x['players'])
    return {'minutes': x['minutes'], 'dps': round(n('damage') / x['fight_secs']), 'deaths': len(x['deaths']), 'wipes': sum(not b['win'] for b in x['bosses']), 'kicks': n('kicks'), 'cleanses': n('cleanses')}
