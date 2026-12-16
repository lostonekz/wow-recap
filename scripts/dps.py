"""Estimate what each missing consumable would have added, from the player's own hits in the log.

Spells: hits x (spell's scaling x extra spell power) x crits, misses and resists as they really happened.
Weapon: every swing and weapon ability gains the stone's damage plus attack power / 14 x weapon speed, after the
        armor reduction and crits each hit really had (the log gives damage before and after both).
Scaling comes from assets/spells.json, copied from Wowhead's Forever spell pages. A spell that is not there is
left out of the sum and reported, so a number can be low but is not invented.
"""
import collections as C, json, re
import wowlog as W

SCHOOL = {'holy': 2, 'fire': 4, 'nature': 8, 'frost': 16, 'shadow': 32, 'arcane': 64}
# Attack power per point of Strength and Agility (melee), and Agility for ranged. Classic ratios. Warrior Strength was
# checked in the log on 14 Dec 2026 (+8 Strength gave +18 attack power with buffs); the others are not checked yet.
AP = {'WARRIOR': (2, 0, 0), 'PALADIN': (2, 0, 0), 'SHAMAN': (2, 0, 0), 'DRUID': (2, 1, 0), 'ROGUE': (1, 1, 0), 'HUNTER': (1, 1, 2)}


def gives(use):
    """What an item's use text adds, as numbers."""
    g = lambda p: (lambda m: int(m[1]) if m else 0)(re.search(p, use))
    s = re.search(r'spell (\w+) damage by up to (\d+)', use)
    return {'sp': g(r'spell damage(?: and healing)? by up to (\d+)'), 'school': {SCHOOL[s[1].lower()]: int(s[2])} if s and s[1].lower() in SCHOOL else {},
            'heal': g(r'(?:healing done by spells and effects|spell damage and healing) by up to (\d+)'), 'str': g(r'Strength(?: and \w+)? by (\d+)'), 'agi': g(r'Agility(?: and \w+)? by (\d+)'),
            'wd': g(r'weapon damage by (\d+)') or g(r'damage of a blunt weapon by (\d+)'), 'crit': g(r'critical (?:chance on a melee weapon|hit) by (\d+)'),
            'mp5': g(r'(?:regenerate|[Rr]egenerate|restores) (\d+) mana'), 'survive': bool(re.search(r'health by|armor by|health and', use))}


def effects(text):
    out = []
    for part in text.split('##'):
        base = re.search(r'Value: (-?\d+)', part); sp = re.search(r'SP mod: ([\d.]+)', part)
        kind = ('weapon' if re.search(r'Weapon Damage', part) else 'dot' if re.search(r'Periodic Damage|Periodically Leech', part) else 'direct' if 'School Damage' in part or 'Health Leech' in part
                else 'hot' if 'Periodic Heal' in part else 'heal' if re.search(r'\bHeal\b', part) else None)
        if kind: out.append({'kind': kind, 'base': int(base[1]) if base else 0, 'sp': float(sp[1]) if sp else 0, 'pct': '- %' in part, 'norm': 'Normalized' in part})
    return out


