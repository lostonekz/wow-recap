"""Checks the scripts on made-up logs in a temp folder: past midnight, a wipe, a reset, strangers, no addon data.
Needs no game and no network."""
import contextlib, datetime as dt, io, json, os, pathlib, subprocess, sys, tempfile
T = pathlib.Path(tempfile.mkdtemp(prefix='wow-recap-test-')); GAME = T / 'game'; OUT = T / 'out'
(GAME / 'Logs').mkdir(parents=True); (GAME / 'WTF/Account/X/SavedVariables').mkdir(parents=True)
os.environ['WOW_RECAP_OFFLINE'] = '1'  # no Armory lookups from here or from the scripts run below
HERE = pathlib.Path(__file__).parent; ENV = {**os.environ, 'WOW_FOREVER_DIR': str(GAME), 'WOW_RECAP_OUT': str(OUT), 'PYTHONIOENCODING': 'utf-8'}
bad = 0


def check(what, ok):
    global bad; bad += not ok; print('ok  ' if ok else 'FAIL', what)


def run(script, *a): return subprocess.run([sys.executable, str(HERE / script), *a], env=ENV, capture_output=True, text=True, encoding='utf-8')


L = []; t0 = dt.datetime(2026, 12, 31, 23, 50)
def at(s, x): t = t0 + dt.timedelta(seconds=s); L.append(f"{t.month}/{t.day}/{t.year} {t:%H:%M:%S}.{t.microsecond // 1000:03d}0  {x}")
G = {'Aba': ('Player-1-0A', 'Aba-Secretname-Normal-US', '0x511'), 'Bob': ('Player-1-0B', 'Bob-Other-Normal-US', '0x512'), 'Cy': ('Player-1-0C', 'Cy-Third-Normal-US', '0x512')}
def mob(uid, n=77, name='Bad Boss'): return f'Creature-0-1-500-{uid}-{n}-0000000001,"{name}",0xa48,0x80000000'
def adv(g, hp, mx, lv): return f'{g},0000000000000000,{hp},{mx},100,200,50,0,0,0,0,10,10,0,1.00,2.00,0,3.00,{lv}'
def who(p): g, n, f = G[p]; return f'{g},"{n}",{f},0x80000000'
def hit(s, p, uid, amt, sid=7641, sp='Shadow Bolt', sch='0x20'): at(s, f'SPELL_DAMAGE,{who(p)},{mob(uid)},{sid},"{sp}",{sch},{adv("Creature-0-1-500-%s-77-0000000001" % uid, 900, 1000, 30)},{amt},{amt},-1,32,0,0,0,nil,nil,nil,ST')
def swing(s, uid, p, amt): at(s, f'SWING_DAMAGE_LANDED,{mob(uid)},{who(p)},{adv(G[p][0], 500, 1000, 30)},{amt},{amt},-1,1,0,0,0,nil,nil,nil'); at(s, f'SWING_DAMAGE,{mob(uid)},{who(p)},{adv("Creature-0-1-500-%s-77-0000000001" % uid, 900, 1000, 30)},{amt},{amt},-1,1,0,0,0,nil,nil,nil')
def cast(s, p, sid, sp): at(s, f'SPELL_CAST_SUCCESS,{who(p)},0000000000000000,nil,0x80000000,0x80000000,{sid},"{sp}",0x1,{adv(G[p][0], 800, 1000, 35)}')
def heal(s, p, q, amt): at(s, f'SPELL_HEAL,{who(p)},{who(q)},959,"Healing Wave",0x8,{adv(G[q][0], 800, 1000, 35)},{amt},{amt},0,0,nil')


def visit(s, uid, wins):
    at(s, 'ZONE_CHANGE,500,"Test <Keep>",1')
    cast(s + 1, 'Aba', 686, 'Shadow Bolt'); cast(s + 1, 'Bob', 7369, 'Battle Shout'); cast(s + 1, 'Cy', 959, 'Healing Wave')
    for i, w in enumerate(wins):
        b = s + 60 + i * 120; at(b, 'ENCOUNTER_START,9,"Bad Boss",1,5,500')
        for k in range(20): hit(b + k, 'Aba', uid, 100); hit(b + k, 'Bob', uid, 50, 23922, 'Shield Slam', '0x1'); swing(b + k, uid, 'Bob', 40); heal(b + k, 'Cy', 'Bob', 90)
        if not w: at(b + 20, f'UNIT_DIED,0000000000000000,nil,0x80000000,0x80000000,{who("Aba")},0')
        at(b + 21, f'ENCOUNTER_END,9,"Bad Boss",1,5,{w},21000')


