"""Find dungeon runs and turn each into facts.json.

  facts.py list [--hours N]                       all runs in the combat logs
  facts.py make [--hours N] [--pick 2,3] [--all]  write facts.json for the latest night (or the picked runs)
  facts.py trace <run folder> <player> <enemy> <HH:MM:SS> <HH:MM:SS>
                                                  add a two-line health chart to facts.json
"""
import argparse, collections as C, json, math, sys, time
import armory as A
import dps as E
import review as V
import wowlog as W

ORDER = {'tank': 0, 'damage': 1, 'healer': 2}
COLORS = {'WARRIOR': ['#c69b6d', '#e0bd94'], 'PALADIN': ['#f48cba', '#ffb9d6'], 'HUNTER': ['#aad372', '#cdeaa2'],
          'ROGUE': ['#fff468', '#d9c93c'], 'PRIEST': ['#e8e8e8', '#b9bec6'], 'SHAMAN': ['#3d9bff', '#86c1ff'],
          'MAGE': ['#3fc7eb', '#92e2f6'], 'WARLOCK': ['#b9a8ff', '#7fcf8a'], 'DRUID': ['#ff7c0a', '#ffab60'], None: ['#9fb3b0', '#c9b79a']}
# Spells only one class has, for players Nova did not record.
TELLS = {'WARRIOR': 'Battle Shout|Sunder Armor|Shield Slam|Mortal Strike|Bloodthirst', 'PALADIN': 'Judgement|Consecration|Holy Light|Flash of Light',
         'HUNTER': "Arcane Shot|Multi-Shot|Serpent Sting|Hunter's Mark", 'ROGUE': 'Sinister Strike|Eviscerate|Backstab|Slice and Dice',
         'PRIEST': 'Power Word: Shield|Mind Blast|Shadow Word: Pain|Flash Heal', 'SHAMAN': 'Lightning Bolt|Healing Wave|Earth Shock|Windfury Totem',
         'MAGE': 'Frostbolt|Fireball|Arcane Missiles|Frost Nova', 'WARLOCK': 'Shadow Bolt|Corruption|Life Tap|Immolate',
         'DRUID': 'Wrath|Moonfire|Healing Touch|Rejuvenation|Maul'}


def is_float(s): return '.' in s and s.replace('.', '', 1).replace('-', '', 1).isdigit()


def suffix(f, k):
    """First field after the advanced block (which ends posX, posY, mapID, facing, level)."""
    for j in range(k, len(f) - 4):
        if is_float(f[j]) and is_float(f[j + 1]) and f[j + 2].lstrip('-').isdigit() and is_float(f[j + 3]): return j + 5
    return None


def npc(guid):
    p = guid.split('-')
    return int(p[5]) if len(p) > 6 and p[0] in ('Creature', 'Vehicle') else None


def names(rows, run):
    """Player GUID -> display name, for the group only. First names; a clash falls back to the full name."""
    full, n = {}, C.Counter()
    for t, ev, f in rows:
        if t < run['start'] or len(f) < 9: continue
        for g, nm, fl in ((f[1], f[2], f[3]), (f[5], f[6], f[7])):
            if g.startswith('Player-') and fl.startswith('0x') and int(fl, 16) & 7:
                full[g] = nm; n[g] += 1
    known = {k.replace(' ', '-') for k in (run['nova'] or {}).get('group', {})}
    base = {}
    for g, nm in full.items():
        fullname = '-'.join(nm.split('-')[:2]) if nm.count('-') >= 3 else nm.split('-')[0]
        if known and fullname not in known and nm.split('-')[0] not in {k.split('-')[0] for k in known}: continue
        if not known and n[g] < 10: continue
        base[g] = fullname
    first = C.Counter(v.split('-')[0] for v in base.values())
    return {g: (v.split('-')[0] if first[v.split('-')[0]] == 1 else v.replace('-', ' ')) for g, v in base.items()}, base


def owner_name(rows, run):
    """Whoever's log this is: the unit flagged as 'mine' (affiliation bit 1)."""
    c = C.Counter(f[2] for t, ev, f in rows if len(f) > 8 and f[1].startswith('Player-') and f[3].startswith('0x') and int(f[3], 16) & 1)
    return c.most_common(1)[0][0].split('-')[0] if c else None


