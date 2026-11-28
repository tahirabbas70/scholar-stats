#!/usr/bin/env python3
"""
Fetch Google Scholar citation statistics for one profile and write them
to scholar.json, which the WordPress widget reads.

Runs daily via .github/workflows/update-scholar.yml. To run it yourself:

    pip install scholarly "httpx<0.28" "bibtexparser<2"
    python fetch_scholar.py

Google Scholar has no official API and often blocks requests from cloud
servers. If every attempt fails, the script leaves scholar.json untouched,
so the website keeps showing the last good numbers.
"""

import datetime as dt
import json
import os
import sys
import time

from scholarly import ProxyGenerator, scholarly

SCHOLAR_ID = os.environ.get("SCHOLAR_ID", "").strip() or "ftpxQ0MAAAAJ"  # Tahir Abbas
ATTEMPTS = 6
BACKOFF_SECONDS = 20
OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scholar.json")


def use_free_proxies() -> bool:
    """Scholar blocks GitHub's servers, so retries go through free public proxies.
    Only public profile data is requested, and no credentials are sent."""
    try:
        pg = ProxyGenerator()
        if pg.FreeProxies():
            scholarly.use_proxy(pg)
            return True
    except Exception as exc:
        print(f"Proxy setup failed: {exc}", file=sys.stderr)
    return False


def fetch_profile():
    last_error, proxied = None, False
    for attempt in range(1, ATTEMPTS + 1):
        try:
            author = scholarly.search_author_id(SCHOLAR_ID)
            return scholarly.fill(author, sections=["basics", "indices", "counts"])
        except Exception as exc:
            last_error = exc
            print(f"Attempt {attempt}/{ATTEMPTS} ({'proxy' if proxied else 'direct'}) failed: {exc}",
                  file=sys.stderr)
            if attempt == ATTEMPTS:
                break
            if not proxied:
                proxied = use_free_proxies()
                if proxied:
                    continue
            time.sleep(BACKOFF_SECONDS)
    raise RuntimeError(f"Could not fetch the Scholar profile: {last_error}")


def main() -> int:
    if not SCHOLAR_ID:
        print("Set SCHOLAR_ID (the user=... value in your Scholar profile URL).", file=sys.stderr)
        return 1
    try:
        a = fetch_profile()
    except Exception as exc:
        print(f"{exc}\nscholar.json left unchanged.", file=sys.stderr)
        return 1

    per_year = a.get("cites_per_year") or {}
    stats = {
        "name": a.get("name", ""),
        "citations": int(a.get("citedby", 0) or 0),
        "citations_5y": int(a.get("citedby5y", 0) or 0),
        "h_index": int(a.get("hindex", 0) or 0),
        "i10_index": int(a.get("i10index", 0) or 0),
        "per_year": [{"year": int(y), "count": int(per_year[y])} for y in sorted(per_year)],
        "profile_url": f"https://scholar.google.com/citations?user={SCHOLAR_ID}",
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }

    # A zero count almost always means Scholar served a block page, not real data.
    if stats["citations"] == 0:
        print("Scholar returned zero citations (probably blocked); scholar.json left unchanged.",
              file=sys.stderr)
        return 1

    # Only rewrite the file if the numbers changed, so there is no daily commit
    # just for a new date. The widget shows the date of the last change.
    try:
        with open(OUT_PATH, encoding="utf-8") as f:
            old = json.load(f)
        if {k: v for k, v in old.items() if k != "updated"} == \
           {k: v for k, v in stats.items() if k != "updated"}:
            print("No change in citation numbers.")
            return 0
    except (FileNotFoundError, ValueError):
        pass

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    print(f"Wrote {OUT_PATH}: {stats['citations']} citations, h-index {stats['h_index']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
