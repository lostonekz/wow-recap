"""The whole night on one page: every dungeon, an award for each player, and the shopping list for next time.

  night.py <night folder or date> [run folder ...]   writes ~/wow-recaps/<date>-night/index.html and prints material
                                                     for night.json; without run folders, takes every run of that date's night
"""
import collections as C, datetime as dt, html, json, math, pathlib, re, sys
import build as B
import prices as P
import review as V
import wowlog as W

H = B.H
CHARGES = {20744: 5, 20746: 5, 20750: 5, 20749: 5, 20745: 5, 20747: 5, 20748: 5}  # uses in one bottle of oil


def runs_of(date):
    xs = sorted((json.loads(p.read_text(encoding='utf-8')) | {'folder': p.parent} for p in W.OUT.glob('*/facts.json')), key=lambda x: x['start'])
    out = [x for x in xs if x['date'] == date]
    for x in xs:  # past midnight still belongs to the night
        if out and x not in out and 0 < x['start'] - out[-1]['end'] < 4 * 3600: out.append(x)
    return out


def merge(xs):
    """Per player over the night, keyed by full character name."""
    out = {}
    for x in xs:
        for p in x['players']:
            q = out.setdefault(p['full'], {'name': p['name'], 'full': p['full'], 'class': p['class'], 'role': p['role'], 'color': p['color'], 'runs': 0, 'secs': 0, 'rolls': [], 'won': 0, 'deaths': 0, 'lost': 0, 'biggest': None,
                                            **{k: 0 for k in ('damage', 'healing', 'taken', 'kb', 'kicks', 'cleanses', 'purges')}})
            for k in ('damage', 'healing', 'taken', 'kb', 'kicks', 'cleanses', 'purges'): q[k] += p[k]
            q['runs'] += 1; q['secs'] += x['fight_secs']; q['won'] += len(p['won']); q['level'], q['level_old'], q['ilvl'], q['role'] = p['level'], p.get('level_old'), p['ilvl'], p['role']
            q['deaths'] += sum(d['who'] == p['name'] for d in x['deaths']); q['lost'] += sum(m['lost'] for m in p['missing'] if m['kind'] == 'dps')
            if p['biggest'] and (not q['biggest'] or p['biggest']['amt'] > q['biggest']['amt']): q['biggest'] = p['biggest']
            q['next'] = p['next']; q.setdefault('all_next', []).append({m['id']: m for m in p['next']})
    return list(out.values())


def shopping(players, hours, db):
    for p in players:
        p['buy'] = []
        for m in p['next']:
            seen = [r[m['id']] for r in p['all_next'] if m['id'] in r]
            uses = math.ceil(hours * 60 / (m['minutes'] or 60)); qty = math.ceil(uses / CHARGES.get(m['id'], 1)); pr = db.get(m['id'])
            gain = sum(s['dps'] for s in seen) / len(seen); cost = pr['copper'] * qty if pr else None
            p['buy'].append({**m, 'qty': qty, 'cost': cost, 'day': pr and pr['day'], 'gain': round(gain, 1), 'rate': gain / (cost / 10000) if cost and m['kind'] == 'dps' else 0, 'mana': m['kind'] == 'mana' and round(sum(s['lost'] for s in seen) / len(seen))})
        p['buy'].sort(key=lambda b: ({'dps': 0, 'hps': 1, 'mana': 2, 'survive': 3}[b['kind']], -b['rate'], -b['gain']))
        p['cost'] = sum(b['cost'] or 0 for b in p['buy'])
    return players


