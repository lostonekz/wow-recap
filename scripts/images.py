"""Download the pictures a recap page ships with, into <run folder>/img, and write images.json.

  images.py <run folder>                 characters (official Armory), class, item, spell and consumable icons, plus
                                         whatever <run folder>/sources.json lists
  images.py sheet <run folder>           img/../sheet.png, a contact sheet to look at before publishing

sources.json is written by Claude after looking in the browser (see SKILL.md):
  {"background": "https://wow.zamimg.com/uploads/...jpg",
   "npcs": {"260243": "https://wow.zamimg.com/uploads/screenshots/normal/1307485.png", ...}}
Anything that fails to download is skipped: the page falls back to class icons or leaves the spot out.
"""
import concurrent.futures as cf, io, json, pathlib, re, sys, time, urllib.parse, urllib.request
import wowlog as W
try: from PIL import Image
except ImportError: Image = None

ICON = 'https://wow.zamimg.com/images/wow/icons/large/{}.jpg'
TIP = 'https://nether.wowhead.com/forever/tooltip/{}/{}'
ARMORY = 'https://worldofwarcraft.blizzard.com/en-us/forever/{}/armory/character/{}'
HOSTS = ('wow.zamimg.com', 'render.worldofwarcraft.com')


def fetch(url, tries=2):
    for i in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': W.UA}), timeout=25).read()
        except Exception as e:
            code = getattr(e, 'code', 0)
            if code in (403, 404) or i + 1 == tries: print(f'  skipped {url.split("?")[0]}: {e}'); return None
            time.sleep(2)


def save(data, path, box=None, crop=False, photo=False):
    """Write as a small WebP when Pillow is there, else as the original bytes. Returns the served path."""
    if not data: return None
    if not Image:
        ext = '.png' if data[:4] == b'\x89PNG' else '.webp' if data[8:12] == b'WEBP' else '.jpg'
        path.with_suffix(ext).write_bytes(data); return f'img/{path.stem}{ext}'
    im = Image.open(io.BytesIO(data)); im.load()
    if photo: im = im.convert('RGB')
    if crop and im.mode == 'RGBA' and im.getbbox(): im = im.crop(im.getchannel('A').point(lambda v: 255 if v > 12 else 0).getbbox() or im.getbbox())
    if box: im.thumbnail(box, Image.LANCZOS)
    im.save(path.with_suffix('.webp'), quality=82, method=6)
    return f'img/{path.stem}.webp'


def main(folder):
    folder = pathlib.Path(folder); img = folder / 'img'; img.mkdir(exist_ok=True)
    x = json.loads((folder / 'facts.json').read_text(encoding='utf-8'))
    src = json.loads((folder / 'sources.json').read_text(encoding='utf-8')) if (folder / 'sources.json').exists() else {}
    out = {'icons': {}, 'items': {}, 'spells': {}, 'players': {}, 'npcs': {}, 'background': None}

    def icon(name):
        if not name: return None
        name = name.lower()
        if not re.fullmatch(r'[\w.\-]+', name): return None
        if name not in out['icons']:
            have = list(img.glob(f'i-{name}.*'))
            out['icons'][name] = f'img/{have[0].name}' if have else save(fetch(ICON.format(name)), img / f'i-{name}')
        return out['icons'][name]

    def tip(kind, i):
        d = fetch(TIP.format(kind, i)); j = json.loads(d) if d else {}
        return i, {'name': j.get('name'), 'quality': j.get('quality', 1), 'icon': j.get('icon')}

    with cf.ThreadPoolExecutor(4) as ex:  # gentle on purpose
        items = dict(ex.map(lambda i: tip('item', i), sorted({r['id'] for r in x['rolls'] if r['id']})))
    for i, t in items.items(): out['items'][i] = {'quality': t['quality'], 'img': icon(t['icon'])}
    for p in x['players']:
        for c in p['used'] + p['missing'] + p.get('next', []): icon(c['icon'])
        if p['class']: icon(f"classicon_{p['class'].lower()}")
        region = 'eu' if '-EU' in p['full'].upper() else 'us'
        page = fetch(ARMORY.format(region, urllib.parse.quote(p['full'].lower())))
        m = page and re.search(r'https://render\.worldofwarcraft\.com/[\w\-]+/character/[\d/]+-(?=avatar)', page.decode('utf-8', 'replace'))
        if m:
            key = W.slug(p['name'])
            out['players'][p['name']] = {'full': save(fetch(m[0] + 'main-raw.png'), img / f'p-{key}', (620, 620), crop=True),
                                         'avatar': save(fetch(m[0] + 'avatar.jpg'), img / f'a-{key}')}
        else: print(f"  no Armory picture for {p['name']}; the page uses the class icon")
        time.sleep(1)
    for k, u in [('background', src.get('background'))] + list((src.get('npcs') or {}).items()):
        if not u: continue
        if urllib.parse.urlparse(u).hostname not in HOSTS: print(f'  refused {u}: only {HOSTS}'); continue
        if k == 'background': out['background'] = save(fetch(u), img / 'bg', (1600, 1000), photo=True)
        else: out['npcs'][k] = save(fetch(u), img / f'n-{k}', (420, 420), crop=True)
    (folder / 'images.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
    want = {str(b['npc']) for b in x['bosses'] if b['npc']} | ({str(x['trace']['npc'])} if x.get('trace') else set())
    print(f"characters {sum(1 for p in out['players'].values() if p['full'])}/{len(x['players'])}, items {sum(1 for i in out['items'].values() if i['img'])}/{len(x['rolls'])} rolls, "
          f"enemies {len(want & {k for k, v in out['npcs'].items() if v})}/{len(want)}, background {'yes' if out['background'] else 'NO'}, "
          f"{sum(f.stat().st_size for f in img.iterdir()) // 1024} KB{'' if Image else ' (Pillow missing: pip install pillow makes them smaller)'}")


def sheet(folder):
    folder = pathlib.Path(folder); fs = sorted(f for f in (folder / 'img').iterdir() if f.name[:2] in ('bg', 'p-', 'n-', 'a-') or f.stem == 'bg')
    s = Image.new('RGB', (1500, 300 * ((len(fs) + 4) // 5)), (60, 64, 70))
    from PIL import ImageDraw
    d = ImageDraw.Draw(s)
    for i, f in enumerate(fs):
        im = Image.open(f).convert('RGBA'); im.thumbnail((290, 270)); s.paste(im, (i % 5 * 300, i // 5 * 300 + 18), im); d.text((i % 5 * 300 + 4, i // 5 * 300 + 2), f.name, fill='white')
    s.save(folder / 'sheet.png'); print(folder / 'sheet.png')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) == 3 and sys.argv[1] == 'sheet': sheet(sys.argv[2])
    elif len(sys.argv) == 2: main(sys.argv[1])
    else: raise SystemExit(__doc__)