# ---- consumables --------------------------------------------------------------------------------
LINES = {  # best usable item of each line, weakest first
    'armor': [3389, 8951, 13445], 'health': [2458, 3825, 250334, 250335], 'strength': [2454, 3391, 250349, 9206],
    'agility': [2457, 3390, 8949, 9187, 13452], 'sharp': [2862, 2863, 2871, 7964, 12404, 18262], 'spell': [250342, 9155, 13454],
    'shadow': [9264], 'fire': [6373], 'frost': [17708], 'holy': [21546], 'wizoil': [20744, 20746, 20750, 20749],
    'healing': [250330, 250331, 250332, 250333], 'manareg': [250339, 250340, 20007, 250341], 'manaoil': [20745, 20747, 20748]}
EQUAL = {'sharp': [3239, 3240, 3241, 7965, 12643, 3824, 3829]}  # count as the same slot
WANT = {('tank', None): ['armor', 'health', 'strength', 'sharp'], ('healer', None): ['healing', 'manareg', 'manaoil'],
        ('damage', 'PALADIN'): ['holy', 'strength', 'sharp'], ('damage', 'WARRIOR'): ['strength', 'sharp'], ('damage', 'ROGUE'): ['agility'],
        ('damage', 'HUNTER'): ['agility'], ('damage', 'WARLOCK'): ['shadow', 'spell', 'wizoil'], ('damage', 'PRIEST'): ['shadow', 'spell', 'wizoil'],
        ('damage', 'MAGE'): ['spell', 'wizoil'], ('damage', 'SHAMAN'): ['spell', 'strength'], ('damage', 'DRUID'): ['agility', 'spell']}


def consumables(rows, run, gname, players, model):
    cat = json.load(open(W.SKILL / 'assets/consumables.json', encoding='utf-8'))
    by_spell = {}
    for x in cat['items']: by_spell.setdefault(x['spell'], x)
    by_id = {x['id']: x for x in cat['items']}
    seen = C.defaultdict(dict)  # player -> item id -> [last applied, on others]
    for t, ev, f in rows:
        if len(f) < 11 or ev not in ('SPELL_AURA_APPLIED', 'SPELL_AURA_REFRESH', 'SPELL_CAST_SUCCESS', 'SPELL_AURA_REMOVED') or not f[9].isdigit(): continue
        x = by_spell.get(int(f[9]))
        if not x: continue
        who = gname.get(f[5] if ev.startswith('SPELL_AURA') else f[1])
        if not who: continue
        life = x['minutes'] * 60
        if t < run['start'] - 2 and (not life or t + life < run['start']): continue
        if ev == 'SPELL_AURA_REMOVED':
            if t < run['start'] - 2: seen[who].pop(x['id'], None)
            continue
        seen[who][x['id']] = t
    for p in players:
        mine, lvl = seen[p['name']], p['entered'] or p['safe_level'] or p['level'] or 1  # never ask for an item the level came too late for
        p['used'] = [{'id': i, 'name': by_id[i]['name'], 'icon': by_id[i]['icon'], 'at': W.hms(max(t, run['start']))} for i, t in sorted(mine.items(), key=lambda a: a[1])]
        p['missing'], p['next'] = [], []
        for line in WANT.get((p['role'], None)) or WANT.get((p['role'], p['class'])) or []:  # for the next run, at the level reached now
            ids = [i for i in LINES[line] if by_id[i]['level'] <= (p['level'] or lvl)]
            if ids:
                z = by_id[ids[-1]]; e = {'id': z['id'], 'name': z['name'], 'icon': z['icon'], 'use': z['use'], 'minutes': z['minutes'], 'had': z['id'] in mine}
                if z['id'] == 12404: e.update(name='Dense Sharpening Stone or Weightstone', also=12643)
                E.estimate(model, p, e, None, 0, run['end'] - run['start']); p['next'].append(e)
        for line in WANT.get((p['role'], None)) or WANT.get((p['role'], p['class'])) or []:
            ids = LINES[line]; usable = [i for i in ids if by_id[i]['level'] <= lvl]
            if not usable: continue
            best, got = by_id[usable[-1]], [i for i in ids + EQUAL.get(line, []) if i in mine]
            e = {'id': best['id'], 'name': best['name'], 'icon': best['icon'], 'use': best['use'], 'line': line}
            if line == 'sharp' and best['id'] == 12404: e['name'] = 'Dense Sharpening Stone or Weightstone'
            secs = run['end'] - run['start']
            if not got: E.estimate(model, p, e, None, 0, secs); p['missing'].append(e)
            else:
                g = by_id[max(got, key=lambda i: mine[i])]
                out = mine[g['id']] + g['minutes'] * 60
                if g['id'] in ids and ids.index(g['id']) < ids.index(best['id']): e['instead_of'] = g['name']; E.estimate(model, p, e, g['use'], 0, secs); p['missing'].append(e)
                elif g['minutes'] and out < run['end'] - 300: e.update(id=g['id'], name=g['name'], icon=g['icon'], use=g['use'], ran_out=W.hms(out)); E.estimate(model, p, e, None, out, run['end'] - out); p['missing'].append(e)