class Model:
    def __init__(self, R, gname, summoned, suffix):
        self.book = {int(k): (v[0], effects(v[1])) for k, v in json.load(open(W.SKILL / 'assets/spells.json', encoding='utf-8')).items()}
        self.hits = C.defaultdict(list); self.total = C.Counter(); gaps = C.defaultdict(C.Counter); last = {}; sp = C.Counter(); times = []; self.unknown = C.defaultdict(C.Counter); self.unheal = C.defaultdict(C.Counter)
        for t, ev, f in R:
            p = gname.get(f[1]) if len(f) > 8 else None
            if not p: continue
            if ev == 'SPELL_CAST_SUCCESS' and len(f) > 18 and f[12] == f[1] and f[17].isdigit(): sp[p] = int(f[17])
            if ev in ('SWING_DAMAGE', 'SWING_MISSED'):
                if p in last and t - last[p] < 5: gaps[p][round(t - last[p], 1)] += 1
                last[p] = t
            heal = ev in W.HEAL
            if ev not in W.DMG and not heal: continue
            if not heal and (f[5].startswith(('Player-', 'Pet-')) or f[5] in summoned): continue
            k = 9 if ev.startswith('SWING') else 12; j = suffix(f, k)
            if j is None or j + 2 >= len(f) or not f[j].lstrip('-').isdigit(): continue
            amt, raw = int(f[j]), f[j + 1]; raw = int(raw) if raw.isdigit() and int(raw) else amt
            if heal: real = max(0, amt - max(0, int(f[j + 2]) if f[j + 2].lstrip('-').isdigit() else 0))
            else: real = amt; times.append(t); self.total[p] += amt
            sid = 0 if k == 9 else int(f[9])
            kind = 'swing' if k == 9 else 'shot' if ev == 'RANGE_DAMAGE' or (sid and f[10] in ('Auto Shot', 'Shoot')) else ('hot' if 'PERIODIC' in ev else 'heal') if heal else 'dot' if 'PERIODIC' in ev else 'direct'
            if kind not in ('swing', 'shot') and sid not in self.book: (self.unheal if heal else self.unknown)[p][(sid, f[10])] += amt
            self.hits[p].append((t, sid, '' if k == 9 else f[10], kind, int(f[11], 16) if k == 12 else 1, real, amt, raw, sp[p]))
        self.speed = {p: max((s for s in c if s >= 1.2), key=lambda s: c[s], default=2.6) for p, c in gaps.items()}
        times.sort(); self.fight = max(1, sum(min(b - a, 5) for a, b in zip(times, times[1:]) if b - a <= 5))
        # expected non-crit size of each spell, against what really landed: catches talents, capped so odd spells cannot run away
        self.boost = {}
        for p, hs in self.hits.items():
            for key in {(h[1], h[3]) for h in hs}:
                e = [x for x in self.book.get(key[0], (0, []))[1] if x['kind'] == key[1]]; same = [h for h in hs if (h[1], h[3]) == key and h[7]]
                want = sum(x['base'] + x['sp'] * (sum(h[8] for h in same) / len(same)) for x in e) / len(e) if e and same else 0
                self.boost[p, key] = min(1.35, max(1, (sum(h[7] for h in same) / len(same)) / want)) if want else 1

    def lost(self, p, cls, new, old=None, since=0, heal=False):
        """Damage (or effective healing) the item would have added from `since` on."""
        a, b = gives(new), gives(old or ''); d = {k: a[k] - b[k] for k in ('sp', 'heal', 'str', 'agi', 'wd', 'crit')}
        r = AP.get(cls, (0, 0, 0)); ap, rap = d['str'] * r[0] + d['agi'] * r[1], d['agi'] * r[2]; speed = self.speed.get(p, 2.6); out = 0
        for t, sid, name, kind, school, real, amt, raw, sp in self.hits[p]:
            if t < since or not raw: continue
            landed = real / raw  # armor, resists, crits and overhealing of this very hit
            if kind in ('heal', 'hot'):
                if heal:
                    for x in self.book.get(sid, (0, []))[1]:
                        if x['kind'] == kind: out += x['sp'] * d['heal'] * landed * self.boost[p, (sid, kind)]
                continue
            if heal: continue
            if kind == 'swing': out += (d['wd'] + ap / 14 * speed) * landed + d['crit'] / 100 * raw * .7; continue
            if kind == 'shot':
                if cls == 'HUNTER': out += rap / 14 * 2.8 * landed
                continue
            if sid not in self.book: continue
            fx = self.book[sid][1]; extra = d['sp'] + sum(v for s, v in {**a['school']}.items() if s & school) - sum(v for s, v in b['school'].items() if s & school)
            same = [x for x in fx if x['kind'] == kind]
            if same: out += sum(x['sp'] for x in same) / len(same) * extra * landed * self.boost[p, (sid, kind)]
            w = [x for x in fx if x['kind'] == 'weapon'] if kind == 'direct' else []
            if w:
                pct = next((x['base'] / 100 for x in w if x['pct']), 1); sw = (3.3 if speed > 2.9 else 2.4) if any(x['norm'] for x in w) else speed
                out += (pct * (d['wd'] + ap / 14 * sw) + sum(x['sp'] for x in w) * extra) * landed
        return out


def estimate(model, p, m, use_old, since, secs):
    """Adds kind / lost / dps to a missing-consumable entry."""
    g = gives(m['use']); n = p['name']; run = max(0, secs)
    if p['role'] == 'healer' and g['heal']: v, kind = model.lost(n, p['class'], m['use'], use_old, since, heal=True), 'hps'
    elif g['mp5']: m.update(kind='mana', lost=round((g['mp5'] - gives(use_old or '')['mp5']) / 5 * run), dps=0); return
    elif g['survive'] and not (g['str'] or g['agi']): m.update(kind='survive', lost=0, dps=0); return
    else: v, kind = model.lost(n, p['class'], m['use'], use_old, since), 'dps'
    m.update(kind=kind, lost=round(v), dps=round(v / model.fight, 1))


