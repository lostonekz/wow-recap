"""Shared readers for the WoW: Forever files a recap needs. Everything here is read-only.

Combat log (v22, advanced fields), Nova Instance Tracker, and the loot lines of the chat log.
Set WOW_FOREVER_DIR if the game is not in the default folder.
"""
import csv, datetime as dt, glob, os, pathlib, re

GAME = pathlib.Path(os.environ.get('WOW_FOREVER_DIR') or r'C:\Program Files (x86)\World of Warcraft\_forever_')
SKILL = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(os.environ.get('WOW_RECAP_OUT') or pathlib.Path.home() / 'wow-recaps')
UA = 'wow-recap/1.0'
DMG = {'SWING_DAMAGE', 'SPELL_DAMAGE', 'SPELL_PERIODIC_DAMAGE', 'RANGE_DAMAGE', 'DAMAGE_SHIELD', 'DAMAGE_SPLIT'}
HEAL = {'SPELL_HEAL', 'SPELL_PERIODIC_HEAL'}
STAMP = re.compile(r'^(\d+)/(\d+)/(\d+) (\d+):(\d+):(\d+)\.(\d+)\S*  (.*)$')


def hms(t): return dt.datetime.fromtimestamp(t).strftime('%H:%M:%S')
def day(t): return dt.datetime.fromtimestamp(t).strftime('%Y-%m-%d')
def slug(s): return re.sub(r'[^a-z0-9]+', '-', s.lower().replace("'", '')).strip('-')


def parse(raw):
    """One log line -> (epoch seconds, fields), or None. Local time, so a run past midnight just works."""
    m = STAMP.match(raw.rstrip('\r\n'))
    if not m: return None
    mo, d, y, h, mi, s, ms = (int(x) for x in m.groups()[:7])
    try:
        t = dt.datetime(y, mo, d, h, mi, s).timestamp() + ms / 10 ** len(m[7])
        return t, next(csv.reader([m[8]]))
    except (ValueError, StopIteration, csv.Error):
        return None


def logs(): return sorted(glob.glob(str(GAME / 'Logs' / 'WoWCombatLog*.txt')), key=os.path.getmtime)


# ---- SavedVariables ---------------------------------------------------------------------------
TOK = re.compile(r'\s*(?:--[^\n]*\n\s*)*("(?:[^"\\]|\\.)*"|[{}\[\]=,;]|-?[\d.]+(?:e[+-]?\d+)?|\w+)', re.S)


def lua_table(text, var):
    """Parse one top-level table of a SavedVariables file into dicts (arrays become dicts keyed 1..n)."""
    m = re.search(r'^' + re.escape(var) + r'\s*=\s*', text, re.M)
    if not m: return {}
    pos = m.end()

    def tok():
        nonlocal pos
        k = TOK.match(text, pos)
        if not k: raise ValueError(f'bad Lua near {text[pos:pos + 40]!r}')
        pos = k.end()
        return k[1]

    def val(t):
        if t == '{':
            out, n = {}, 1
            while True:
                t = tok()
                if t == '}': return out
                if t in ',;': continue
                if t == '[':
                    key = val(tok()); tok(); tok()
                    out[key] = val(tok())
                else:
                    out[n] = val(t); n += 1
        if t[0] == '"': return re.sub(r'\\(.)', lambda m: {'n': '\n'}.get(m[1], m[1]), t[1:-1])
        if t in ('true', 'false', 'nil'): return {'true': True, 'false': False}.get(t)
        return float(t) if re.search(r'[.e]', t) else int(t)
    return val(tok())


