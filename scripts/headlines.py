"""Fetch the feeds in feeds.txt and write data/headlines.json for the TV.

Runs in GitHub Actions (see .github/workflows/headlines.yml). Standard
library only. A feed that fails is skipped, never fatal, so one dead
site can't blank the card.

    python3 scripts/headlines.py feeds.txt data/headlines.json
"""
import email.utils
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

PER_FEED = 8          # newest items kept from each feed
UA = 'Mozilla/5.0 (LG TV dashboard; +https://github.com/keithmur82/LG)'
ATOM = '{http://www.w3.org/2005/Atom}'


def read_feeds(path):
    feeds = []
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#') or '|' not in line:
            continue
        name, url = [p.strip() for p in line.split('|', 1)]
        if name and url:
            feeds.append((name, url))
    return feeds


def clean(text):
    text = html.unescape(re.sub(r'<[^>]+>', '', text or ''))
    return re.sub(r'\s+', ' ', text).strip()


def when(text):
    """Epoch milliseconds from an RSS or Atom date, or 0."""
    text = (text or '').strip()
    if not text:
        return 0
    try:
        d = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        d = None
    if d is None:
        try:
            d = datetime.fromisoformat(text.replace('Z', '+00:00'))
        except ValueError:
            return 0
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def parse(name, raw):
    root = ET.fromstring(raw)
    items = []
    for it in root.iter('item'):                       # RSS 2.0 / RDF
        items.append({
            'title': clean(it.findtext('title')),
            'url': (it.findtext('link') or '').strip(),
            'published': when(it.findtext('pubDate')
                              or it.findtext('{http://purl.org/dc/elements/1.1/}date')),
        })
    for it in root.iter(ATOM + 'entry'):               # Atom
        link = it.find(ATOM + 'link[@rel="alternate"]')
        if link is None:
            link = it.find(ATOM + 'link')
        items.append({
            'title': clean(it.findtext(ATOM + 'title')),
            'url': link.get('href', '') if link is not None else '',
            'published': when(it.findtext(ATOM + 'published') or it.findtext(ATOM + 'updated')),
        })
    items = [dict(i, source=name) for i in items if i['title']]
    items.sort(key=lambda i: i['published'], reverse=True)
    return items[:PER_FEED]


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def main(feeds_path, out_path):
    items, ok = [], 0
    for name, url in read_feeds(feeds_path):
        try:
            got = parse(name, fetch(url))
            items += got
            ok += 1
            print('ok    {:<16} {} items'.format(name, len(got)))
        except Exception as e:                         # one bad feed never stops the rest
            print('skip  {:<16} {}'.format(name, e))
    if not ok:
        print('No feeds answered; leaving the old file alone.')
        return
    items.sort(key=lambda i: i['published'], reverse=True)

    try:
        old = json.load(open(out_path, encoding='utf-8')).get('items')
    except (OSError, ValueError):
        old = None
    if old == items:
        print('No change.')
        return
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump({'updated': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                   'items': items}, f, ensure_ascii=False, indent=1)
    print('Wrote {} headlines from {} feeds.'.format(len(items), ok))


if __name__ == '__main__':
    main(*(sys.argv[1:3] if len(sys.argv) > 2 else ('feeds.txt', 'data/headlines.json')))
