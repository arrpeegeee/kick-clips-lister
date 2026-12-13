`--since` caches only the window it fetched: the cache remembers how far back it is complete, so repeat runs need one request and `--offline` can read the window. A fully cached channel is just brought up to date. With `--no-cache` nothing is saved.

# kick-clips-lister

A small Python library and CLI that lists **all** the clips of a [Kick](https://kick.com) channel.

Kick's website loads clips 20 at a time as you scroll. This project calls the same web API the site uses and follows the pagination cursor until the channel is exhausted, with optional SQLite caching so repeat runs are nearly instant.

## Quick start

```python
from kick_clips import KickClips

kc = KickClips(cache="clips.db", progress=True)
for clip in kc.iter_clips("nerdballertv", sort="date"):
    print(clip.duration, clip.creator, clip.title, clip.playback_url)
```

Command line:

```
python -m kick_clips nerdballertv --format csv            # or jsonl (full raw records), or table
python -m kick_clips nerdballertv --sort date
python -m kick_clips nerdballertv --creator SOME_USER     # only clips made by that user in the channel
python -m kick_clips nerdballertv --offline --format table  # show cached clips as a table, no network
python -m kick_clips xqc --since 7d --format table --sort date  # last 7 days; also 36h, 2w, 2026-12-01
python -m kick_clips nerdballertv --refresh               # ignore the cache, re-crawl
python -m kick_clips nerdballertv --max-age 3600          # skip the network if synced < 1h ago
python -m kick_clips nerdballertv --no-cache -q           # no cache, no progress output
```

Results go to stdout and progress goes to stderr, so output can be piped safely. With no `--format`, output is a table when stdout is a terminal and `jsonl` when piped or redirected, so scripts keep getting machine-readable output. Pass `--format table` to force the table (for example under `docker compose run -T`).

Example program (clips by one creator in a channel, as an ASCII table):

```
python example.py CREATOR [CHANNEL]      # CHANNEL defaults to nerdballertv
```

### Docker

```
docker compose run --rm shell                 # bash shell with the project mounted at /app
docker compose run --rm shell python example.py SOME_CREATOR
```

The only dependency is `requests`.

## Clips from the last N days

`--since` takes `7d`, `36h`, `2w` or a date such as `2026-12-01`. This lists every clip xqc's channel got in the last 7 days, from any creator, via Docker:

```
docker compose run --rm shell python -m kick_clips xqc --since 7d --format table --sort date
```

```
[page 1] +20 clips (20 total) https://web.kick.com/api/v1/channels/668/clips?sort=date&time=all
[page 2] +20 clips (40 total) https://web.kick.com/api/v1/channels/668/clips?sort=date&time=all&cursor=...
...
[page 24] +20 clips (480 total) https://web.kick.com/api/v1/channels/668/clips?sort=date&time=all&cursor=...
Views  Secs  Created     Creator      Title                  URL
    5    10  2026-12-13  Bbmbbbm      chinese  💀             https://kick.com/xqc/clips/clip_01M9RAW7VE9A85032CX43XZS29
    4    80  2026-12-13  ImPolymath   lmfao                  https://kick.com/xqc/clips/clip_01M9RAGCFZ2HNA7EXQVAHRDGW4
    1   180  2026-12-13  thePumpLump  putin the game         https://kick.com/xqc/clips/clip_01M9R7RBGJVBYBSPS25W9GEKPW
...
    1    28  2026-12-06  thwap_theytookmymame  stableEating  https://kick.com/xqc/clips/clip_01M96WJMKBPG590QFXE21QM9N1
470 clips
```

Progress goes to stderr, the table to stdout, and the clip count to stderr. The crawl runs newest-first and stops at the first clip older than the cutoff (24 requests here), so it does not walk the whole channel. The clips are saved to `clips.db`, and the cache records that it is complete back to the cutoff.

**Reading the same list from the database.** Add `--offline` and no requests are made:

```
docker compose run --rm shell python -m kick_clips xqc --since 7d --format table --sort date --offline
```

The output is the same table without the `[page N]` lines. Notes:

- Running the online command again costs one request: it fetches the newest page, saves anything new, and stops. `--max-age SECONDS` skips even that.
- Asking for a longer window (say `--since 14d` after `7d`) crawls back to the new cutoff and extends the cached range. A shorter window is served from what is cached.
- `--offline` with a window the cache doesn't cover prints a warning on stderr (for example `the cache covers back to 2026-12-06 14:00 UTC; clips since ... may be missing`) and lists what it has. Run once without `--offline` to fill the gap.
- A window sync is not a full sync. Listing the whole channel (no `--since`) still does a complete crawl the first time.

**Example: the last day, most viewed first.** Without `--sort`, the order is by views, so a short window shows the day's top clips:

```
docker compose run --rm shell python -m kick_clips xqc --since 1d --format table
```

```
[page 1] +20 clips (20 total) https://web.kick.com/api/v1/channels/668/clips?sort=date&time=all
Views  Secs  Created     Creator         Title                           URL
   32    11  2026-12-13  recklesswizard  swarm everything                https://kick.com/xqc/clips/clip_01M9PXFVK58GTF7A1BWESB38YG
   24    20  2026-12-12  Jdm1x           remember                        https://kick.com/xqc/clips/clip_01M9P1ZVJWBS8114E562NNMH7V
   22   180  2026-12-12  MacaroniMan132  prompt engineer                 https://kick.com/xqc/clips/clip_01M9NXXBYVC081RRP43GJJAV03
   16    30  2026-12-12  atomicperson    it's not a place, it's a dream  https://kick.com/xqc/clips/clip_01M9PAED6S77ZT7H68D10YN6JK
   15   180  2026-12-12  Yizack          Prompt of the year              https://kick.com/xqc/clips/clip_01M9P3R9ZRFNRZ9X392G6XPVHC
...
    2   105  2026-12-12  not_coco1       l1l10l                          https://kick.com/xqc/clips/clip_01M9NV2ZSZKJYY23YH5RHWP19R
    1   180  2026-12-13  thePumpLump     putin the game                  https://kick.com/xqc/clips/clip_01M9R7RBGJVBYBSPS25W9GEKPW
34 clips
```

This printed 34 clips after only one request (`[page 1]`, 20 clips). That one request is the check for new clips. The rest came from the cache, which an earlier `--since 7d` run had already filled. On an empty cache it would have crawled back a day instead.

The same command with `--offline` makes no requests at all and prints the identical table, with no `[page N]` line:

```
docker compose run --rm shell python -m kick_clips xqc --since 1d --format table --offline
```

```
Views  Secs  Created     Creator         Title                           URL
   32    11  2026-12-13  recklesswizard  swarm everything                https://kick.com/xqc/clips/clip_01M9PXFVK58GTF7A1BWESB38YG
   24    20  2026-12-12  Jdm1x           remember                        https://kick.com/xqc/clips/clip_01M9P1ZVJWBS8114E562NNMH7V
   22   180  2026-12-12  MacaroniMan132  prompt engineer                 https://kick.com/xqc/clips/clip_01M9NXXBYVC081RRP43GJJAV03
   16    30  2026-12-12  atomicperson    it's not a place, it's a dream  https://kick.com/xqc/clips/clip_01M9PAED6S77ZT7H68D10YN6JK
   15   180  2026-12-12  Yizack          Prompt of the year              https://kick.com/xqc/clips/clip_01M9P3R9ZRFNRZ9X392G6XPVHC
...
    2   105  2026-12-12  not_coco1       l1l10l                          https://kick.com/xqc/clips/clip_01M9NV2ZSZKJYY23YH5RHWP19R
    1   180  2026-12-13  thePumpLump     putin the game                  https://kick.com/xqc/clips/clip_01M9R7RBGJVBYBSPS25W9GEKPW
34 clips
```

Both runs list the same 34 clips. The offline run only sees clips that were cached before it, so it would miss anything posted since the last online run.

Other options still apply, for example `--creator SOME_USER` to narrow the list to one user, or `--sort views` for the most viewed first.

## API

`KickClips(session=None, retries=6, delay=0.3, timeout=30, progress=None, cache=None, max_age=0)`

| Method | Description |
|---|---|
| `iter_clips(channel, sort="views", time_range="all", refresh=False)` | Yields `Clip` objects. `channel` is a slug or numeric id. `sort` is `"views"` (most viewed first) or `"date"` (newest first). |
| `iter_since(channel, since, sort="date", offline=False)` | Clips created at or after a `datetime`. Cached channel: reads the cache; otherwise crawls only as far back as needed. |
| `iter_cached(channel, sort="views")` | Cached clips only, no network. |
| `get_all_clips(channel, **kw)` | Same, as a list. |
| `resolve_channel_id(slug)` | Slug to numeric channel id (e.g. `nerdballertv` is `57137`). |

A `Clip` has `id`, `title`, `views_count`, `duration`, `created_at`, `started_at`, `playback_url` (HLS `.m3u8`), `thumbnail_url`, `is_mature`, `category`, `creator`, a `.url` property, and the untouched API dict in `.raw`.

`progress` is either `True` (one line per request on stderr) or a callable that receives a `Progress(url, page, clips_on_page, clips_total)` after every successful request. Page `0` is the channel-id lookup.

`--since` works cached or uncached. If the channel is fully cached it syncs (normally one request) and reads the cache; if not, it crawls newest-first and stops at the first clip older than the cutoff, without writing a partial crawl to the cache. Add `--offline` to use the cache only.

## How it works

The endpoint (found by inspecting the browser's network traffic):

```
GET https://web.kick.com/api/v1/channels/{channel_id}/clips?sort=views|date&time=all[&cursor=...]
-> {"data": {"clips": [... 20 items ...], "cursor": "<opaque>"}, "message": "success"}
```

Pass the returned `cursor` back to get the next page. When there is no cursor (or no clips) the channel is done.

## Design decisions

**Numeric channel id, resolved from the slug.** The clips endpoint only takes the numeric id. The library looks it up via `kick.com/api/v2/channels/{slug}` (falling back to v1), and you can always pass the numeric id directly if that lookup is ever blocked.

**Lazy generator.** `iter_clips` yields as pages arrive, so callers can stop early without fetching the rest. This applies without a cache; see below for the cached case.

**Don't spoof a browser User-Agent.** Copying Chrome's user-agent made Kick's firewall return `403 Request blocked by security policy`, apparently because the TLS fingerprint of `requests` doesn't match Chrome's. `requests`' default user-agent is accepted. The library sends only `accept`, `origin`, `referer` and `x-app-platform`. If Kick tightens this in future, `curl_cffi` (which impersonates Chrome's TLS) is the likely fix.

**Polite by default.** A full crawl of a big channel is about 135 requests. The client waits 0.3 s between pages (`delay`), retries 429/5xx responses with exponential backoff (honoring `Retry-After`, capped at 2 minutes), and raises `KickError` once retries run out. Rate limiting was hit in practice when two full crawls ran back to back.

**Dedup by clip id.** Pages are de-duplicated so a clip that shifts between pages while the crawl runs isn't yielded twice. Pagination also stops if the cursor repeats.

**SQLite cache (`kick_clips/cache.py`).** Opt-in for the library (`cache="clips.db"`), default for the CLI.
- Stores channel slug to id, every clip as raw JSON (plus indexed `created_at` and `views_count` columns), and a per-channel sync state.
- The first sync crawls newest-first and marks the channel complete only when the crawl finishes, so an interrupted crawl is simply redone (saved clips are kept and upserts are idempotent).
- Later syncs crawl newest-first and **stop at the first page containing nothing new**, which is normally one request. Fetched pages also refresh view counts.
- Reads always come from the database, so either sort order works from cache without extra requests. This means the cached path finishes syncing before yielding anything.
- `--since` / `iter_since` does a **window sync** instead: it crawls back only to the cutoff and stores `covered_from` in `sync_state`, meaning every clip created at or after that time is cached. A window never counts as a complete channel, so listing everything still crawls fully. Caches from older versions get the new column added automatically.
- `max_age` skips the network entirely if the last sync is recent enough; `refresh=True` forces a full re-crawl.
- Known limitation: clips deleted on Kick stay in the cache, and older clips keep the view count they had when last fetched, until a `--refresh`.

**Raw data is kept.** `Clip.raw` and the cache store the full API record, so fields the library doesn't model yet are not lost, and a change in the API shape does not require a cache migration.

**Client-side creator filtering.** The API has no creator filter that we know of, so `--creator` (CLI) and `example.py` scan the whole channel and filters locally. Clips are per-channel, so it cannot list one creator's clips across all of Kick.

## Layout

```
kick_clips/__init__.py   client, Clip, Progress, retry/pagination logic
kick_clips/cache.py      SQLite cache
kick_clips/__main__.py   CLI
example.py               clips by one creator, as an ASCII table
Dockerfile, docker-compose.yml, requirements.txt
```

`*.har` and `*.db` files are git-ignored: HAR captures and the cache contain other people's usernames and ids, so they should not be committed.

## Caveats

- This uses an undocumented web API, not an official one. It can change or be blocked without notice.
- `sort` accepts only `views` and `date`; `time_range` has only been verified with `"all"`.
- Mind Kick's terms of service and rate limits when crawling.
