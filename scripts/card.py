"""A picture to drop in Discord: the group, the result and the headline numbers. 1600x900 PNG.
usage: card.py <run folder or night folder> [run folder whose pictures to use]     needs Pillow"""
import json, pathlib, sys
import wowlog as W
try: from PIL import Image, ImageDraw, ImageFont, ImageFilter
except ImportError: raise SystemExit('The picture needs Pillow: pip install pillow')

FONTS = pathlib.Path('C:/Windows/Fonts')


def font(size, *names):
    for n in names:
        if (FONTS / n).exists(): return ImageFont.truetype(str(FONTS / n), size)
    return ImageFont.load_default(size)


def rgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def wrap(d, text, f, width):
    lines = ['']
    for w in text.split():
        if d.textlength((lines[-1] + ' ' + w).strip(), font=f) > width and lines[-1]: lines.append(w)
        else: lines[-1] = (lines[-1] + ' ' + w).strip()
    return lines


def main(folder, source=None):
    import build as B
    folder = pathlib.Path(folder); load = lambda p: json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
    if (folder / 'night.json').exists():
        s, n = load(folder / 'night.json'), load(folder / 'night-facts.json'); date = folder.name[:10]
        src = pathlib.Path(source) if source else max((p.parent for p in W.OUT.glob(f'{date}-*/images.json')), key=lambda p: p.name[-4:])
        title, sub, figs = n['title'], n['names'], [f[:2] for f in n['figs']][:5]; x = load(src / 'facts.json'); crew = None if source else n.get('crew')
    else:
        crew = None; src, s, x = folder, load(folder / 'story.json'), load(folder / 'facts.json'); wipes = sum(not b['win'] for b in x['bosses']); tot = lambda k: sum(p[k] for p in x['players'])
        import review as V; k, n = V.twin(x); title = x['dungeon'] + (f', run {k}' if n > 1 else ''); d = W.dt.datetime.fromtimestamp(x['start']); sub = f"{d:%A} {d.day} {d:%b}, {x['from']} to {x['to']}"
        figs = [[len({b['name'] for b in x['bosses'] if b['win']}), 'bosses'], [len(x['deaths']), 'deaths'], [f"{x['minutes']} min", 'inside'], [B.kk(tot('damage')), 'damage'], [tot('kicks'), 'casts stopped']]
        if wipes: figs[1] = [wipes, 'wipes']
        if not figs[4][0]: figs[4] = [x['kills'], 'kills']  # nothing interrupted: the kill count says more than a zero
    pal = {'bg': '#101418', 'ink': '#eef1f2', 'acc': '#ffb454', **(load(src / 'story.json').get('palette') or {}), **s.get('palette', {})}; im = load(src / 'images.json')
    bg, ink, acc = (rgb(pal[k]) for k in ('bg', 'ink', 'acc')); w, h = 1600, 900
    out = Image.new('RGB', (w, h), bg)
    if im.get('background') and (src / im['background']).exists():
        b = Image.open(src / im['background']).convert('RGB'); k = max(w / b.width, h / b.height); b = b.resize((round(b.width * k), round(b.height * k)), Image.LANCZOS)
        out.paste(b, ((w - b.width) // 2, (h - b.height) // 2))
    # dark on the left for the words and along the floor
    shade = Image.new('L', (w, h)); px = [int(235 * max(0, min(1, 1.15 - i / (w * .62)))) for i in range(w)]
    row = Image.new('L', (w, 1)); row.putdata(px); shade = row.resize((w, h)); floor = Image.new('L', (1, h)); floor.putdata([int(255 * max(0, (j / h - .72) / .28) ** 1.3) for j in range(h)])
    out.paste(bg, (0, 0), shade); out.paste(bg, (0, 0), floor.resize((w, h)))
    # the crew: tank in the middle and in front. A night shows everyone who played in any of its runs
    ps = [(p, src / im['players'][p['name']]['full']) for p in x['players'] if (im.get('players') or {}).get(p['name'], {}).get('full')]; line = []
    if crew: ps = [(p, pathlib.Path(p['pic'])) for p in crew if pathlib.Path(p['pic']).exists()]
    for i, (p, f) in enumerate(ps): line.insert(len(line) if i % 2 else 0, (i, p, f))
    size = {'tank': 1, 'damage': .9, 'healer': .86}; pics = []
    for i, p, f in line:
        c = Image.open(f).convert('RGBA'); pics.append([i, p, c, c.width / c.height * size[p['role']]])
    if pics:
        room, lap = 1010, .80; H = min(560, room / (sum(q[3] for q in pics) * lap + pics[-1][3] * (1 - lap))); x0, at = 560, []
        for i, p, c, a in pics: at.append((i, p, c.resize((round(H * a), round(H * size[p['role']])), Image.LANCZOS), round(x0))); x0 += H * a * lap
        for i, p, c, q in sorted(at, key=lambda z: -z[0]):
            sh = Image.new('RGBA', (w, h)); sh.paste((0, 0, 0, 170), (q, 705 - c.height + 12), c.getchannel('A')); out.paste(Image.alpha_composite(out.convert('RGBA'), sh.filter(ImageFilter.GaussianBlur(12))).convert('RGB')); out.paste(c, (q, 705 - c.height), c)
    d = ImageDraw.Draw(out); head = lambda n: font(n, 'georgiab.ttf', 'timesbd.ttf'); body = lambda n: font(n, 'segoeui.ttf', 'arial.ttf'); bold = lambda n: font(n, 'segoeuib.ttf', 'arialbd.ttf')
    y = 70; big = next((n for n in range(84, 56, -2) if d.textlength(title, font=head(n)) < 700), 74)  # one line if it fits
    for l in wrap(d, title, head(big), 700): d.text((70, y), l, font=head(big), fill=ink); y += round(big * 1.13)
    for l in wrap(d, sub, body(28), 520): d.text((70, y + 8), l, font=body(28), fill=tuple((a * 7 + b * 3) // 10 for a, b in zip(ink, bg))); y += 38
    y += 30
    for l in wrap(d, s.get('find', ''), body(36), 480): d.text((70, y), l, font=body(36), fill=ink); y += 48
    if pics:
        many = len(at) > 5  # a crowd gets smaller names on two rows, so neighbours never touch
        for k, (i, p, c, q) in enumerate(at): d.text((q + c.width // 2, 714 + 24 * (k % 2) if many else 722), p['name'], font=bold(20 if many else 28), fill=rgb(p['color']), anchor='ma', stroke_width=3, stroke_fill=bg)
    for i, (a, b) in enumerate(figs): q = 70 + i * 305; d.text((q, 772), str(a), font=bold(54), fill=acc if i < 2 else ink); d.text((q, 836), str(b), font=body(26), fill=tuple((a * 7 + b * 3) // 10 for a, b in zip(ink, bg)))
    out.save(folder / 'card.png', optimize=True); print(folder / 'card.png', (folder / 'card.png').stat().st_size // 1024, 'KB')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) < 2: raise SystemExit(__doc__)
    main(*sys.argv[1:3])