def armory_levels(players, end):
    """Levels Nova did not give, from the Armory, each with the time the Armory last updated it.
    `level_old` marks one from before the run ended: the real level is that or higher."""
    for p in players:
        if p['level']: continue
        got = A.level(A.page(p['full']))
        if got: p['level'], p['level_at'], p['level_old'] = got[0], got[1], got[1] < end; time.sleep(1)  # gentle on purpose


# ---- the run ------------------------------------------------------------------------------------
def make(run, idx):
    allrows = W.rows(run)
    R = [r for r in allrows if r[0] >= run['start'] - 1 and not any(a < r[0] < b for a, b in run['away'])]
    nv, a, b = run['nova'], run['start'], run['end']
    gname, full = names(R, run)
    G = list(dict.fromkeys(gname.values()))
    if not G: raise SystemExit(f"No group members found in {run['name']}; was the combat log on?")
    # `summoned` is ours for sure. `owner` also holds things the game merely tags with a player, such as the
    # bubble that traps someone: those are enemies when hit.
    owner, summoned, me = {}, set(), owner_name(R, run)
    for t, ev, f in allrows:
        if ev == 'SPELL_SUMMON' and f[1] in gname: owner[f[5]] = gname[f[1]]; summoned.add(f[5])
        k = 9 if ev.startswith('SWING') else 12
        if (ev in W.DMG or ev in W.HEAL) and len(f) > k + 1 and f[k + 1] in gname and not f[k].startswith('Player-'): owner.setdefault(f[k], gname[f[k + 1]])
    who = lambda g: gname.get(g) or owner.get(g)
    S = {p: C.defaultdict(C.Counter) for p in G}
    n = {p: C.Counter() for p in G}
    big, low, ilvl, maxhp, casts = {}, {}, {}, {}, {p: C.Counter() for p in G}
    minute = C.defaultdict(C.Counter); hurt = C.Counter(); worst = None; kills = 0; evades = {}
    pet_deaths, recent, kicks, bosses, cur, enemy = [], C.defaultdict(list), C.defaultdict(C.Counter), [], None, {}
    for t, ev, f in R:
        if ev == 'ENCOUNTER_START':
            cur = {'name': f[2], 'start': t, 'at': W.hms(t), 'dmg': C.Counter(), 'mobs': C.Counter()}; continue
        if ev == 'ENCOUNTER_END' and cur:
            cur.update(secs=max(1, round(t - cur['start'])), end=t, win=f[5] == '1'); bosses.append(cur); cur = None; continue
        if len(f) < 9: continue
        s, d = who(f[1]), gname.get(f[5])
        if ev == 'UNIT_DIED':
            if f[5].startswith('Creature-') and f[5] not in summoned: kills += 1
            elif f[5].startswith('Pet-') and f[5] in owner and not (pet_deaths and pet_deaths[-1].get('sacrificed') and pet_deaths[-1]['pet'] == f[6] and pet_deaths[-1]['at'] >= W.hms(t - 2)): pet_deaths.append({'at': W.hms(t), 'pet': f[6], 'owner': owner[f[5]]})
            continue
        if ev == 'SPELL_INSTAKILL' and f[5] in owner: pet_deaths.append({'at': W.hms(t), 'pet': f[6], 'owner': owner[f[5]], 'sacrificed': f[10]})
        if ev == 'PARTY_KILL' and s: n[s]['kb'] += 1
        if 'EVADE' in f and s and f[5].startswith('Creature'): evades.setdefault(f[6], []).append(W.hms(t))
        if ev == 'SPELL_INTERRUPT' and s and len(f) > 13: kicks[f[13]][s] += 1; n[s]['kicks'] += 1
        if ev == 'SPELL_DISPEL' and s: n[s]['purges' if f[5].startswith('Creature') else 'cleanses'] += 1
        if ev == 'SPELL_CAST_SUCCESS' and f[1] in gname:
            casts[s][f[10]] += 1
            if len(f) > 20 and f[12] == f[1] and f[-1].isdigit(): ilvl[s] = int(f[-1])
        if ev == 'SWING_MISSED' and d: n[d]['avoid'] += 1
        if ev == 'SWING_DAMAGE_LANDED' and d: n[d]['hit'] += 1
        k = 9 if ev.startswith('SWING') else 12
        if len(f) > k + 4 and f[k] in gname and f[k + 2].isdigit() and f[k + 3].isdigit() and int(f[k + 3]):
            p, hp, mx = gname[f[k]], int(f[k + 2]), int(f[k + 3]); maxhp[p] = mx
            if hp > 0 and hp / mx < low.get(p, {'q': 9})['q']: low[p] = {'q': round(hp / mx, 3), 'hp': hp, 'max': mx, 'at': W.hms(t)}
        if ev not in W.DMG and ev not in W.HEAL: continue
        j = suffix(f, k)
        if j is None or j >= len(f) or not f[j].lstrip('-').isdigit(): continue
        amt, spell = int(f[j]), 'Melee' if ev == 'SWING_DAMAGE' else f[10]
        if ev in W.HEAL:
            if s:
                over = int(f[j + 2]) if f[j + 2].lstrip('-').isdigit() else 0
                eff = max(amt - max(over, 0), 0)
                n[s]['healing'] += eff; S[s]['healto'][d or 'Pets'] += eff
                if d != s: n[s]['healed_others'] += eff
            continue
        if s and not f[5].startswith(('Player-', 'Pet-')) and f[5] not in summoned:
            pet = f[1] not in gname; label = f'Pet: {spell}' if pet else spell
            n[s]['damage'] += amt; S[s]['spells'][label] += amt; minute[int((t - a) // 60)][s] += amt
            if pet: n[s]['pet'] += amt
            if cur: cur['dmg'][s] += amt; cur['mobs'][(f[6], npc(f[5]))] += amt
            if amt > big.get(s, {'amt': 0})['amt']: big[s] = {'amt': amt, 'spell': label, 'target': f[6], 'at': W.hms(t)}
        if d and f[1] not in gname:
            n[d]['taken'] += amt; hurt[f[2]] += amt; recent[d] = recent[d][-12:] + [(t, f[2], spell, amt)]
            e = enemy.setdefault((f[2], npc(f[1])), [0, t, t]); e[0] += amt; e[2] = t
            if not worst or amt > worst['amt']: worst = {'amt': amt, 'who': d, 'from': f[2], 'spell': spell, 'at': W.hms(t)}
    # players: class, role, colour
    ng = {k.replace(' ', '-'): v for k, v in (nv or {}).get('group', {}).items()}
    info = {gname[g]: ng.get(v) or ng.get(v.split('-')[0]) or {} for g, v in full.items()}
    cls = {}
    for p in G:
        cls[p] = info[p].get('class') or max(TELLS, key=lambda c: sum(casts[p][x] for x in TELLS[c].split('|')))
        if not info[p].get('class') and not sum(casts[p][x] for x in TELLS[cls[p]].split('|')): cls[p] = None
    role = {p: 'damage' for p in G}
    heal = [p for p in G if n[p]['healed_others'] > 1.2 * n[p]['damage'] and cls[p] in ('PRIEST', 'PALADIN', 'SHAMAN', 'DRUID', None)]
    if not heal: heal = [max(G, key=lambda p: n[p]['healed_others'])] if max(n[p]['healed_others'] for p in G) else []
    for p in heal: role[p] = 'healer'
    rest = [p for p in G if role[p] == 'damage' and cls[p] in ('WARRIOR', 'PALADIN', 'DRUID', 'SHAMAN', None)]
    if rest: role[max(rest, key=lambda p: n[p]['hit'] + n[p]['avoid'])] = 'tank'
    G.sort(key=lambda p: (ORDER[role[p]], -n[p]['damage']))
    prev = next((x['group'] for x in reversed(W.nova()) if x['end'] and a - 8 * 3600 < x['end'] <= a), {})  # levels leaving the run before this one
    players = []
    for p in G:
        c = COLORS[cls[p]][min(sorted(q for q in G if cls[q] == cls[p]).index(p), 1)]  # by name, so colors stay put all night
        g = next(x for x, v in gname.items() if v == p)
        players.append({'name': p, 'full': full[g], 'class': cls[p], 'role': role[p], 'color': c, 'level': info[p].get('level'),
                        'entered': (nv or {}).get('entered') if p == me else None, 'safe_level': (prev.get(full[g].replace('-', ' ')) or {}).get('level'), 'ilvl': ilvl.get(p), 'damage': n[p]['damage'], 'pet': n[p]['pet'],
                        'healing': n[p]['healing'], 'taken': n[p]['taken'], 'kb': n[p]['kb'], 'kicks': n[p]['kicks'], 'cleanses': n[p]['cleanses'],
                        'purges': n[p]['purges'], 'avoid_pct': round(100 * n[p]['avoid'] / max(1, n[p]['avoid'] + n[p]['hit'])),
                        'top': S[p]['spells'].most_common(6), 'healto': S[p]['healto'].most_common(6), 'biggest': big.get(p), 'low': low.get(p),
                        'casts': casts[p].most_common(15), 'won': []})
    armory_levels(players, b)
    model = E.Model(R, gname, summoned, suffix)
    consumables(allrows, run, gname, players, model)
    look = C.Counter()
    for p, c in model.unknown.items():
        for (sid, nm2), v in c.items():
            if v > .03 * model.total[p]: look[f'{sid} {nm2} ({p})'] = max(look[f'{sid} {nm2} ({p})'], v)
    for p in players:
        for (sid, nm2), v in model.unheal[p['name']].items():
            if p['role'] == 'healer' and v > .03 * p['healing']: look[f"{sid} {nm2} ({p['name']})"] = v
    # bosses
    out = []
    for x in bosses:
        mobs = [{'name': m, 'npc': i, 'dmg': v} for (m, i), v in x['mobs'].most_common(4) if i]
        main = next((m for m in mobs if m['name'] == x['name']), mobs[0] if mobs else {})
        out.append({'name': x['name'], 'at': x['at'], 'start': x['start'], 'end': x['end'], 'secs': x['secs'], 'win': x['win'], 'dmg': dict(x['dmg']),
                    'npc': main.get('npc'), 'mobs': mobs})
    rv = V.review(R, gname, who, summoned, bosses, suffix)
    for z, b0 in zip(out, bosses): z['left'] = b0['left']
    # loot rolls
    loot, rolls = W.chat_loot(a, b + 180), []
    if loot is not None:
        first = {v.replace('-', ' '): gname[g] for g, v in full.items()}
        nm = lambda s: me if s == 'You' else first.get(s) or (s.split(' ')[0] if s.split(' ')[0] in G else None)
        R2, D = [], []
        for t, x in loot:
            if m := W.re.match(r'^(Need|Greed) Roll - (\d+) for (.+) by (.+)$', x): R2.append((t, m[1], int(m[2]), m[3], nm(m[4])))
            elif m := W.re.match(r'^(.+?) won: (.+)$', x):
                p = nm(m[1])
                if not p: continue
                rr = [r for r in R2 if r[3] == m[2] and t - r[0] < 3]; w = next((r for r in rr if r[4] == p), None)
                seen = [q for q, i in D if i == m[2] and q <= t]
                boss = next((z['name'] for z in out if z['win'] and seen and 0 <= seen[-1] - z['end'] <= 8), None)
                rolls.append({'item': m[2], 'id': W.item_id(idx, m[2]), 'who': p, 'type': w[1].lower() if w else None, 'roll': w[2] if w else None,
                              'others': sorted((r[2] for r in rr if r[4] != p), reverse=True), 'boss': boss, 'at': W.hms(t)})
                next(q for q in players if q['name'] == p)['won'].append(len(rolls) - 1)
            elif not W.re.search(r'has selected|have selected|passed on|Roll - |everyone passed', x, W.re.I): D.append((t, x))
    mins = math.ceil((b - a) / 60)
    fact = {'dungeon': run['name'], 'instance': run['id'], 'date': W.day(a), 'start': a, 'end': b, 'from': W.hms(a)[:5], 'to': W.hms(b)[:5],
            'minutes': round((b - a) / 60), 'fight_secs': round(model.fight), 'look_up': sorted(look), 'avg_level': round(nv['avg']) if nv and nv.get('avg') else None, 'log': run['log'], 'logger': me,
            'players': players, 'bosses': out, 'deaths': rv['deaths'], 'review': {k: v for k, v in rv.items() if k != 'deaths'}, 'pet_deaths': pet_deaths, 'kills': kills, 'worst_hit': worst,
            'hurt': hurt.most_common(6), 'interrupts': [[k, dict(v)] for k, v in sorted(kicks.items(), key=lambda a: -sum(a[1].values()))],
            'per_minute': [dict(minute[i]) for i in range(mins)], 'rolls': rolls, 'has_chat_log': loot is not None, 'has_nova': bool(nv),
            'evades': evades, 'dangerous': [{'name': k[0], 'npc': k[1], 'dmg': v[0], 'from': W.hms(v[1]), 'to': W.hms(v[2])}
                                            for k, v in sorted(enemy.items(), key=lambda a: -a[1][0])[:10]]}
    folder = W.OUT / f"{W.day(a)}-{W.slug(run['name'])}-{W.hms(a)[:5].replace(':', '')}"
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / 'facts.json').exists():  # a health chart added earlier survives a rerun
        old = json.loads((folder / 'facts.json').read_text(encoding='utf-8'))
        if old.get('trace'): fact['trace'] = old['trace']
    (folder / 'facts.json').write_text(json.dumps(fact, indent=1, ensure_ascii=False), encoding='utf-8')
    return folder, fact


def show(folder, x):
    P = print
    P(f"\n=== {x['dungeon']}  {x['date']} {x['from']}-{x['to']} ({x['minutes']} min)  avg level {x['avg_level']}\nfolder: {folder}")
    arm = [f"{p['name']} {p['level']}{'+' if p['level_old'] else ''} ({W.day(p['level_at'])} {W.hms(p['level_at'])[:5]})" for p in x['players'] if p.get('level_at')]
    if not x['has_nova']: P(f"!! No Nova record: exit time estimated, levels {'from the Armory' if arm else 'missing'}. A logout or /reload, then a rerun, gives the exact ones.")
    if arm: P('!! ARMORY LEVELS and when it last updated each. A + is from before the run ended, so the real level may be higher:', ', '.join(arm))
    if not x['has_chat_log']: P('!! No chat log: no loot rolls. /chatlog turns it on.')
    P(f"fight time {x['fight_secs']} s of {x['end'] - x['start']:.0f} s")
    if x['look_up']: P('!! LOOK UP the scaling of these spells (SKILL.md, step 2), then rerun:', x['look_up'])
    for p in x['players']:
        lv = f"{p['entered']}->{p['level']}" if p['entered'] and p['entered'] != p['level'] else f"{p['level']}{'+' if p.get('level_old') else ''}"
        P(f"\n{p['name']}: {p['class']} {p['role']}, level {lv}, ilvl {p['ilvl']} | dmg {p['damage']:,} (pet {p['pet']:,}) heal {p['healing']:,} taken {p['taken']:,} "
          f"| kb {p['kb']} kicks {p['kicks']} cleanses {p['cleanses']} purges {p['purges']} avoid {p['avoid_pct']}%")
        P('  top', p['top'][:5]); P('  heals', p['healto'][:4]); P('  biggest', p['biggest'], '| low', p['low']); P('  casts', p['casts'][:12])
        P('  used', [(u['name'], u['at']) for u in p['used']])
        P('  missing', [m['name'] + (f" (had {m['instead_of']})" if m.get('instead_of') else '') + (f" (ran out {m['ran_out']})" if m.get('ran_out') else '') + f": {m['dps']} {m['kind']}, {m['lost']:,} total" for m in p['missing']])
    P('\nBOSSES'); [P(' ', z['at'], z['name'], f"{z['secs']}s", 'killed' if z['win'] else 'WIPE', 'npc', z['npc'], z['dmg']) for z in x['bosses']]
    P('DEATHS'); [P(' ', d) for d in x['deaths']]
    r = x['review']; P(f"PACE {r['pulls']} pulls, {r['rest_secs']} s between them, longest breaks", r['breaks'])
    P('CASTS [spell, started, stopped, landed, damage]', r['casts']); P('CLOSE CALLS', r['close'])
    h = V.history(x)
    if h: P('EARLIER RUNS HERE', [(y['date'], V.numbers(y)) for y in h[:5]], 'NOW', V.numbers(x))
    for p in x['players']: P('NEXT', p['name'], [(m['name'], m['dps'] if m['kind'] in ('dps', 'hps') else m['kind'], 'used' if m['had'] else '') for m in p['next']])
    P('PETS LOST', x['pet_deaths']); P('WORST HIT', x['worst_hit']); P('HURT MOST', x['hurt'])
    P('INTERRUPTS', x['interrupts']); P('EVADED', {k: [v[0], v[-1], len(v)] for k, v in x['evades'].items()})
    P('DANGEROUS ENEMIES'); [P(' ', d) for d in x['dangerous']]
    P('ROLLS'); [P(' ', r['at'], r['item'], r['id'], '->', r['who'], r['type'], r['roll'], 'beat', r['others'], '|', r['boss']) for r in x['rolls']]


def trace(folder, player, enemy, t1, t2):
    path = W.pathlib.Path(folder) / 'facts.json'; x = json.loads(path.read_text(encoding='utf-8'))
    day = W.dt.datetime.fromtimestamp(x['start'])

    def at(s):
        h, m, c = map(int, s.split(':')); t = day.replace(hour=h, minute=m, second=c, microsecond=0)
        return (t if t.timestamp() >= x['start'] - 60 else t + W.dt.timedelta(days=1)).timestamp()
    a, b = at(t1), at(t2); A, B, ident = [], [], None
    for t, ev, f in W.rows({'log': x['log'], 'start': a + 3600, 'end': b}):
        if t < a or len(f) < 9: continue
        k = 9 if ev.startswith('SWING') else 12
        if len(f) > k + 4 and f[k + 2].isdigit() and f[k + 3].isdigit() and int(f[k + 3]):
            q = [round(t - a, 1), round(100 * int(f[k + 2]) / int(f[k + 3]), 1)]
            nm = f[2] if f[k] == f[1] else f[6] if f[k] == f[5] else ''
            if nm.split('-')[0] == player and f[k].startswith('Player-'): A.append(q)
            elif nm == enemy: B.append(q); ident = npc(f[k])
    if not A or not B: raise SystemExit(f'No health data for {player if not A else enemy} in that window.')
    dedupe = lambda s: [p for i, p in enumerate(s) if not i or p[1] != s[i - 1][1]] + [s[-1]]
    x['trace'] = {'player': player, 'enemy': enemy, 'npc': ident, 'secs': round(b - a), 'P': dedupe(A), 'E': dedupe(B)}
    path.write_text(json.dumps(x, indent=1, ensure_ascii=False), encoding='utf-8')
    print(f"trace saved: {player} low {min(A, key=lambda q: q[1])}, {enemy} (npc {ident}) low {min(B, key=lambda q: q[1])}, {round(b - a)} s")


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
    for c in ('list', 'make'):
        q = sub.add_parser(c); q.add_argument('--hours', type=float); q.add_argument('--pick'); q.add_argument('--all', action='store_true')
    q = sub.add_parser('trace'); [q.add_argument(z) for z in ('folder', 'player', 'enemy', 't1', 't2')]
    o = ap.parse_args()
    if o.cmd == 'trace': trace(o.folder, o.player, o.enemy, o.t1, o.t2); sys.exit()
    runs = W.find_runs(o.hours); last = W.session(runs)
    if not runs: raise SystemExit('No dungeon runs in the combat logs. Was combat logging on?')
    if o.cmd == 'list':
        for i, r in enumerate(runs, 1):
            print(i, '*' if r in last else ' ', W.day(r['start']), f"{W.hms(r['start'])[:5]}-{W.hms(r['end'])[:5]}", r['name'], f"{r['bosses']} pulls", '' if r['nova'] else '(no Nova record)')
        print('* = latest night, what `make` uses by default')
    else:
        pick = [runs[int(i) - 1] for i in o.pick.split(',')] if o.pick else runs if o.all else last
        idx = W.item_index()
        for r in pick: show(*make(r, idx))
