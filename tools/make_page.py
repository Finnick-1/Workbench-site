#!/usr/bin/env python3
"""
Wrap app/index.html (written for the Claude artifact, which adds its own
<html>/<head>) into a complete standalone page for the website.

Usage: python3 make_page.py app/index.html OUT/index.html
"""
import os, sys

src, out = sys.argv[1], sys.argv[2]
import datetime
page = open(src, encoding="utf-8").read().replace("BUILD_ISO", datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
# patents the USPTO withdrew after grant (no official copy exists): written by withdrawn.py
_wd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "withdrawn.json")
page = page.replace("/*WITHDRAWN_IDS*/[]", open(_wd).read().strip() if os.path.exists(_wd) else "[]")
# patents whose USPTO PDF fails (422: too long for the PDF builder), found by the link check
_np = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nopdf.json")
page = page.replace("/*NOPDF_IDS*/[]", open(_np).read().strip() if os.path.exists(_np) else "[]")
cut = page.index("<header")
head, body = page[:cut], page[cut:]
head = head.replace('<meta name="claude:viewport-fit-sides" content="cover">\n', "")
doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data: blob: https:; media-src 'self' data: blob:; connect-src 'self' https://img.workbenchideas.com https://evugdkbncakmgxcssptv.supabase.co wss://evugdkbncakmgxcssptv.supabase.co https://finnick-1.github.io; worker-src 'self' blob:; manifest-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="Explore 111,000+ US patents with their original drawings, sorted by the jobs that use them.">
<meta property="og:title" content="Download WorkBench">
<meta name="twitter:title" content="Download WorkBench">
<meta name="apple-mobile-web-app-title" content="WorkBench">
<meta property="og:description" content="Explore 111,000+ US patents with their original drawings, sorted by the jobs that use them.">
<meta property="og:url" content="https://workbenchideas.com/">
<meta property="og:type" content="website">
<link rel="canonical" href="https://workbenchideas.com/">
<meta name="theme-color" content="#0a0e13">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="icon.svg?v=4" type="image/svg+xml">
<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png?v=4">
<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png?v=4">
{head}</head>
<body>
{body}</body>
</html>
"""
open(out, "w", encoding="utf-8").write(doc)
print(f"wrote {out} ({len(doc) // 1024} KB)")
