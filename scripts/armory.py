"""The official Armory page of a character: where the pictures come from, and the level when Nova has none.

The Armory updates on its own clock, hours or days behind the game, so a level always comes with the time it
was last updated. Set WOW_RECAP_OFFLINE to keep every script off the network (the tests do).
"""
import os, re, time, urllib.parse, urllib.request
import wowlog as W

URL = 'https://worldofwarcraft.blizzard.com/en-us/forever/{}/armory/character/{}'


def page(full, tries=2):
    """The page of name-surname as text, or None."""
    if os.environ.get('WOW_RECAP_OFFLINE'): return None
    url = URL.format('eu' if '-EU' in full.upper() else 'us', urllib.parse.quote(full.lower()))
    for i in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': W.UA}), timeout=25).read().decode('utf-8', 'replace')
        except Exception as e:
            if getattr(e, 'code', 0) in (403, 404) or i + 1 == tries: print(f'  skipped {url}: {e}'); return None
            time.sleep(2)


def level(text):
    """(level, epoch seconds of the Armory's last update) from a page, or None when the page does not say."""
    m = re.search(r'"lastUpdatedTimestamp":\{"epoch":(\d+)[^{}]*\},"level":(\d+)', text or '')
    return (int(m[2]), int(m[1]) / 1000) if m else None
