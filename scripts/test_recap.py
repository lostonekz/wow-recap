"""Checks the scripts on made-up logs in a temp folder: past midnight, a wipe, a reset, strangers, no addon data.
Needs no game and no network."""
import contextlib, datetime as dt, io, json, os, pathlib, subprocess, sys, tempfile
T = pathlib.Path(tempfile.mkdtemp(prefix='wow-recap-test-')); GAME = T / 'game'; OUT = T / 'out'
(GAME / 'Logs').mkdir(parents=True); (GAME / 'WTF/Account/X/SavedVariables').mkdir(parents=True)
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
S = {'find': 'A <b>test</b>.', 'lines': {'Aba': 'x', 'Bob': 'y', 'Cy': 'z'}, 'moments': [['00:05', 'zzlater'], ['23:55', 'zzearly']]}
(D[0] / 'story.json').write_text(json.dumps(S)); r = run('build.py', str(D[0])); page = (D[0] / 'index.html').read_text(encoding='utf-8')
check('a page builds with no pictures at all', r.returncode == 0 and 'FIX' not in r.stdout); r.returncode and print(r.stdout[:800], r.stderr)
check('names from the log are escaped', 'Test <Keep>' not in page and '<b>test' not in page)
check('moments past midnight come last', page.index('zzearly') < page.index('zzlater'))
S['lines'] = {'Aba': 'Secretname did it', 'Bob': 'y'}; (D[0] / 'story.json').write_text(json.dumps(S)); r = run('build.py', str(D[0]))
check('a surname and a missing player are refused', r.returncode == 1 and 'surname' in r.stdout and 'no line for Cy' in r.stdout)
print('\nall good' if not bad else f'\n{bad} failed'); print(T); sys.exit(bool(bad))
