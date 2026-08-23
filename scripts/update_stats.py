#!/usr/bin/env python3
"""
Counts live business site folders in the private final-website-files repo
and writes:
  - stats.json        (raw data, for your own records)
  - stats-badge.json  (shields.io endpoint format, consumed by the README badge)

Why this approach: the deployment pipeline puts every business site in its
own subfolder inside ONE Cloudflare Pages project (final-website-files),
organized by city:
    Pittsburgh/scott-mechanical-services-example-website/
    Cleveland/some-other-business-example-website/
    ...
Custom subdomains (like b-j-z-repairz-example-website.alexweber.org) are
routed to these folders via Cloudflare rules, not via separate Pages
projects or custom domains — so the Cloudflare API has no clean "count"
for this. The real source of truth is the folder structure itself, read
via the GitHub API's Git Trees endpoint.

Note: this used to be one recursive tree call, but once the repo passed
~2,600 site folders the full recursive tree exceeded what GitHub will
serve in a single response (~100k entries / 7 MB) and the endpoint began
returning 500s. We only care about two folder levels (city / site), so
we now fetch the top-level tree and then each city's tree NON-recursively
— a few dozen tiny calls that work at any repo size.

Auth: reads GH_PAT, GH_OWNER, GH_REPO, GH_BRANCH from environment variables.
Set GH_PAT as a repo secret — a fine-grained PAT with read-only "Contents"
access to the final-website-files repo is enough.
"""

import os
import sys
import json
import re
import time
import datetime
import urllib.request
import urllib.error

GH_PAT = os.environ.get("GH_PAT")
GH_OWNER = os.environ.get("GH_OWNER", "AlexWeber64")
GH_REPO = os.environ.get("GH_REPO", "final-website-files")
GH_BRANCH = os.environ.get("GH_BRANCH", "main")

# Matches site folder names like "scott-mechanical-services-example-website"
# (one folder inside a city folder).
SITE_NAME_RE = re.compile(r"^[^/]+-example-website$")

API_BASE = f"https://api.github.com/repos/{GH_OWNER}/{GH_REPO}/git/trees"


def api_get(url, retries=3):
    """GET a GitHub API URL with auth, retrying transient 5xx errors."""
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {GH_PAT}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            if e.code >= 500 and attempt < retries:
                wait = 2 ** attempt
                print(
                    f"GitHub API {e.code} on {url} "
                    f"(attempt {attempt}/{retries}), retrying in {wait}s...",
                    file=sys.stderr,
                )
                time.sleep(wait)
                continue
            print(f"GitHub API error: {e.code} {body} ({url})", file=sys.stderr)
            sys.exit(1)


def count_site_folders():
    """Count city/site folders using shallow (non-recursive) tree calls.

    The top-level tree lists city folders; each city's tree lists site
    folders. This avoids recursive=1, which fails with 500s once the
    repo's full tree is too large for GitHub to serve.
    """
    root = api_get(f"{API_BASE}/{GH_BRANCH}")
    count = 0
    for city in root.get("tree", []):
        if city.get("type") != "tree":
            continue
        city_tree = api_get(f"{API_BASE}/{city['sha']}")
        count += sum(
            1
            for item in city_tree.get("tree", [])
            if item.get("type") == "tree"
            and SITE_NAME_RE.match(item.get("path", ""))
        )
    return count


def main():
    if not GH_PAT:
        print("Missing GH_PAT environment variable.", file=sys.stderr)
        sys.exit(1)

    count = count_site_folders()
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    stats = {
        "sites_deployed": count,
        "last_updated_utc": now,
    }
    with open("stats.json", "w") as f:
        json.dump(stats, f, indent=2)

    badge = {
        "schemaVersion": 1,
        "label": "live sites deployed",
        "message": f"{count:,}",
        "color": "0969da",
        "cacheSeconds": 300,
    }
    with open("stats-badge.json", "w") as f:
        json.dump(badge, f, indent=2)

    print(f"Updated stats: {count} live site folders found.")


if __name__ == "__main__":
    main()
