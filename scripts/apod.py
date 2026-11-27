"""Write data/apod.json from NASA's Astronomy Picture of the Day feed.

APOD moved to science.nasa.gov in 2026 and the old api.nasa.gov endpoint
has been unreliable since, so the TV reads today's picture from this
file instead (and only falls back to the API if the file is missing).

    python3 scripts/apod.py data/apod.json
"""
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

FEED = 'https://science.nasa.gov/feed/apod-basic/'
UA = 'Mozilla/5.0 (LG TV dashboard; +https://github.com/keithmur82/LG)'


def local(tag):
    return tag.rsplit('}', 1)[-1].split(':')[-1]


def text_of(el):
    return (el.text or '').strip() if el is not None else ''


def strip_tags(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', s or ''))).strip()


def latest(raw):
    root = ET.fromstring(raw)
    item = next(root.iter('item'), None)
    if item is None:
        raise ValueError('no items in the feed')
    f = {}
    for child in item:
        f.setdefault(local(child.tag), text_of(child))

    img = f.get('hdurl', '')
    if not img:                                   # fall back to the first <img> in the article body
        m = re.search(r'<img[^>]+src="([^"]+)"', f.get('encoded', ''))
        img = html.unescape(m.group(1)) if m else ''
    if img and not re.search(r'\.(jpe?g|png|gif|webp)(\?|$)', img, re.I):
        img = ''                                  # a video day: nothing to hang on the wall

    when = ''
    if f.get('pubDate'):
        d = parsedate_to_datetime(f['pubDate']).astimezone(ZoneInfo('America/New_York'))
        when = d.strftime('%Y-%m-%d')

    return {
        'date': when,
        'title': strip_tags(f.get('title', '')),
        'img': html.unescape(img),
        'credit': strip_tags(f.get('copyright') or f.get('credit') or ''),
        'link': f.get('link', ''),
    }


def main(out_path):
    req = urllib.request.Request(FEED, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        apod = latest(r.read())
    print('APOD {date}: {title}  {img}'.format(**apod))
    try:
        old = json.load(open(out_path, encoding='utf-8'))
    except (OSError, ValueError):
        old = None
    if old == apod:
        print('No change.')
        return
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(apod, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data/apod.json')
