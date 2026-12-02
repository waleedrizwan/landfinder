"""Scrape the cheapest land listings on earth and rank them by total price in USD.

cli.py runs these steps:
  sources/    the listing sites, one module each: search URLs, parser, crawl
  scrape/     fetching their pages: Chrome windows, plain HTTP, paging through a search
  listings/   what happens to a listing: saved, checked, flagged, verified, translated, merged with its duplicates
  output/     results.csv, report.html, coverage.csv and the website

monitor.py keeps the log, timings and progress of a run; dashboard.py is the window that shows them.
geo/ (towns, provinces, ZIP codes) and templates/ (the report, the website and its legal pages) are data files.
"""
