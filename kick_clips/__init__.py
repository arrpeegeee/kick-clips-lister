"""List all clips of a Kick channel via Kick's web API.

    from kick_clips import KickClips
    for clip in KickClips().iter_clips("nerdballertv"):
        print(clip.id, clip.title, clip.views_count)
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from urllib.parse import urlencode
from dataclasses import dataclass
import sys
from typing import Any, Callable, Iterator, Optional, Union

import requests

from .cache import ClipCache

__all__ = ["KickClips", "Clip", "KickError", "Progress"]

CLIPS_URL = "https://web.kick.com/api/v1/channels/{channel_id}/clips"
CHANNEL_URLS = (
    "https://kick.com/api/v2/channels/{slug}",
    "https://kick.com/api/v1/channels/{slug}",
)
# NB: don't spoof a browser User-Agent: Kick's WAF 403s a Chrome UA that comes with
# a non-Chrome TLS fingerprint. requests' default UA is accepted.
HEADERS = {
    "accept": "application/json",
    "accept-language": "en-US,en;q=0.9",
    "origin": "https://kick.com",
    "referer": "https://kick.com/",
    "x-app-platform": "web",
}


class KickError(RuntimeError):
    pass


@dataclass
class Clip:
    id: str
    title: str
    views_count: int
    duration: int
    created_at: str
    started_at: str
    playback_url: str
    thumbnail_url: str
    is_mature: bool
    category: Optional[str]
    creator: Optional[str]
    raw: dict

    @classmethod
    def from_api(cls, d: dict) -> "Clip":
        return cls(
            id=d["id"],
            title=d.get("title", ""),
            views_count=d.get("views_count", 0),
            duration=d.get("duration", 0),
            created_at=d.get("created_at", ""),
            started_at=d.get("started_at", ""),
            playback_url=d.get("playback_url", ""),
            thumbnail_url=d.get("thumbnail_url", ""),
            is_mature=bool(d.get("is_mature")),
            category=(d.get("category") or {}).get("name"),
            creator=(d.get("creator") or {}).get("username"),
            raw=d,
        )

    @property
    def url(self) -> str:
        channel = (self.raw.get("channel") or {}).get("slug", "")
        return f"https://kick.com/{channel}/clips/{self.id}"


@dataclass
class Progress:
    """Passed to the progress callback after every successful request."""
    url: str          # the URL that was just fetched (with query string)
    page: int         # 0 for the channel-id lookup, then 1, 2, ... for clip pages
    clips_on_page: int
    clips_total: int  # unique clips collected so far

    def __str__(self) -> str:
        if self.page == 0:
            return f"[lookup] {self.url}"
        return (f"[page {self.page}] +{self.clips_on_page} clips "
                f"({self.clips_total} total) {self.url}")


def _print_progress(p: Progress) -> None:
    print(p, file=sys.stderr, flush=True)


def _parse_ts(text: str) -> datetime:
    d = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


class KickClips:
    def __init__(self, session: Optional[requests.Session] = None,
                 retries: int = 6, delay: float = 0.3, timeout: float = 30,
                 progress: Union[bool, Callable[[Progress], None], None] = None,
                 cache: Union[str, ClipCache, None] = None, max_age: float = 0):
        """progress: a callable taking a Progress, called after every request;
        True prints one line per request to stderr.

        cache: path of a SQLite file (or a ClipCache) to remember channel ids and
        clips in. Later calls only fetch clips newer than the newest cached one.
        max_age: with a cache, skip the network entirely if the channel was synced
        less than this many seconds ago."""
        self.cache = ClipCache(cache) if isinstance(cache, str) else cache
        self.max_age = max_age
        self.progress = _print_progress if progress is True else (progress or None)
        self.session = session or requests.Session()
        self.session.headers.update(HEADERS)
        self.retries = retries
        self.delay = delay  # polite pause between pages
        self.timeout = timeout

    def _get_json(self, url: str, params: Optional[dict] = None) -> Any:
        for attempt in range(self.retries + 1):
            r = None
            try:
                r = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as e:
                if attempt == self.retries:
                    raise KickError(f"request failed: {e}") from e
            else:
                if r.status_code == 200:
                    return r.json()
                if r.status_code not in (429, 500, 502, 503, 504) or attempt == self.retries:
                    raise KickError(f"{r.status_code} from {r.url}: {r.text[:200]}")
            wait = 2 ** (attempt + 1)  # 2, 4, 8, ... s
            try:
                wait = max(wait, float(r.headers["Retry-After"]) if r is not None else 0)
            except (KeyError, ValueError, AttributeError):
                pass
            time.sleep(min(wait, 120))

    def _report(self, url: str, page: int, on_page: int, total: int) -> None:
        if self.progress:
            self.progress(Progress(url, page, on_page, total))

    def resolve_channel_id(self, slug: str) -> int:
        """Look up the numeric channel id for a slug (e.g. 'nerdballertv' -> 57137)."""
        if self.cache and (cached := self.cache.get_channel_id(slug)) is not None:
            return cached
        err: Optional[Exception] = None
        for tmpl in CHANNEL_URLS:
            try:
                url = tmpl.format(slug=slug)
                channel_id = int(self._get_json(url)["id"])
                self._report(url, 0, 0, 0)
                if self.cache:
                    self.cache.set_channel_id(slug, channel_id)
                return channel_id
            except (KickError, KeyError, ValueError) as e:
                err = e
        raise KickError(
            f"could not resolve channel id for {slug!r} ({err}); "
            "pass the numeric channel id instead"
        )

    def iter_clips(self, channel: Union[str, int], sort: str = "views",
                   time_range: str = "all", refresh: bool = False) -> Iterator[Clip]:
        """Yield every clip of a channel (slug or numeric id), following cursors.

        sort: "views" (most viewed first) or "date" (newest first); other values 400.
        time_range: "all" (the only value verified).
        refresh: with a cache, discard what is cached and crawl the channel again
        (also picks up deleted clips and updated view counts).
        """
        channel_id = int(channel) if str(channel).isdigit() else self.resolve_channel_id(str(channel))
        if not self.cache:
            for d in self._crawl(channel_id, sort, time_range):
                yield Clip.from_api(d)
            return

        complete, synced_at = self.cache.sync_state(channel_id)
        if refresh:
            complete = False
        if not (complete and time.time() - synced_at < self.max_age):
            self._sync(channel_id, complete, time_range)
        for d in self.cache.read(channel_id, sort):
            yield Clip.from_api(d)

    def iter_since(self, channel: Union[str, int], since: datetime, sort: str = "date",
                   offline: bool = False, refresh: bool = False) -> Iterator[Clip]:
        """Yield clips created at or after `since` (a datetime; naive means UTC).

        With a cache, only that recent window is crawled and saved (the cache remembers how
        far back it is complete), so a later call for the same or a shorter window needs just
        one request to pick up new clips. A channel that is fully cached is simply brought up
        to date. Without a cache the crawl is not saved.

        offline: read the cache only, no network (warns on stderr if it may be missing clips).
        refresh: crawl the window again even if the cache says it is covered.
        """
        if since.tzinfo is None:
            since = since.replace(tzinfo=timezone.utc)
        if offline:
            source = self.iter_cached(channel, sort="date")
            self._warn_if_partial(channel, since)
        else:
            channel_id = int(channel) if str(channel).isdigit() else self.resolve_channel_id(str(channel))
            if self.cache:
                self._sync_window(channel_id, since, refresh)
                source = (Clip.from_api(d) for d in self.cache.read(channel_id, "date"))
            else:
                source = (Clip.from_api(d) for d in self._crawl_until(channel_id, since))
        clips = []
        for c in source:  # newest first, so stop at the first old clip
            if _parse_ts(c.created_at) < since:
                break
            clips.append(c)
        if sort == "views":
            clips.sort(key=lambda c: (c.views_count, c.created_at), reverse=True)
        yield from clips

    def _sync_window(self, channel_id: int, since: datetime, refresh: bool) -> None:
        """Make the cache hold every clip created at or after `since`."""
        complete, synced_at = self.cache.sync_state(channel_id)
        covered = self.cache.covered_from(channel_id)
        covers = complete or (covered is not None and _parse_ts(covered) <= since)
        if covers and not refresh:
            if time.time() - synced_at < self.max_age:
                return
            if complete:
                self._sync(channel_id, True, "all")  # normal incremental sync
            else:
                known = self.cache.known_ids(channel_id)
                for page in self._crawl_pages(channel_id, "date", "all"):
                    self.cache.upsert(channel_id, page)
                    if all(d["id"] in known for d in page):
                        break
                self.cache.touch_synced(channel_id)
            return
        for page in self._crawl_pages(channel_id, "date", "all"):
            self.cache.upsert(channel_id, page)
            if any(_parse_ts(d["created_at"]) < since for d in page):
                break
        else:
            # ran out of clips: the whole channel is cached
            self.cache.mark_synced(channel_id)
            return
        if complete:  # refresh on a fully cached channel: still complete
            self.cache.mark_synced(channel_id)
        else:
            older = covered is not None and _parse_ts(covered) < since
            self.cache.mark_window(channel_id, (covered if older else since.isoformat()))

    def _crawl_until(self, channel_id: int, since: datetime) -> Iterator[dict]:
        for page in self._crawl_pages(channel_id, "date", "all"):
            yield from page
            if any(_parse_ts(d["created_at"]) < since for d in page):
                return

    def _warn_if_partial(self, channel: Union[str, int], since: datetime) -> None:
        if not self.cache:
            return
        cid = int(channel) if str(channel).isdigit() else self.cache.get_channel_id(str(channel))
        if cid is None:
            return
        complete, _ = self.cache.sync_state(cid)
        covered = self.cache.covered_from(cid)
        if not complete and (covered is None or _parse_ts(covered) > since):
            have = f"back to {_parse_ts(covered):%Y-%m-%d %H:%M} UTC" if covered else "nothing for this channel"
            print(f"warning: the cache covers {have}; clips since "
                  f"{since:%Y-%m-%d %H:%M} UTC may be missing (run without --offline to fetch them)",
                  file=sys.stderr)

    def iter_cached(self, channel: Union[str, int], sort: str = "views") -> Iterator[Clip]:
        """Yield the clips already in the cache without touching the network.

        Raises KickError if there is no cache, or the slug has never been looked up.
        """
        if not self.cache:
            raise KickError("iter_cached needs a cache")
        if str(channel).isdigit():
            channel_id = int(channel)
        elif (channel_id := self.cache.get_channel_id(str(channel))) is None:
            raise KickError(f"channel {channel!r} is not in the cache; run once without --offline")
        for d in self.cache.read(channel_id, sort):
            yield Clip.from_api(d)

    def _sync(self, channel_id: int, incremental: bool, time_range: str) -> None:
        """Bring the cache up to date. Crawls newest-first and, if the cache already
        holds a full copy, stops at the first page with nothing new."""
        known = self.cache.known_ids(channel_id) if incremental else set()
        for page in self._crawl_pages(channel_id, "date", time_range):
            self.cache.upsert(channel_id, page)  # also refreshes view counts
            if incremental and all(d["id"] in known for d in page):
                break
        self.cache.mark_synced(channel_id)

    def _crawl(self, channel_id: int, sort: str, time_range: str) -> Iterator[dict]:
        for page in self._crawl_pages(channel_id, sort, time_range):
            yield from page

    def _crawl_pages(self, channel_id: int, sort: str, time_range: str) -> Iterator[list[dict]]:
        url = CLIPS_URL.format(channel_id=channel_id)
        cursor: Optional[str] = None
        seen: set[str] = set()
        page = 0
        while True:
            params = {"sort": sort, "time": time_range}
            if cursor:
                params["cursor"] = cursor
            data = self._get_json(url, params)["data"]
            page += 1
            new = [d for d in data.get("clips") or [] if d["id"] not in seen]
            seen.update(d["id"] for d in new)
            self._report(f"{url}?{urlencode(params)}", page, len(new), len(seen))
            yield new
            nxt = data.get("cursor")
            if not nxt or nxt == cursor or not data.get("clips"):
                return
            cursor = nxt
            if self.delay:
                time.sleep(self.delay)

    def get_all_clips(self, channel: Union[str, int], **kw) -> list[Clip]:
        return list(self.iter_clips(channel, **kw))