def main(a, folders):
    date = re.search(r'\d{4}-\d\d-\d\d', a)[0]
    xs = [json.loads((pathlib.Path(f) / 'facts.json').read_text(encoding='utf-8')) | {'folder': pathlib.Path(f)} for f in folders] or runs_of(date)
    if not xs: raise SystemExit(f'No recaps made for {date} yet: run facts.py first.')
    xs.sort(key=lambda x: x['start']); out = W.OUT / f'{date}-night'; out.mkdir(exist_ok=True)
    hours = max(1, math.ceil((xs[-1]['end'] - xs[0]['start']) / 3600)); ps = shopping(merge(xs), hours, P.load())
    ps.sort(key=lambda p: ({'tank': 0, 'damage': 1, 'healer': 2}[p['role']], p['name']))
    print('AWARD MATERIAL, per night')
    for k in ('damage', 'healing', 'taken', 'kb', 'kicks', 'cleanses', 'purges', 'won', 'deaths'): print(f'  {k}:', ', '.join(f"{p['name']} {p[k]:,}" for p in sorted(ps, key=lambda p: -p[k])))
    print('  biggest hit:', ', '.join(f"{p['name']} {p['biggest']['amt']:,} {p['biggest']['spell']}" for p in sorted((p for p in ps if p['biggest']), key=lambda p: -p['biggest']['amt'])))
    rs = [r for x in xs for r in x['rolls'] if r['roll']]
    print('  best winning rolls:', [(r['who'], r['roll'], r['item']) for r in sorted(rs, key=lambda r: -r['roll'])[:5]], 'close ones:', [(r['who'], r['roll'], r['others'][0], r['item']) for r in rs if r['others'] and r['roll'] - r['others'][0] <= 2])
    print('SHOPPING for', hours, 'h'); [print(' ', p['name'], P.gold(p['cost']), [(b['qty'], b['name'], b['gain'] if b['kind'] in ('dps', 'hps') else b['kind'], P.gold(b['cost']) if b['cost'] else 'no price', b['day']) for b in p['buy']]) for p in ps]
    story = out / 'night.json'
    if not story.exists(): print(f'Now write {story} and run this again.'); return 0
    s = json.loads(story.read_text(encoding='utf-8')); err = []
    ims = [json.loads((x['folder'] / 'images.json').read_text(encoding='utf-8')) if (x['folder'] / 'images.json').exists() else {} for x in xs]
    st = [json.loads((x['folder'] / 'story.json').read_text(encoding='utf-8')) if (x['folder'] / 'story.json').exists() else {} for x in xs]

    def pic(i, rel, alt='', cls=''):
        u = B.uri(xs[i]['folder'], rel) if rel else ''
        return f'<img src="{u}" alt="{html.escape(alt)}"{cls}>' if u else ''
    icons = {}
    for x, im in zip(xs, ims):
        for k, v in (im.get('icons') or {}).items():
            if v: icons.setdefault(k, (x['folder'], v))
    ico = lambda n: (lambda z: f'<img src="{B.uri(*z)}" alt="">' if z else '<span></span>')(icons.get((n or '').lower()))
    face = {}; full = {}
    for im, x in zip(ims, xs):
        for p in x['players']:
            z = (im.get('players') or {}).get(p['name'], {})
            if z.get('avatar'): face[p['full']] = (x['folder'], z['avatar'])
            if z.get('full'): full[p['full']] = (x['folder'], z['full'])
    best = {id(b) for b in sorted((b for p in ps for b in p['buy'] if b['rate'] and not b['had']), key=lambda b: -b['rate'])[:3]}
    cards = ''
    for i, (x, im, t) in enumerate(zip(xs, ims, st)):
        art = x['folder'] / 'artifact.json'; url = json.loads(art.read_text())['url'] if art.exists() else None
        k = len({b['name'] for b in x['bosses'] if b['win']}); body = f'{pic(i, im.get("background"))}<div><h3>{H(x["dungeon"])}{(lambda z: f", run {z[0]}" if z[1] > 1 else "")(V.twin(x))}</h3><p>{H(t.get("find", ""))}</p><span>{x["from"]} to {x["to"]}, {x["minutes"]} min, {k} bosses, {len(x["deaths"])} deaths</span>' + (f'<em>Open the full recap</em>' if url else '') + '</div>'
        cards += f'<a class="run" href="{html.escape(url)}" target="_blank" rel="noopener">{body}</a>' if url else f'<div class="run">{body}</div>'
    aw = s.get('awards', {}); five = ''
    for p in ps:
        if p['name'] not in aw: err.append(f"night.json has no award for {p['name']}"); continue
        av = f'<img src="{B.uri(*face[p["full"]])}" alt="">' if p['full'] in face else '<span></span>'
        five += f'<article style="--c:{p["color"]}"><div class="who">{av}<div><h3>{H(p["name"])}</h3><div class="role"><b>{H(aw[p["name"]][0])}</b></div></div></div><p>{H(aw[p["name"]][1])}</p></article>'
    big = {k: max(p[k] for p in ps) for k in ('damage', 'healing', 'taken', 'kb', 'kicks', 'cleanses') + (('won',) if any(x['has_chat_log'] for x in xs) else ())}
    fast = max(ps, key=lambda p: p['damage'] / p['secs'])
    tab = '<tr><th>Whole night</th><th>DPS</th><th>Damage</th><th>Healing</th><th>Taken</th><th>Killing blows</th><th>Interrupts</th><th>Cleanses</th>' + ('<th>Rolls won</th>' if 'won' in big else '') + '</tr>' + ''.join(
        f'<tr><td style="color:{p["color"]};font-weight:700">{H(p["name"])}</td><td{" class=top" if p is fast else ""}>{round(p["damage"] / p["secs"])}</td>' + ''.join(f'<td{" class=top" if p[k] == big[k] and p[k] else ""}>{B.kk(p[k]) if k in ("damage", "healing", "taken") else p[k]}</td>' for k in big) + '</tr>' for p in ps)
    val = lambda b: {'dps': f"+{b['gain']} DPS", 'hps': f"+{b['gain']} HPS", 'mana': f"+{b['mana']:,} mana a run", 'survive': 'survival'}[b['kind']]
    days = sorted({b['day'] for p in ps for b in p['buy'] if b['day']})
    old = lambda z: f" on {dt.date.fromisoformat(z).day} {dt.date.fromisoformat(z):%b}" if z and z != days[-1] else ''
    shop = ''.join(f'<div><h3 style="color:{p["color"]}">{H(p["name"])} <small>{("level %s%s, " % (p["level"], "+" if p["level_old"] else "")) if p["level"] else ""}about {P.gold(p["cost"])}</small></h3>' + ''.join(
        f'<div class="it m">{ico(b["icon"])}<span>{b["qty"]}x {H(b["name"])}{" <mark>best value</mark>" if id(b) in best else ""}<small>{H(B.effect(b["use"]))}, {P.gold(b["cost"]) + (" in all" if b["qty"] > 1 else "") + old(b["day"]) if b["cost"] else "no price seen"}{", already used tonight" if b["had"] else ""}</small></span><b>{val(b)}</b></div>' for b in p['buy']) + '</div>' for p in ps if p['buy'])
    d = dt.datetime.fromtimestamp(xs[0]['start'])
    tot = lambda k: sum(p[k] for p in ps); kills = sum(len({b['name'] for b in x['bosses'] if b['win']}) for x in xs)
    figs = [[kills, 'bosses killed'], [sum(len(x['deaths']) for x in xs), 'player deaths'], [f"{sum(x['minutes'] for x in xs)} min", 'in dungeons'], [B.kk(tot('damage')), 'group damage'], [B.kk(tot('healing')), 'group healing'], [tot('kicks'), 'casts stopped']]
    order = []
    for i, p in enumerate(p for p in ps if p['full'] in full): order.insert(len(order) if i % 2 else 0, (i, p))
    size = {'tank': 100, 'damage': 90, 'healer': 86}
    crew = ''.join(f'<img src="{B.uri(*full[p["full"]])}" alt="{H(p["name"])}" data-h="{size[p["role"]]}" style="position:relative;z-index:{20 - i}">' for i, p in order)
    css = re.search(r'<style>(.*?)</style>', (W.SKILL / 'assets/template.html').read_text(encoding='utf-8'), re.S)[1]
    pal = {'bg': '#101418', 'bg2': '#181e24', 'ink': '#eef1f2', 'acc': '#ffb454', **(st[0].get('palette') or {}), **s.get('palette', {})}
    css = css.replace('__VARS__', ';'.join(f'--{k}:{v}' for k, v in pal.items() if re.fullmatch(r'#[0-9a-fA-F]{6}', v))).replace('__COLS__', str(min(5, len(ps)))) + '''
.runs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:20px}.run{position:relative;display:flex;align-items:flex-end;min-height:260px;border-radius:12px;overflow:hidden;color:var(--ink);text-decoration:none;background:var(--bg2)}
.run>img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.run::after{content:"";position:absolute;inset:0;background:linear-gradient(0deg,var(--bg) 8%,transparent 95%)}.run>div{position:relative;z-index:1;padding:20px}.run h3{font:700 24px/1.1 Cinzel,Georgia,serif;margin:0 0 6px}.run p{font-size:16px;margin-bottom:6px}.run span{color:var(--mute);font-size:14px}.run em{display:block;font-style:normal;font-weight:700;color:var(--acc);margin-top:8px}.run:hover em,.run:focus-visible em{text-decoration:underline}
.scroll{overflow-x:auto}.cmp .top{font-weight:700;color:var(--acc)}.shop{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:28px 40px}.shop h3{font-size:19px}.shop h3 small{color:var(--mute);font-weight:400;font-size:14px}.shop .it{border-top:1px solid var(--line);padding:7px 0}.shop .it.m>b{font-size:14px}mark{background:var(--acc);color:var(--bg);border-radius:4px;padding:0 6px;font-size:12px;font-weight:700;white-space:nowrap}'''
    title = f'The night of {d.day} {d:%b}'; ds = C.Counter(x['dungeon'] for x in xs); ns = [k + {1: '', 2: ' twice'}.get(v, f' {v} times') for k, v in ds.items()]; names = ' and '.join([', '.join(ns[:-1]), ns[-1]] if len(ns) > 1 else ns)
    page = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{H(title)}</title>
