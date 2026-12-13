"""Rebuilds elitetv_test_guide.xml.gz from the public epgshare01 guides, using channel_map.json.
Runs daily on GitHub. Contains no logins or private data."""
import json, gzip, re, html, collections, sys, urllib.request, io, datetime
BASE = "https://epgshare01.online/epgshare01/epg_ripper_%s.xml.gz"
MIN_CHANNELS_WITH_SHOWS = 1100   # safety: never publish a mostly-empty guide
m = json.load(open("channel_map.json", encoding="utf-8"))
bysrc = collections.defaultdict(list)
for x in m: bysrc[x["src"]].append((x["id"], x.get("shift", 0)))
progs = collections.defaultdict(list)
for f in sorted({x["file"] for x in m}):
    req = urllib.request.Request(BASE % f, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=300).read()
    cur = None
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as fh:
        for line in fh:
            if "<programme" in line:
                c = html.unescape(re.search(r'channel="([^"]*)"', line).group(1))
                cur = c if c in bysrc else None; buf = [line]
                if cur and "</programme>" in line: progs[cur].append(line); cur = None
            elif cur is not None:
                buf.append(line)
                if "</programme>" in line: progs[cur].append("".join(buf)); cur = None
TS = re.compile(r'(start|stop)="(\d{14}) ([+-]\d{4})"')
def shift(mo, minutes):
    t = datetime.datetime.strptime(mo.group(2), "%Y%m%d%H%M%S") + datetime.timedelta(minutes=minutes)
    return '%s="%s %s"' % (mo.group(1), t.strftime("%Y%m%d%H%M%S"), mo.group(3))
DROP = re.compile(r'\s*<(credits|rating|star-rating|icon|image|url|video|audio|previously-shown|premiere|new|live|subtitles|country|language|orig-language|length|date|category|review|keyword|last-chance)\b(?:[^>]*/>|.*?</\1>)', re.S)
NEW = re.compile(r'</title>')
NEWD = re.compile(r'(<desc[^>]*>)(?!\s*<)')
def KEEP(p):   # keep title, episode title, description, episode number; mark first showings in the title
    q = DROP.sub("", p)
    if "<premiere" not in p: return q
    q = NEW.sub(" \U0001f525\U0001d5e1\U0001d5d8\U0001d5ea</title>", q, count=1)
    return NEWD.sub(lambda mo: mo.group(1) + "\U0001f525\U0001d5e1\U0001d5d8\U0001d5ea: ", q, count=1)
E = lambda s: html.escape(html.unescape(s), quote=True)
out = ['<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="Elite TV Guide">\n']
for x in m:
    out.append('  <channel id="%s">\n%s  </channel>\n' % (E(x["id"]), "".join(
        "    <display-name>%s</display-name>\n" % html.escape(n) for n in x["names"])))
n = 0
for src, tids in bysrc.items():
    for p in progs[src]:
        for tid, sh in tids:
            q = p.replace('channel="%s"' % E(src), 'channel="%s"' % E(tid), 1)
            if sh: q = TS.sub(lambda mo: shift(mo, sh), q, count=2)
            out.append(KEEP(q)); n += 1
# Event channels (NFL Live 06 etc.): no guide source exists, so the matchup
# from the channel name becomes the programme title instead of "No Information".
try:
    events = json.load(open("event_titles.json", encoding="utf-8"))
except Exception:
    events = []
for ev in events:
    out.append('  <channel id="%s">\n    <display-name>%s</display-name>\n  </channel>\n' % (E(ev["id"]), html.escape(ev["name"])))
    title = ev["title"]
    tm = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", title, re.I)
    hour, minute = (12, 0)
    if tm:
        hour = int(tm.group(1)) % 12 + (12 if tm.group(3).lower() == "pm" else 0)
        minute = int(tm.group(2) or 0)
    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))).replace(tzinfo=None)
    for day_off in (-1, 0, 1, 2, 3):
        start = (today + datetime.timedelta(days=day_off)).replace(hour=hour, minute=minute, second=0)
        stop = start + datetime.timedelta(hours=5)
        fmt = lambda d: d.strftime("%Y%m%d%H%M%S") + " -0500"
        out.append('  <programme start="%s" stop="%s" channel="%s"><title>%s</title><desc>%s</desc></programme>\n'
                   % (fmt(start), fmt(stop), E(ev["id"]), html.escape(title), html.escape(ev["name"] + ": " + title)))
out.append("</tv>\n")
filled = sum(1 for x in m if progs[x["src"]])
print("channels", len(m), "with shows", filled, "programmes", n)
if filled < MIN_CHANNELS_WITH_SHOWS:
    sys.exit("Too few channels have shows; keeping the previous guide.")
with gzip.GzipFile("elitetv_test_guide.xml.gz", "wb", mtime=0) as g:
    g.write("".join(out).encode("utf-8"))
