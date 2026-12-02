#!/bin/zsh
# Double-click (or run) to do what the daily job does, with a window to watch: full fresh scrape of every source
# (the scraper opens its dashboard window), then the site is rebuilt and published. The Mac stays awake until it's done.
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
set -o pipefail
mkdir -p logs
LOG="logs/daily-$(date +%F).log"
if pgrep -f -- '-m landfinder( |$)' >/dev/null; then
  echo "A scrape is already running; opening its dashboard window."
  exec .venv/bin/python -m landfinder.dashboard
fi
echo "== start $(date)" | tee -a "$LOG"
echo "Log: $LOG"
# --delta-trial: for the week of 12 Nov 2026, also measure a newest-first pass (logs/delta-trial.jsonl); remove after
if caffeinate -i ./run.sh --fresh --hidden --delta-trial "$@" 2>&1 | tee -a "$LOG"; then
  tools/publish.sh 2>&1 | tee -a "$LOG"
fi
echo "== end $(date) (exit $?)" | tee -a "$LOG"
echo; echo "Done. You can close this window."
