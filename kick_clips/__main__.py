import argparse, csv, itertools, json, sys
from . import KickClips, KickError

p = argparse.ArgumentParser(prog="kick_clips", description="List all clips of a Kick channel")
p.add_argument("channel", help="channel slug or numeric id")
p.add_argument("--format", choices=["jsonl", "csv", "table"], default="jsonl")
p.add_argument("--sort", choices=["views", "date"], default="views")
p.add_argument("--time", default="all")
p.add_argument("--creator", metavar="USER", help="only clips made by this user (case-insensitive)")
p.add_argument("-q", "--quiet", action="store_true", help="no progress on stderr")
p.add_argument("--cache", default="clips.db", metavar="FILE", help="SQLite cache file (default: clips.db)")
p.add_argument("--no-cache", action="store_true")
p.add_argument("--max-age", type=float, default=0, metavar="SECONDS",
               help="don't even check for new clips if synced less than this long ago")
p.add_argument("--offline", action="store_true", help="read only from the cache; make no network requests")
p.add_argument("--refresh", action="store_true", help="ignore the cache and re-crawl the channel")
a = p.parse_args()

if a.offline and a.no_cache:
    p.error("--offline needs a cache")
kc = KickClips(progress=not a.quiet, cache=None if a.no_cache else a.cache, max_age=a.max_age)
try:
    clips = (kc.iter_cached(a.channel, sort=a.sort) if a.offline else
             kc.iter_clips(a.channel, sort=a.sort, time_range=a.time, refresh=a.refresh))
    clips = iter(clips)
    first = next(clips, None)  # surface errors before printing anything
except KickError as e:
    sys.exit(f"error: {e}")
clips = itertools.chain([first] if first else [], clips)
if a.creator:
    clips = (c for c in clips if (c.creator or "").lower() == a.creator.lower())
if a.format == "jsonl":
    for c in clips:
        print(json.dumps(c.raw, ensure_ascii=False))
elif a.format == "table":
    rows = [[c.views_count, c.duration, c.created_at[:10], c.creator or "", c.title, c.url] for c in clips]
    rows = [[str(x).replace("\n", " ") for x in r] for r in rows]
    heads = ["Views", "Secs", "Created", "Creator", "Title", "URL"]
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(heads)]
    for r in [heads, *rows]:
        print("  ".join(c.rjust(w) if i < 2 else c.ljust(w) for i, (c, w) in enumerate(zip(r, widths))).rstrip())
    print(f"{len(rows)} clips", file=sys.stderr)
else:
    w = csv.writer(sys.stdout)
    w.writerow(["id", "title", "views", "duration", "created_at", "creator", "category", "playback_url"])
    for c in clips:
        w.writerow([c.id, c.title, c.views_count, c.duration, c.created_at, c.creator, c.category, c.playback_url])