<meta name="claude:search" content="{html.escape(f'One page for a night of WoW Forever dungeons: {names}. Group totals, an award for each player, a table of the night, links to each dungeon recap, and a shopping list with auction prices and the expected gain of each consumable for the next session. Dark page with the characters standing together.')}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cinzel:wght@600;700&family=Source+Sans+3:wght@400;600;700&display=swap"><style>{css}</style></head><body>
<header class="band hero">{pic(0, ims[0].get('background'))}<div class="wrap"><div class="txt"><h1>{H(title)}</h1><p class="when">{H(names)}</p><p class="find">{H(s.get('find', ''))}</p><div class="figs">{''.join(f'<div class="fig{" hi" if i < 2 else ""}"><b>{H(a)}</b><span>{H(b)}</span></div>' for i, (a, b) in enumerate(figs))}</div></div><div class="crew">{crew}</div></div></header>
<section class="band"><div class="wrap"><h2>The dungeons</h2><div class="runs">{cards}</div></div></section>
<section class="band alt"><div class="wrap"><h2>Awards</h2><p class="sub">One each, from the combat log.</p><div class="five">{five}</div></div></section>
<section class="band"><div class="wrap"><h2>The night in numbers</h2><p class="sub">DPS counts fighting time only. The best of each column is highlighted.</p><div class="scroll"><table class="cmp">{tab}</table></div></div></section>
<section class="band alt"><div class="wrap"><h2>Shopping list for next time</h2><p class="sub">Enough for {hours} hour{'s' if hours > 1 else ''} each, at the level everyone has now. The gain is an estimate from tonight's own hits, each item on its own. Prices are the lowest seen on our auction house{f", last scanned {dt.date.fromisoformat(days[-1]).day} {dt.date.fromisoformat(days[-1]):%b}" if days else ""}, so check before buying.{" A level with a + is from the official Armory, last updated there before the run ended, so the real level may be higher." if any(p["level_old"] for p in ps) else ""}</p><div class="shop">{shop}</div></div></section>
<footer class="band foot"><div class="wrap">Sources: the combat log, Nova Instance Tracker, Auctionator's saved prices, and Wowhead for item effects and spell scaling. Whether every elixir here stacks with the others in Forever has not been tested. Armor and health items add survival, not DPS. The log does not record food. Pictures are from the official Armory and Wowhead. World of Warcraft images are © Blizzard Entertainment. This is a fan page.</div></footer>
<script>document.querySelectorAll('.crew img').forEach(i=>{{const f=()=>{{i.style.flexGrow=i.dataset.h*i.naturalWidth/i.naturalHeight}};i.complete&&i.naturalWidth?f():i.addEventListener('load',f)}})</script></body></html>'''
    if not s.get('find'): err.append('night.json has no "find"')
    for n in set(aw) - {p['name'] for p in ps}: err.append(f'award for {n}, who did not play')
    err += B.surnames(ps, page)
    (out / 'index.html').write_text(page, encoding='utf-8'); (out / 'night-facts.json').write_text(json.dumps({'title': title, 'figs': figs, 'names': names,
        'crew': [{'name': p['name'], 'role': p['role'], 'color': p['color'], 'pic': str(full[p['full']][0] / full[p['full']][1])} for p in ps if p['full'] in full]}), encoding='utf-8')  # everyone who played, for the picture
    print(f'{title}: {len(page) // 1024} KB'); [print('FIX:', e) for e in err]
    print(json.dumps({'title': title, 'icon': 'campfire', 'files': [{'as': 'index.html', 'path': str((out / 'index.html').resolve())}]}))
    return 1 if err else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) < 2: raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2:]))