at(0, 'COMBAT_LOG_VERSION,22,ADVANCED_LOG_ENABLED,1'); visit(5, 111, [0, 1]); at(400, 'ZONE_CHANGE,1,"Outside",0')
at(420, 'ZONE_CHANGE,500,"Test <Keep>",1'); hit(430, 'Aba', 111, 100); at(440, 'ZONE_CHANGE,1,"Outside",0')      # corpse run: same copy
visit(900, 222, [1]); at(1300, 'ZONE_CHANGE,1,"Outside",0')                                                         # reset: a new copy, after midnight
(GAME / 'Logs/WoWCombatLog-1.txt').write_text('\n'.join(L) + '\nbroken line\n', encoding='utf-8')

r = run('facts.py', 'list'); check('two runs found: the corpse run joins, the reset splits', r.stdout.count('Test <Keep>') == 2)
r = run('facts.py', 'make'); check('facts work with no Nova and no chat log', r.returncode == 0 and 'No Nova record' in r.stdout); r.returncode and print(r.stderr)
F = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(OUT.glob('*/facts.json'))]; D = sorted(OUT.glob('*/'))
a, b = F; P = {p['name']: p for p in a['players']}
check('wipe and kill told apart', [x['win'] for x in a['bosses']] == [False, True])
check('roles from behavior', [P[n]['role'] for n in ('Bob', 'Cy', 'Aba')] == ['tank', 'healer', 'damage'])
check('damage adds up', P['Aba']['damage'] == 4100 and P['Bob']['damage'] == 2000 and P['Bob']['taken'] == 1600); print('    ', {n: (p['damage'], p['taken']) for n, p in P.items()})
check('the death is counted', [d['who'] for d in a['deaths']] == ['Aba'])
check('the second run is after midnight', b['date'] == '2027-01-01' and b['bosses'][0]['at'].startswith('00:'))
import importlib; sys.path.insert(0, str(HERE)); dps = importlib.import_module('dps'); facts = importlib.import_module('facts')
gn = {'Player-1-0A': 'Aba'}; import wowlog
rows = [(q[0], q[1][0], q[1]) for q in map(wowlog.parse, L) if q]; m = dps.Model(rows, gn, set(), facts.suffix)
v = m.lost('Aba', 'WARLOCK', 'Increases spell damage by up to 20 for 1 hour.'); n = sum(1 for h in m.hits['Aba'])
check(f'+20 spell damage on {n} Shadow Bolts = hits x 0.857 x 20', abs(v - n * .857 * 20) < .01)
check('a school elixir does nothing for another school', m.lost('Aba', 'WARLOCK', 'Increases spell Holy damage by up to 40 for 1 hour.') == 0)
check('upgrading counts only the difference', abs(m.lost('Aba', 'WARLOCK', 'spell damage by up to 20', 'spell damage by up to 15') - n * .857 * 5) < .01)
S = {'find': 'A <b>test</b>.', 'lines': {'Aba': 'x', 'Bob': 'y', 'Cy': 'z'}, 'tips': [['a', 'b']], 'moments': [['00:05', 'zzlater'], ['23:55', 'zzearly']]}
(D[0] / 'story.json').write_text(json.dumps(S)); r = run('build.py', str(D[0])); page = (D[0] / 'index.html').read_text(encoding='utf-8')
check('a page builds with no pictures at all', r.returncode == 0 and 'FIX' not in r.stdout); r.returncode and print(r.stdout[:800], r.stderr)
check('names from the log are escaped', 'Test <Keep>' not in page and '<b>test' not in page)
check('moments past midnight come last', page.index('zzearly') < page.index('zzlater'))
S['lines'] = {'Aba': 'Secretname did it', 'Bob': 'y'}; (D[0] / 'story.json').write_text(json.dumps(S)); r = run('build.py', str(D[0]))
check('a surname and a missing player are refused', r.returncode == 1 and 'surname' in r.stdout and 'no line for Cy' in r.stdout)