# ---- checking the estimate against real hits --------------------------------------------------------
def check(player, buff, hours=24):
    """Average hit with and without a consumable, per spell and target, next to what the model expects."""
    import datetime as dt, os
    import facts as F
    cat = json.load(open(W.SKILL / 'assets/consumables.json', encoding='utf-8'))['items']
    it = next((x for x in cat if x['name'].lower() == buff.lower()), None)
    if not it: raise SystemExit(f'{buff!r} is not in assets/consumables.json')
    book = {int(k): effects(v[1]) for k, v in json.load(open(W.SKILL / 'assets/spells.json', encoding='utf-8')).items()}
    g = gives(it['use']); H = C.defaultdict(lambda: ([], [])); until = 0; cls = None; swings = []; seen = C.Counter()
    for path in W.logs():
        if os.path.getmtime(path) < dt.datetime.now().timestamp() - hours * 3600: continue
        until = 0
        for raw in open(path, encoding='utf-8', errors='replace'):
            q = W.parse(raw)
            if not q or len(q[1]) < 11: continue
            t, f = q; ev = f[0]
            if f[9].isdigit() and int(f[9]) == it['spell'] and (f[6] if 'AURA' in ev else f[2]).split('-')[0] == player:
                if ev in ('SPELL_AURA_APPLIED', 'SPELL_AURA_REFRESH', 'SPELL_CAST_SUCCESS'): until = t + it['minutes'] * 60
                elif ev == 'SPELL_AURA_REMOVED': until = 0
                continue
            if f[2].split('-')[0] != player or not f[3].startswith('0x') or not int(f[3], 16) & 7: continue
            if ev == 'SPELL_CAST_SUCCESS': seen[f[10]] += 1
            if ev not in W.DMG or not f[5].startswith('Creature'): continue
            k = 9 if ev.startswith('SWING') else 12; j = F.suffix(f, k)
            if j is None or not f[j + 1].isdigit(): continue
            if k == 9: swings.append(t)
            kind = 'dot' if 'PERIODIC' in ev else 'direct'
            H[('Melee', 0, kind, 1, f[6]) if k == 9 else (f[10], int(f[9]), kind, int(f[11], 16), f[6])][t < until].append(int(f[j + 1]))
    cls = max(F.TELLS, key=lambda c: sum(seen[x] for x in F.TELLS[c].split('|')))
    gaps = C.Counter(round(b - a, 1) for a, b in zip(swings, swings[1:]) if 1.2 <= b - a < 5); speed = gaps.most_common(1)[0][0] if gaps else 2.6
    r = AP.get(cls, (0, 0, 0)); ap = g['str'] * r[0] + g['agi'] * r[1]; got = False
    print(f'{player} ({cls}), {it["name"]}: {it["use"]}\nspell, target: average before armor and crits, without -> with, measured gain against expected')
    for (name, sid, kind, school, target), (off, on) in sorted(H.items(), key=lambda z: -len(z[1][0]) - len(z[1][1])):
        if min(len(off), len(on)) < 15: continue
        m = lambda v: sum(v) / len(v); sd = lambda v: (sum((x - m(v)) ** 2 for x in v) / (len(v) - 1)) ** .5
        fx = [x for x in book.get(sid, []) if x['kind'] == kind]; want = (sum(x['sp'] for x in fx) / len(fx) if fx else 0) * (g['sp'] + sum(v for s, v in g['school'].items() if s & school))
        if sid == 0: want = g['wd'] + ap / 14 * speed
        elif any(x['kind'] == 'weapon' for x in book.get(sid, [])): continue
        err = 2 * (sd(off) ** 2 / len(off) + sd(on) ** 2 / len(on)) ** .5; gain = m(on) - m(off); got = True
        print(f'  {name}, {target}: {m(off):.1f} ({len(off)}) -> {m(on):.1f} ({len(on)}), gain {gain:+.1f} +-{err:.1f}, expected {want:+.1f}', 'agrees' if abs(gain - want) <= max(err, .1 * want) else 'DIFFERS: fix the scaling or note it')
    if not got: print('  Not enough hits. Needs 15 or more of the same spell on the same target, both with and without it, with combat logging on.')


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) in (4, 5) and sys.argv[1] == 'check': check(sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) == 5 else 24)
    else: raise SystemExit('usage: dps.py check <Player> "<Consumable>" [hours back]')
