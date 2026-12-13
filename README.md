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
python -m kick_clips nerdballertv --refresh               # ignore the cache, re-crawl
python -m kick_clips nerdballertv --max-age 3600          # skip the network if synced < 1h ago
python -m kick_clips nerdballertv --no-cache -q           # no cache, no progress output
```

Results go to stdout and progress goes to stderr, so output can be piped safely.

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

## API

`KickClips(session=None, retries=6, delay=0.3, timeout=30, progress=None, cache=None, max_age=0)`

| Method | Description |
|---|---|
| `iter_clips(channel, sort="views", time_range="all", refresh=False)` | Yields `Clip` objects. `channel` is a slug or numeric id. `sort` is `"views"` (most viewed first) or `"date"` (newest first). |
| `get_all_clips(channel, **kw)` | Same, as a list. |
| `resolve_channel_id(slug)` | Slug to numeric channel id (e.g. `nerdballertv` is `57137`). |

A `Clip` has `id`, `title`, `views_count`, `duration`, `created_at`, `started_at`, `playback_url` (HLS `.m3u8`), `thumbnail_url`, `is_mature`, `category`, `creator`, a `.url` property, and the untouched API dict in `.raw`.

`progress` is either `True` (one line per request on stderr) or a callable that receives a `Progress(url, page, clips_on_page, clips_total)` after every successful request. Page `0` is the channel-id lookup.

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