# ---- deaths, breaks, casts that got through
d = a['deaths'][0]; check('the death has its last hits, and the wipe shows the boss health left', d['wipe'] and d['first'] and d['boss'] == 'Bad Boss' and a['bosses'][0]['left'] == 90 and a['bosses'][1]['left'] == 0)
review = importlib.import_module('review'); X = []
def ev(s, x): t = t0 + dt.timedelta(seconds=s); X.append(wowlog.parse(f'{t.month}/{t.day}/{t.year} {t:%H:%M:%S}.0000  {x}'))
foe = mob(9); pl = who('Aba'); info = lambda hp: adv(G['Aba'][0], hp, 1000, 35)
ev(0, f'SPELL_CAST_SUCCESS,{pl},0000000000000000,nil,0x80000000,0x80000000,6789,"Death Coil",0x20,{info(900)}')
ev(200, f'SPELL_CAST_START,{foe},0000000000000000,nil,0x80000000,0x80000000,9,"Fireball",0x4'); ev(202, f'SPELL_CAST_SUCCESS,{foe},0000000000000000,nil,0x80000000,0x80000000,9,"Fireball",0x4')
ev(202, f'SPELL_DAMAGE,{foe},{pl},9,"Fireball",0x4,{info(100)},800,800,-1,4,0,0,0,nil,nil,nil,ST'); ev(203, f'SPELL_HEAL,{who("Cy")},{pl},959,"Healing Wave",0x8,{info(300)},200,200,0,0,nil')
ev(204, f'SPELL_CAST_START,{foe},0000000000000000,nil,0x80000000,0x80000000,9,"Fireball",0x4'); ev(205, f'SPELL_INTERRUPT,{who("Bob")},{foe},72,"Shield Bash",0x1,9,"Fireball",4')
ev(206, f'SPELL_DAMAGE,{foe},{pl},9,"Fireball",0x4,{info(0)},400,400,100,4,0,0,0,nil,nil,nil,ST'); ev(206, f'UNIT_DIED,0000000000000000,nil,0x80000000,0x80000000,{pl},0')
review.cooldown = lambda sid: 120; names = {v[0]: k for k, v in G.items()}
v = review.review([(q[0], q[1][0], q[1]) for q in X], names, names.get, set(), [], facts.suffix); d = v['deaths'][0]
check('last 10 seconds: damage, healing, killer, cooldown ready', (d['taken'], d['healed'], d['killer'], d['ready'], d['potion']) == (1200, 200, 'Bad Boss', ['Death Coil'], False))
check('casts: two started, one stopped, one landed', v['casts'] == [['Fireball', 2, 1, 1, 1200]]); check('the close call is logged', v['close'] and v['close'][0]['pct'] == 10)

# ---- levels from the Armory when Nova has none
armory = importlib.import_module('armory'); snap = lambda lv, t: f'x,"lastUpdatedTimestamp":{{"epoch":{t * 1000},"iso8601":"z"}},"level":{lv},"media":{{'
check('the Armory level comes with its date, a page without one gives nothing, and offline asks nobody', armory.level(snap(18, 2000)) == (18, 2000.0) and armory.level('<html></html>') is None and armory.page('Aba-Secretname') is None)
check('with no Nova and no Armory the level stays empty', all(p['level'] is None and 'level_at' not in p for p in a['players']))
armory.page = {'A-B': snap(18, 2000), 'C-D': snap(15, 500), 'E-F': snap(60, 2000), 'G-H': ''}.get
Q = [{'full': 'A-B', 'level': None}, {'full': 'C-D', 'level': None}, {'full': 'E-F', 'level': 30}, {'full': 'G-H', 'level': None}]; facts.armory_levels(Q, 1000)
check('levels Nova lacks come from the Armory, marked when older than the run, and Nova wins', [(q['level'], q.get('level_old')) for q in Q] == [(18, False), (15, True), (30, None), (None, None)])
f0 = json.loads((D[0] / 'facts.json').read_text(encoding='utf-8')); f0['players'][0].update(level=15, level_at=500, level_old=True); (D[0] / 'facts.json').write_text(json.dumps(f0), encoding='utf-8')
S['lines'] = {'Aba': 'x', 'Bob': 'y', 'Cy': 'z'}; (D[0] / 'story.json').write_text(json.dumps(S)); r = run('build.py', str(D[0])); page = (D[0] / 'index.html').read_text(encoding='utf-8')
check('an Armory level older than the run shows with a + and names its source', r.returncode == 0 and 'Level 15+' in page and 'official Armory' in page); r.returncode and print(r.stdout[:800], r.stderr)

