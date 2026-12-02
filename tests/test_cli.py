"""The command line: every module loads, and a run without scraping rebuilds the outputs."""
import csv, json, subprocess, sys

from landfinder import cli
from landfinder.listings import check
from conftest import ROOT


def test_help():
    p = subprocess.run([sys.executable, "-m", "landfinder", "--help"], cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout.startswith("usage: ./run.sh") and "--sources" in p.stdout


def test_report_only(workdir, monkeypatch):
    rec = {"source": "landwatch", "country": "US", "region": "Texas", "title": "Lot", "description": "", "price": 5000,
           "currency": "USD", "acres": 2.0, "url": "https://www.landwatch.com/x/pid/1", "scraped_at": "2026-10-01T00:00:00"}
    (workdir / "data" / "listings.jsonl").write_text(json.dumps(rec) + "\n")
    monkeypatch.setattr(sys, "argv", ["run.sh", "--report-only", "--no-translate"])
    monkeypatch.setattr(check, "FINALIZE_MEMO", None)  # main() turns it on; this turns it off again afterwards
    cli.main()
    with open(workdir / "results.csv", newline="") as f:
        assert [r["url"] for r in csv.DictReader(f)] == [rec["url"]]
    assert json.loads((workdir / "site" / "data.json").read_text())["rows"][0][8] == rec["url"]
