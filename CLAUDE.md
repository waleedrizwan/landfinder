# landfinder: notes for Claude

## Layout

- `landfinder/` is all the code; the docstring of its `__init__.py` says what is where. Tests are `tests/test_<module>.py`.
- `functions/` (password gate, visitor count) and `wrangler.toml` must stay in the root: that's where `wrangler pages deploy`
  looks for them. Without `functions/` the site would be published with no password.
- `data/`, `logs/`, `site/`, `results.csv`, `report.html` and `coverage.csv` are written by a run and aren't in git.

## Looking at websites

Use `tools/browse.sh` (Jev Ultrafast, from `~/code/jev-ultrafast`), not the Claude in Chrome tools
(`mcp__claude-in-chrome__*`), unless the user asks for Claude in Chrome by name.

```sh
tools/browse.sh URL                      # read the page once: visible text + controls, no model calls
tools/browse.sh URL "narrow goal"        # agent clicks/types/scrolls towards the goal, then prints the page
tools/browse.sh URL "goal" --json        # final url, text, indexed controls and action history as JSON
```

- It opens a background tab in the user's real Chrome (their profile and sign-ins) through Browser Harness. The
  first run after Chrome starts may show "Allow remote debugging?"; the user clicks Allow, or runs
  `uv run --project ~/code/jev-ultrafast browser-harness mac-approve`.
- Sites with a bot check (Properstar's Azure WAF "checking you're not a bot") need `--wait 10`; without it the
  read returns the challenge page.
- `status: done` is the agent's own claim. Confirm the outcome from the printed URL and page text.
- Goals cost TypeSafe + OpenRouter calls; a plain read costs nothing. Keep goals narrow ("open X", "filter to Y,
  stop when results show"). It has a 60-action budget.
- Use it for looking, not scraping: the scraper itself is `landfinder/`, which drives its own Chrome. Load slow-to-anger
  sites (Properstar, LandWatch, HOMES) gently, a page every ~10 s.
- It can't handle iframes, shadow DOM, file uploads or pop-up tabs.
