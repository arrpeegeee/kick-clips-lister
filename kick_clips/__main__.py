import argparse, csv, itertools, json, re, sys
from datetime import datetime, timedelta, timezone
from . import KickClips, KickError

def since_arg(text):
    """'36h', '7d', '2w', or an ISO date/time -> an aware datetime."""
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)([hdw])", text):
        unit = {"h": "hours", "d": "days", "w": "weeks"}[m[2]]
        return datetime.now(timezone.utc) - timedelta(**{unit: float(m[1])})
    try:
        d = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r}: use e.g. 7d, 36h, 2w or 2026-12-01")
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


p = argparse.ArgumentParser(prog="kick_clips", description="List all clips of a Kick channel")
p.add_argument("channel", help="channel slug or numeric id")
p.add_argument("--format", choices=["jsonl", "csv", "table"],
               help="default: table when printing to a terminal, jsonl when piped or redirected")
p.add_argument("--sort", choices=["views", "date"], default="views")
p.add_argument("--time", default="all")
p.add_argument("--creator", metavar="USER", help="only clips made by this user (case-insensitive)")
p.add_argument("--since", type=since_arg, metavar="WHEN",
               help="only clips created since WHEN: 7d, 36h, 2w or a date like 2026-12-01. Uses the cache if "
                    "the channel is fully cached, otherwise crawls only as far back as needed (not cached)")
p.add_argument("-q", "--quiet", action="store_true", help="no progress on stderr")
p.add_argument("--cache", default="clips.db", metavar="FILE", help="SQLite cache file (default: clips.db)")
p.add_argument("--no-cache", action="store_true")
p.add_argument("--max-age", type=float, default=0, metavar="SECONDS",
               help="don't even check for new clips if synced less than this long ago")
p.add_argument("--offline", action="store_true", help="read only from the cache; make no network requests")
p.add_argument("--refresh", action="store_true", help="ignore the cache and re-crawl the channel")
a = p.parse_args()
if a.format is None:
    a.format = "table" if sys.stdout.isatty() else "jsonl"

if a.offline and a.no_cache:
    p.error("--offline needs a cache")
kc = KickClips(progress=not a.quiet, cache=None if a.no_cache else a.cache, max_age=a.max_age)
try:
    if a.since:
        clips = kc.iter_since(a.channel, a.since, sort=a.sort, offline=a.offline, refresh=a.refresh)
    elif a.offline:
        clips = kc.iter_cached(a.channel, sort=a.sort)
    else:
        clips = kc.iter_clips(a.channel, sort=a.sort, time_range=a.time, refresh=a.refresh)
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
    widths = [max([len(h), *(len(r[i]) for r in rows)]) for i, h in enumerate(heads)]
    for r in [heads, *rows]:
        print("  ".join(c.rjust(w) if i < 2 else c.ljust(w) for i, (c, w) in enumerate(zip(r, widths))).rstrip())
    print(f"{len(rows)} clips", file=sys.stderr)
else:
    w = csv.writer(sys.stdout)
    w.writerow(["id", "title", "views", "duration", "created_at", "creator", "category", "playback_url"])
    for c in clips:
        w.writerow([c.id, c.title, c.views_count, c.duration, c.created_at, c.creator, c.category, c.playback_url])
