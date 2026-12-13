import argparse, csv, json, sys
from . import KickClips

p = argparse.ArgumentParser(prog="kick_clips", description="List all clips of a Kick channel")
p.add_argument("channel", help="channel slug or numeric id")
p.add_argument("--format", choices=["jsonl", "csv"], default="jsonl")
p.add_argument("--sort", choices=["views", "date"], default="views")
p.add_argument("--time", default="all")
p.add_argument("--creator", metavar="USER", help="only clips made by this user (case-insensitive)")
p.add_argument("-q", "--quiet", action="store_true", help="no progress on stderr")
p.add_argument("--cache", default="clips.db", metavar="FILE", help="SQLite cache file (default: clips.db)")
p.add_argument("--no-cache", action="store_true")
p.add_argument("--max-age", type=float, default=0, metavar="SECONDS",
               help="don't even check for new clips if synced less than this long ago")
p.add_argument("--refresh", action="store_true", help="ignore the cache and re-crawl the channel")
a = p.parse_args()

clips = KickClips(progress=not a.quiet, cache=None if a.no_cache else a.cache, max_age=a.max_age).iter_clips(
    a.channel, sort=a.sort, time_range=a.time, refresh=a.refresh)
if a.creator:
    clips = (c for c in clips if (c.creator or "").lower() == a.creator.lower())
if a.format == "jsonl":
    for c in clips:
        print(json.dumps(c.raw, ensure_ascii=False))
else:
    w = csv.writer(sys.stdout)
    w.writerow(["id", "title", "views", "duration", "created_at", "creator", "category", "playback_url"])
    for c in clips:
        w.writerow([c.id, c.title, c.views_count, c.duration, c.created_at, c.creator, c.category, c.playback_url])
