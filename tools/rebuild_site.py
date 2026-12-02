#!/usr/bin/env python3
"""Rebuild site/index.html (and the legal pages) from the existing site/data.json, without scraping.
Handy after editing landfinder/templates/: run it, then serve site/ to look at the result.
  .venv/bin/python tools/rebuild_site.py
"""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from landfinder import paths  # noqa: E402
from landfinder.output.site import write_site_pages  # noqa: E402

with open(os.path.join(paths.SITE, "data.json")) as f:
    data = json.load(f)
write_site_pages(data.get("more", []))
print("rebuilt site/index.html (%d listings in data.json, %d more files)" % (len(data["rows"]), len(data.get("more", []))))