check('a heal over time is not taken for a direct heal', [e['kind'] for e in dps.effects('Apply Aura: Periodic Heal Value: 89 (SP mod: 0.1) ## Heal Value: 251 (SP mod: 0.714)')] == ['hot', 'heal'])

# ---- every class
for cls, (tell, want, item, use) in {'ROGUE': ('Sinister Strike', 'damage', 'agi', 'Increases Agility by 25 for 1 hour.'), 'HUNTER': ('Arcane Shot', 'damage', 'agi', 'Increases Agility by 25 for 1 hour.'), 'DRUID': ('Moonfire', 'damage', 'agi', 'Increases Agility by 25 for 1 hour.'),
                                     'MAGE': ('Frostbolt', 'damage', 'sp', 'Increases spell damage by up to 20 for 1 hour.'), 'PRIEST': ('Mind Blast', 'damage', 'sp', 'Increases spell damage by up to 20 for 1 hour.')}.items():
    want_lines = facts.WANT[('damage', cls)]; ids = {x['id'] for x in json.load(open(HERE.parent / 'assets/consumables.json', encoding='utf-8'))['items']}
    Z = [(t0.timestamp() + i * 2, 'SWING_DAMAGE', wowlog.parse(f'1/1/2027 01:00:00.0000  SWING_DAMAGE,{who("Aba")},{mob(9)},{adv(G["Aba"][0], 9, 10, 30)},100,100,-1,1,0,0,0,nil,nil,nil')[1]) for i in range(30)]
    Z += [(t0.timestamp() + i * 2, 'RANGE_DAMAGE', wowlog.parse(f'1/1/2027 01:00:00.0000  RANGE_DAMAGE,{who("Aba")},{mob(9)},75,"Auto Shot",0x1,{adv("Creature-0-1-500-9-77-0000000001", 9, 10, 30)},100,100,-1,1,0,0,0,nil,nil,nil,ST')[1]) for i in range(30)]
    Z += [(t0.timestamp() + i * 2, 'SPELL_DAMAGE', wowlog.parse(f'1/1/2027 01:00:00.0000  SPELL_DAMAGE,{who("Aba")},{mob(9)},7641,"Shadow Bolt",0x20,{adv("Creature-0-1-500-9-77-0000000001", 9, 10, 30)},100,100,-1,32,0,0,0,nil,nil,nil,ST')[1]) for i in range(30)]
    got = dps.Model(Z, gn, set(), facts.suffix).lost('Aba', cls, use); r = dps.AP.get(cls, (0, 0, 0))
    hand = 30 * 20 * .857 if item == 'sp' else 30 * 25 * r[1] / 14 * 2.0 + 30 * 25 * r[2] / 14 * 2.8
    check(f'{cls.lower()}: has a consumable list, a color, and the estimate matches a hand calculation ({hand:.0f})', set(i for l in want_lines for i in facts.LINES[l]) <= ids and cls in facts.COLORS and abs(got - hand) < 1)

