"""List every clip in a channel made by a given creator, as an ASCII table.

usage: python example.py CREATOR [CHANNEL]     (CHANNEL defaults to nerdballertv)
"""
import sys

from kick_clips import KickClips


def print_table(headers, rows, right=()):
    """Print rows as an ASCII table; columns whose index is in `right` are right-aligned."""
    rows = [[str(c).replace("\n", " ") for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"

    def line(cells):
        out = (c.rjust(w) if i in right else c.ljust(w) for i, (c, w) in enumerate(zip(cells, widths)))
        return "| " + " | ".join(out) + " |"

    print(sep)
    print(line(headers))
    print(sep)
    for r in rows:
        print(line(r))
    print(sep)


if len(sys.argv) < 2:
    sys.exit(__doc__)
creator = sys.argv[1]
channel = sys.argv[2] if len(sys.argv) > 2 else "nerdballertv"

# The API has no creator filter, so scan every clip in the channel and keep the matches.
clips = [
    c for c in KickClips(progress=True, cache="clips.db").iter_clips(channel, sort="date")
    if (c.creator or "").lower() == creator.lower()
]
print(f"{len(clips)} clips by {creator} in {channel}")
print_table(
    ["Views", "Creator", "Title", "URL"],
    [(f"{c.views_count}", c.creator, c.title, c.url) for c in clips],
    right={0},
)
