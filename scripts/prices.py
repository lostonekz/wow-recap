"""Auction prices this PC has already seen, from Auctionator's saved data. Read-only, nothing is asked of the game.
usage: prices.py <item id or name> [...]"""
import datetime as dt, glob, json, re, struct, sys
import wowlog as W

DAY0 = dt.date(2020, 1, 1)  # Auctionator counts days from here


def cbor(b, i=0):
    """The subset of CBOR the game writes."""
    h = b[i]; kind, n = h >> 5, h & 31; i += 1
    if kind == 7:
        if n == 25: return 0.0, i + 2
        if n == 26: return struct.unpack('>f', b[i:i + 4])[0], i + 4
        if n == 27: return struct.unpack('>d', b[i:i + 8])[0], i + 8
        return {20: False, 21: True}.get(n), i
    if n in (24, 25, 26, 27):
        w = 1 << (n - 24); n = int.from_bytes(b[i:i + w], 'big'); i += w
    elif n == 31:  # open-ended
        out = {} if kind == 5 else [] if kind == 4 else b''
        while b[i] != 0xff:
            if kind == 5: k, i = cbor(b, i); v, i = cbor(b, i); out[k] = v
            else: v, i = cbor(b, i); out = out + [v] if kind == 4 else out + (v if isinstance(v, bytes) else v.encode())
        return out, i + 1
    if kind == 0: return n, i
    if kind == 1: return -1 - n, i
    if kind in (2, 3): return b[i:i + n].decode('latin-1'), i + n
    if kind == 4:
        out = []
        for _ in range(n): v, i = cbor(b, i); out.append(v)
        return out, i
    if kind == 5:
        out = {}
        for _ in range(n): k, i = cbor(b, i); v, i = cbor(b, i); out[k] = v
        return out, i
    return cbor(b, i)


def unescape(s):
    return re.sub(rb'\\(\d{1,3}|\r\n|.)', lambda m: bytes([int(m[1])]) if m[1].isdigit() else {b'n': b'\n', b'r': b'\r', b't': b'\t', b'\r\n': b'\n'}.get(m[1], m[1]), s, flags=re.S)


def load():
    """{item id: {'copper': lowest price last seen, 'day': 'YYYY-MM-DD'}} from the newest scan of each item."""
    out = {}
    for p in glob.glob(str(W.GAME / 'WTF/Account/*/SavedVariables/Auctionator.lua')):
        raw = open(p, 'rb').read(); a = raw.find(b'AUCTIONATOR_PRICE_DATABASE'); z = raw.find(b'\nAUCTIONATOR_', a + 10)
        if a < 0: continue
        for m in re.finditer(rb'^()"((?:[^"\\]|\\.)*)",?\r?$', raw[a:z], re.S | re.M):
            try: db, _ = cbor(unescape(m[2]))
            except (IndexError, struct.error, ValueError, TypeError): continue
            if not isinstance(db, dict): continue
            for k, v in db.items():
                if isinstance(v, str):
                    try: v, _ = cbor(v.encode('latin-1'))
                    except (IndexError, struct.error, ValueError, TypeError): continue
                if not str(k).isdigit() or not isinstance(v, dict) or not v.get('m'): continue
                days = [int(d) for d in (v.get('h') or {}) if str(d).isdigit()]
                day = str(DAY0 + dt.timedelta(days=max(days))) if days else None
                if int(k) not in out or (day or '') > (out[int(k)]['day'] or ''): out[int(k)] = {'copper': int(v['m']), 'day': day}
    return out


def gold(c):
    g, s = divmod(round(c / 100), 100)
    return f'{g}g {s}s' if g and s and g < 10 else f'{g}g' if g else f'{s}s' if s else 'under 1s'


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8'); db = load(); idx = {x['name'].lower(): x['id'] for x in json.load(open(W.SKILL / 'assets/consumables.json', encoding='utf-8'))['items']}
    print(len(db), 'items with a price')
    for a in sys.argv[1:]:
        i = int(a) if a.isdigit() else idx.get(a.lower()); p = db.get(i); print(a, i, f"{gold(p['copper'])} on {p['day']}" if p else 'not seen')