# ---- last time, the night page, prices, the picture
S['lines'] = {'Aba': 'x', 'Bob': 'y', 'Cy': 'z'}; S['tips'] = [['Do <this>', 'because']]
for q in D: (q / 'story.json').write_text(json.dumps(S)); r = run('build.py', str(q))
pages = [(q / 'index.html').read_text(encoding='utf-8') for q in D]
check('the second run is compared with the first, the first with nothing', 'Against last time' in pages[1] and 'Against last time' not in pages[0] and 'Run number 2' in pages[1])
check('deaths and tips are on the page', 'How we died' in pages[0] and 'How we died' not in pages[1] and 'Do &lt;this&gt;' in pages[0] and 'wipe${' in pages[0])
check('the note on which casts are counted shows only with the cast bars', all(('interrupted at least once' in g) == ('Casts we could have stopped' in g) for g in pages) and any('Next time' in g and 'Casts we could have stopped' not in g for g in pages))
r = run('night.py', '2026-12-31'); check('the night joins both sides of midnight', r.returncode == 0 and 'AWARD MATERIAL' in r.stdout and 'Aba 6,100' in r.stdout); r.returncode and print(r.stderr)
(OUT / '2026-12-31-night/night.json').write_text(json.dumps({'find': 'f', 'awards': {n: ['a', 'b'] for n in G}})); r = run('night.py', '2026-12-31'); check('the night page builds with no prices or pictures', r.returncode == 0 and 'FIX' not in r.stdout); r.returncode and print(r.stdout[-500:], r.stderr)
prices = importlib.import_module('prices'); item = b'\x41' + b'a'  # {"9155": {"m": 7300, "h": {"2535": 7300}}} the way the game saves it
blob = b'\xa1\x449155' + b'\xa2\x41m\x19\x1c\x84\x41h\xa1\x442535\x19\x1c\x84'
(GAME / 'WTF/Account/X/SavedVariables/Auctionator.lua').write_bytes(b'AUCTIONATOR_PRICE_DATABASE = {\r\n["Realm"] = {\r\n"' + blob + b'",\r\n},\r\n}\r\nAUCTIONATOR_X = 1\r\n')
wowlog.GAME = GAME; check('auction prices are read', prices.load() == {9155: {'copper': 7300, 'day': '2026-12-10'}})
# the client can skip the ZONE_CHANGE on the way in: two copies back to back, then a third too short to count
L.clear(); at(5000, 'ZONE_CHANGE,1,"Test <Keep> door",0'); BOSS = 'ENCOUNTER_START,9,"Bad Boss",1,5,500'
for i in range(60): hit(5010 + i * 5, 'Aba', 333, 100)
at(5100, BOSS); at(5400, 'ZONE_CHANGE,1,"Test <Keep> door",0'); hit(5402, 'Aba', 333, 100)
for i in range(60): hit(5410 + i * 5, 'Aba', 444, 100)
at(5500, BOSS); at(5800, 'ZONE_CHANGE,1,"Outside",0'); hit(5801, 'Aba', 555, 100)
(GAME / 'Logs/WoWCombatLog-3.txt').write_text('\n'.join(L), encoding='utf-8'); R = [q for q in wowlog.find_runs() if q['uid'] in ('333', '444', '555')]
check('runs are found when the log never says the dungeon was entered', [(q['uid'], q['bosses'], q['name'], round(q['end'] - q['start'])) for q in R] == [('333', 1, 'Test <Keep>', 295), ('444', 1, 'Test <Keep>', 295)] and not any(q['id'] == 1 for q in wowlog.find_runs())); print('    ', [(q['uid'], q['bosses'], q['name'], round(q['end'] - q['start'])) for q in R])
(GAME / 'Logs/WoWCombatLog-3.txt').unlink()
L.clear(); at(0, 'ZONE_CHANGE,1,"Outside",0')
for i in range(40):
    if i == 20: at(100 + i * 3 - 1, f'SPELL_AURA_APPLIED,{who("Aba")},{who("Aba")},11390,"Arcane Elixir",0x1,BUFF')
    hit(100 + i * 3, 'Aba', 5, (117 if i >= 20 else 100) + i % 3)
(GAME / 'Logs/WoWCombatLog-2.txt').write_text('\n'.join(L), encoding='utf-8'); os.utime(GAME / 'Logs/WoWCombatLog-1.txt', (1, 1))
r = run('dps.py', 'check', 'Aba', 'Arcane Elixir'); check('the checker measures +17 for +20 spell damage on Shadow Bolt and agrees', 'expected +17.1 agrees' in r.stdout); 'agrees' in r.stdout or print(r.stdout, r.stderr)
try:
    import PIL; r = run('card.py', str(D[0])); check('the Discord picture works with no pictures to use', r.returncode == 0 and (D[0] / 'card.png').exists()); r.returncode and print(r.stderr)
    from PIL import Image
    for q, n in zip(D, ('Aba', 'Bob')): Image.new('RGBA', (40, 80), (200, 30, 30, 255)).save(q / 'p.png'); (q / 'images.json').write_text(json.dumps({'players': {n: {'full': 'p.png'}}}))
    night = OUT / '2026-12-31-night'; run('night.py', '2026-12-31'); crew = json.loads((night / 'night-facts.json').read_text(encoding='utf-8'))['crew']; r = run('card.py', str(night))
    check('the picture of a night shows players from each of its runs', r.returncode == 0 and (night / 'card.png').exists() and {c['name'] for c in crew} == {'Aba', 'Bob'} and len({c['pic'] for c in crew}) == 2); r.returncode and print(r.stderr)
except ImportError: print('skip the picture: no Pillow here')
print('\nall good' if not bad else f'\n{bad} failed'); print(T); sys.exit(bool(bad))