def nova():
    """Instance records written by Nova Instance Tracker: [{name, start, end, id, group, entered, player}].
    The file is only written at logout or /reload, so a run from the current login can be missing."""
    out = []
    for p in glob.glob(str(GAME / 'WTF/Account/*/SavedVariables/NovaInstanceTracker.lua')):
        try: db = lua_table(open(p, encoding='utf-8', errors='replace').read(), 'NITdatabase')
        except (ValueError, OSError): continue
        stack = [db]
        while stack:
            x = stack.pop()
            if not isinstance(x, dict): continue
            if 'instanceName' in x and 'enteredTime' in x:
                if x.get('type') not in ('party', 'raid', None): continue
                end = x.get('leftTime') or 0
                out.append({'name': x['instanceName'], 'id': x.get('instanceID'), 'start': x['enteredTime'],
                            'end': end if end > x['enteredTime'] else None, 'player': x.get('playerName', ''),
                            'entered': x.get('enteredLevel'), 'avg': x.get('groupAverage'),
                            'group': {n: {'level': g.get('level'), 'class': g.get('classEnglish')}
                                      for n, g in (x.get('group') or {}).items() if isinstance(g, dict)}})
            else: stack.extend(v for v in x.values() if isinstance(v, dict))
    uniq = {(r['id'], r['start']): r for r in out}
    return sorted(uniq.values(), key=lambda r: r['start'])


# ---- runs -------------------------------------------------------------------------------------
OPEN = (0, 1)  # map ids of the two continents


def find_runs(hours=None):
    """Every dungeon run in the combat logs, oldest first. A run is a stay in one copy of an instance:
    the instance copy id inside creature GUIDs tells a reset apart from walking out and back in.
    The client sometimes logs no ZONE_CHANGE on the way in (15 Dec 2026), so a dungeon is also found by the
    creatures of its copy turning up while the log still says open world."""
    segs = []; names = {}
    uid_re = re.compile(r'(?:Creature|Vehicle)-0-\d+-(\d+)-(\d+)-')
    for path in logs():
        if hours and os.path.getmtime(path) < dt.datetime.now().timestamp() - hours * 3600: continue
        cur, last_raw = None, None

        def close():
            nonlocal cur
            if cur and last_raw:
                p = parse(last_raw)
                if p: cur['end'] = max(cur['end'], p[0])
            if cur:
                segs.append(cur)
                for (i, u), (a, b, n) in cur.pop('inside').items():
                    if n >= 50: segs.append({**cur, 'id': i, 'uid': u, 'start': a, 'end': b, 'bosses': sum(x == i and a - 60 <= t <= b + 60 for t, x in cur['pulls']), 'hidden': True})
                cur['bosses'] = sum(x in (cur['id'], None) for t, x in cur.pop('pulls'))
            cur = None
        with open(path, encoding='utf-8', errors='replace') as fh:
            for raw in fh:
                head = raw[20:60]
                if 'ZONE_CHANGE' in head or 'COMBAT_LOG_VERSION' in head:
                    close()
                    p = parse(raw)
                    if p and p[1][0] == 'ZONE_CHANGE':
                        cur = {'log': path, 'id': int(p[1][1]), 'name': p[1][2], 'start': p[0], 'end': p[0], 'uid': None, 'bosses': 0, 'inside': {}, 'pulls': []}
                        if cur['id'] not in OPEN: names[cur['id']] = cur['name']
                elif cur:
                    if cur['uid'] is None and (m := uid_re.search(raw)) and int(m[1]) == cur['id']: cur['uid'] = m[2]
                    if cur['id'] in OPEN:
                        for i, u in set(uid_re.findall(raw)):
                            if int(i) in OPEN: continue
                            p = parse(raw)
                            if p: z = cur['inside'].setdefault((int(i), u), [p[0], p[0], 0]); z[1] = p[0]; z[2] += 1
                    if 'ENCOUNTER_START' in head:
                        p = parse(raw)
                        if p: cur['pulls'].append((p[0], int(p[1][5]) if len(p[1]) > 5 and p[1][5].isdigit() else None))
                last_raw = raw
        close()
    runs = []
    for s in sorted(segs, key=lambda s: s['start']):
        p = next((r for r in reversed(runs) if s['uid'] and r['uid'] == s['uid'] and r['id'] == s['id'] and r['log'] == s['log']), None)
        if p:  # back in the same copy after a corpse run or a trip outside; what happened outside is not part of the run
            p['away'].append((p['end'], s['start'])); p['end'] = s['end']; p['bosses'] += s['bosses']
        else: runs.append({**s, 'away': []})
    nv = nova()
    for r in runs:
        n = [x for x in nv if x['id'] == r['id'] and x['start'] < r['end'] and (x['end'] or x['start'] + 6 * 3600) > r['start']]
        r['nova'] = n[-1] if n else None
        if r.pop('hidden', None): r['name'] = n[-1]['name'] if n else names.get(r['id'], r['name'])
        if n:
            r['start'] = min(r['start'], n[0]['start'])
            if n[-1]['end']: r['end'] = n[-1]['end']
    runs = [r for r in runs if r['nova'] or r['bosses']]
    if hours:
        since = dt.datetime.now().timestamp() - hours * 3600
        runs = [r for r in runs if r['end'] >= since]
    return runs


