"""Rebuild assets/consumables.json from Wowhead's public Forever tooltips.
Only needed when a patch changes consumables or a new one should be recommended.
usage: make_consumables.py   (about 250 small requests)"""
import concurrent.futures as cf, datetime, html, json, pathlib, re, urllib.request
OUT = pathlib.Path(__file__).parent.parent / 'assets' / 'consumables.json'
IDS = {
 'elixir': '2457,2458,2454,250339,250344,250330,3382,6662,3383,3388,3389,6373,3390,3391,250342,3825,250340,250331,250353,250345,3826,8949,17708,8951,9155,9179,9187,9088,13447,9264,20007,9224,21546,13445,8411,12820,8412,8410,246948,8423,8424,250332,13453,250349,250334,250354,250346,13452,13454,9206,20004,250341,250329,250333,250337,250351,250335,250348,250338,250343,250328,250350,250336,250347,20079,20081,20080',
 'potion': '13444,250937,281234,250943,13446,5634,13457,250954,13442,13443,3827,13455,250955,9030,9036,9172,3387,929,13462,247240,3928,2459,3823,2633,3386,6149,250951,250953,247239,13459,1710,6049,13458,241650,12190,6052,18253,2455,5633,3385,13456,13506,20008,6048,250949,247241,5816,247242,6372,13461,5631,6050,250950,118,250936,250935,4623,250940,18841,9144,858,274935,4596,250934,250947,18839,250942,250941,13460,2456,3384,250933,250946,20002,250948,250932,6051,274712,250944,250938,250939,250945',
 'flask': '13512,274274,13511,13510,274275,274273,274276,13513',
 'scroll': '10309,2289,10307,955,10310,10308,3012,4426,2290,10305,3013,1180,954,4419,10306,1711,4425,1181,1712,4422,1478,4424,1477,4421',
 'weapon': '20744,20746,20750,20749,20745,20747,20748,3824,3829,2862,2863,2871,7964,12404,18262,3239,3240,3241,7965,12643',
 'stone': '5512,5511,5509,5510,9421,5522,13602,13603',
 'other': '6452,6453,4390,4378,4394,4852,18588',
}
def get(kind, i):
    req = urllib.request.Request(f'https://nether.wowhead.com/forever/tooltip/item/{i}', headers={'User-Agent': 'wow-recap/1.0'})
    try: j = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e: return i, None, str(e)
    tip = j.get('tooltip', '')
    txt = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', tip)))
    use = re.search(r'Use: (.*?)(?: \(\d+ \w+ Cooldown\)| Max Stack| Sell Price| \d+ Charges|$)', txt)
    sp = re.search(r'Use:.*?/spell=(\d+)', tip, re.S)
    lv = re.search(r'Requires Level (\d+)', txt)
    d = re.search(r'for (\d+) (hour|min|minutes)\b|[Ll]asts (?:for )?(\d+) (hour|min)', txt)
    mins = 0
    if d: mins = int(d[1] or d[3]) * (60 if (d[2] or d[4]) == 'hour' else 1)
    return i, {'id': i, 'name': j['name'], 'kind': kind, 'level': int(lv[1]) if lv else 1, 'icon': j.get('icon'), 'quality': j.get('quality', 1),
               'spell': int(sp[1]) if sp else None, 'minutes': mins, 'use': use[1].strip() if use else ''}, None
if __name__ == '__main__':
    jobs = [(k, int(i)) for k, v in IDS.items() for i in v.split(',')]
    with cf.ThreadPoolExecutor(6) as ex: res = list(ex.map(lambda a: get(*a), jobs))
    items = [r[1] for r in res if r[1]]
    for r in res:
        if not r[1]: print('skipped', r[0], r[2])
    OUT.write_text(json.dumps({'read': str(datetime.date.today()), 'source': 'wowhead.com/forever item tooltips', 'items': items}, indent=0, ensure_ascii=False), encoding='utf-8')
    print(len(items), 'items,', sum(1 for x in items if not x['spell']), 'without a spell id')
