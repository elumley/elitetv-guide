"""Rebuilds elitetv_test_guide.xml.gz from the public epgshare01 guides, using channel_map.json.
Runs daily on GitHub. Contains no logins or private data."""
import json, gzip, re, html, collections, sys, urllib.request, io, datetime
BASE = "https://epgshare01.online/epgshare01/epg_ripper_%s.xml.gz"
MIN_CHANNELS_WITH_SHOWS = 700   # safety: never publish a mostly-empty guide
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
import os
from zoneinfo import ZoneInfo
ev = json.load(open("events.json", encoding="utf-8")) if os.path.exists("events.json") else []
for e in ev:
    out.append('  <channel id="%s">\n    <display-name>%s</display-name>\n  </channel>\n'
               % (E(e["id"]), html.escape(e["name"])))
# Shared placeholder for untagged channels (Evan approved Dec 21, 2026):
# editor rows with no real guide source carry tag LiveTV.elitetv so iMPlayer
# shows "Live TV" instead of "No Information".
out.append('  <channel id="LiveTV.elitetv">\n    <display-name>Live TV</display-name>\n  </channel>\n')
n = 0
for src, tids in bysrc.items():
    for p in progs[src]:
        for tid, sh in tids:
            q = p.replace('channel="%s"' % E(src), 'channel="%s"' % E(tid), 1)
            if sh: q = TS.sub(lambda mo: shift(mo, sh), q, count=2)
            out.append(KEEP(q)); n += 1
# Synthetic event channels (events.json, built from provider event titles):
# exact scheduled game on its date; blank slots and days after a game get a
# placeholder so event channels never show "No Information" between refreshes.
ET = ZoneInfo("America/Toronto")
today = datetime.datetime.now(ET).date()
def stamp(dt):
    return dt.strftime("%Y%m%d%H%M%S ") + dt.strftime("%z")
def prog(cid, start, stop, title, desc):
    return ('  <programme start="%s" stop="%s" channel="%s">\n'
            '    <title lang="en">%s</title>\n    <desc lang="en">%s</desc>\n'
            '  </programme>\n' % (stamp(start), stamp(stop), E(cid),
                                   html.escape(title), html.escape(desc)))
ev_n = 0
for e in ev:
    if e["kind"] == "game":
        d = datetime.date.fromisoformat(e["date"])
        h, mi = map(int, e["time"].split(":"))
        start = datetime.datetime(d.year, d.month, d.day, h, mi, tzinfo=ET)
        out.append(prog(e["id"], start, start + datetime.timedelta(minutes=e.get("duration_min", 180)),
                        e["title"], e.get("desc", "Scheduled game"))); ev_n += 1
        days = [today + datetime.timedelta(days=k) for k in range(-1, 8)
                if today + datetime.timedelta(days=k) != d]
        title, desc = "Scheduled Event", "See channel name for the scheduled game"
    else:
        days = [today + datetime.timedelta(days=k) for k in range(-1, 8)]
        title, desc = e["title"], e.get("desc", "No game scheduled on this channel")
    for d in days:
        start = datetime.datetime(d.year, d.month, d.day, 0, 0, tzinfo=ET)
        out.append(prog(e["id"], start, start + datetime.timedelta(hours=23, minutes=59),
                        title, desc)); ev_n += 1
# "Live TV" placeholder programmes, -1 to +7 days like the event placeholders.
lt_n = 0
for k in range(-1, 8):
    d = today + datetime.timedelta(days=k)
    start = datetime.datetime(d.year, d.month, d.day, 0, 0, tzinfo=ET)
    out.append(prog("LiveTV.elitetv", start,
                    start + datetime.timedelta(hours=23, minutes=59),
                    "Live TV", "Live programming")); lt_n += 1
out.append("</tv>\n")
filled = sum(1 for x in m if progs[x["src"]])
print("channels", len(m), "with shows", filled, "programmes", n,
      "event channels", len(ev), "event programmes", ev_n,
      "Live TV placeholder programmes", lt_n)
if filled < MIN_CHANNELS_WITH_SHOWS:
    sys.exit("Too few channels have shows; keeping the previous guide.")
with gzip.GzipFile("elitetv_test_guide.xml.gz", "wb", mtime=0) as g:
    g.write("".join(out).encode("utf-8"))