def session(runs, gap=4):
    """The latest night: walk back from the last run while breaks stay under `gap` hours."""
    out = []
    for r in reversed(runs):
        if out and out[-1]['start'] - r['end'] > gap * 3600: break
        out.append(r)
    return out[::-1]


def rows(run):
    out = []
    with open(run['log'], encoding='utf-8', errors='replace') as fh:
        for raw in fh:
            p = parse(raw)
            if p and run['start'] - 3600 <= p[0] <= run['end'] + 1: out.append((p[0], p[1][0], p[1]))
    return out


def chat_loot(a, b):
    """Only '  Loot: ' lines of the chat log. Conversations in that file are private: never widen this filter."""
    p = GAME / 'Logs' / 'WoWChatLog.txt'
    if not p.exists() or os.path.getmtime(p) < a: return None  # chat logging was off for this run
    out, year = [], dt.datetime.fromtimestamp(b).year
    with open(p, encoding='utf-8', errors='replace') as fh:
        for l in fh:
            m = re.match(r'^(\d+)/(\d+) (\d+):(\d+):(\d+)\.(\d+)  Loot: (.+?)\r?$', l)
            if not m: continue
            try: t = dt.datetime(year, *(int(x) for x in m.groups()[:5])).timestamp() + int(m[6]) / 1000
            except ValueError: continue
            if a <= t <= b: out.append((t, m[7]))
    return out


def item_index():
    """Item name -> id, from item links the addons saved and the item lists some addons ship."""
    idx = {}
    for p in glob.glob(str(GAME / 'Interface/AddOns/GearQuestForever*/**/*.lua'), recursive=True):
        if 'Languages' in p: continue
        for m in re.finditer(r'\[(\d+)\]=\{(?:status="ok",)?name="((?:[^"\\]|\\.)+)"', open(p, encoding='utf-8', errors='replace').read()):
            idx.setdefault(m[2].replace('\\"', '"'), int(m[1]))
    for p in glob.glob(str(GAME / 'Interface/AddOns/AtlasLootClassic*/**/*.lua'), recursive=True):
        for m in re.finditer(r'\{\s*\d+,\s*(\d{3,6})[^}\n]*\},?\s*--\s*([^(\n]+)', open(p, encoding='utf-8', errors='replace').read()):
            idx.setdefault(m[2].strip(), int(m[1]))
    for p in glob.glob(str(GAME / 'WTF/Account/**/SavedVariables/*.lua'), recursive=True):
        for m in re.finditer(r'Hitem:(\d+)[^|]*\|h\[([^\]]+)\]', open(p, encoding='utf-8', errors='replace').read()):
            idx[m[2]] = int(m[1])
    return idx


def item_id(idx, name):
    """Exact name, else the base name of a random-suffix item ('Thistlefur Cap of Intellect')."""
    return idx.get(name) or (idx.get(name.rsplit(' of ', 1)[0]) if ' of ' in name else None)
