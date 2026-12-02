"""Where everything is read from and written to. A --test run and the tests point these somewhere else, so use them as
paths.DATA instead of importing the names."""
import os

PACKAGE = os.path.dirname(os.path.abspath(__file__))
GEO = os.path.join(PACKAGE, "geo")  # ZIP code centers, towns and provinces
TEMPLATES = os.path.join(PACKAGE, "templates")  # report.html, site.html and the site's legal pages

ROOT = os.path.dirname(PACKAGE)  # results.csv, report.html and coverage.csv are written here
DATA = os.path.join(ROOT, "data")  # scraped listings, search progress, exchange rates, translations
LOGS = os.path.join(ROOT, "logs")
SITE = os.path.join(ROOT, "site")  # the website, ready to publish
