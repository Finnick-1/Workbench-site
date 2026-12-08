#!/usr/bin/env bash
# Rebuild the website's data and page from the live catalog and the sprite map.
# Run from the repository root. Needs: python3 with pillow installed.
set -euo pipefail
python3 tools/fetch_db.py /tmp/catalog.json
SPRITES=img/sprites.json SHEET=10 python3 tools/build_site.py /tmp/catalog.json /tmp/no-drawings .
python3 tools/make_daily.py
python3 tools/withdrawn.py || echo 'withdrawn list not refreshed (USPTO download failed); keeping the old one'
python3 tools/make_page.py tools/index.src.html index.html
mkdir -p backup && gzip -9 -c /tmp/catalog.json > backup/catalog.json.gz   # nightly copy of the whole catalog, summaries included
echo "built $(date -u +%FT%TZ)"
