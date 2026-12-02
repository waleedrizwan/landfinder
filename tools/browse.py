"""Look at a website with Jev Ultrafast (Browser Use x TypeSafe) instead of Claude in Chrome.

Opens the URL in a background tab of the user's real Chrome (through Browser Harness), lets the agent work
towards the goal, then prints what it did and the visible text of the page it ended on. Read-only checks
only: this is for looking at listing sites, not for scraping them (landfinder.py does that with Playwright).

    tools/browse.sh URL "goal"            # see tools/browse.sh for the uv invocation
    tools/browse.sh URL "goal" --json     # full final state as JSON (url, text, actions, history)
    tools/browse.sh URL                   # no goal: just read the page once, no model calls
    tools/browse.sh URL --wait 8          # wait 8 s after load first (bot checks)

Needs ~/code/jev-ultrafast synced (uv sync) and TYPESAFE_API_KEY / TEXT_MODEL_API_KEY in the environment.
A DONE status is the agent's own claim, not proof: check the printed page text.
"""

import argparse
import json
import sys
import time

from jev_ultrafast import Agent
from jev_ultrafast.browser import Browser


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("goal", nargs="*", help="one or more goals, in order; omit to only read the page")
    ap.add_argument("--json", action="store_true", help="print the final state as JSON")
    ap.add_argument("--wait", type=float, default=0, help="seconds to wait after load before reading/acting "
                    "(lets bot-check pages such as Properstar's clear)")
    ap.add_argument("--max-chars", type=int, default=6000, help="truncate printed page text (default 6000)")
    a = ap.parse_args()

    if not a.goal:  # plain read: one snapshot, no TypeSafe or LLM calls
        b = Browser(a.url)
        try:
            time.sleep(a.wait)
            page = b.observe(screenshot=False)
        finally:
            b.close()
        state = {"status": "read", "elapsed_ms": 0, "history": [], "page": page}
    else:
        if a.wait:  # Agent observes on construction, so open the page first and let it settle
            b = Browser(a.url)
            time.sleep(a.wait)
            b.close()
        with Agent(a.url, a.goal) as agent:
            state = agent.snapshot()
            try:
                for state in agent.run():
                    h = state["history"][-1] if state["history"] else None
                    print("%6d ms  %-8s %s" % (state["elapsed_ms"], state["status"],
                                              "%s %s" % (h["kind"], h["action"]) if h else ""), file=sys.stderr)
            except ValueError as e:  # step/model-call budget reached
                print("stopped: %s" % e, file=sys.stderr)
                state = agent.snapshot()

    page = state["page"]
    if a.json:
        out = {k: state.get(k) for k in ("status", "elapsed_ms", "history")}
        out["page"] = {k: page.get(k) for k in ("url", "title", "text", "actions")}
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
        return
    text = page.get("text") or ""
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    print("status: %s after %d actions, %d ms" % (state["status"], len(state["history"]), state["elapsed_ms"]))
    print("url:    %s" % page.get("url"))
    if page.get("title"):
        print("title:  %s" % page["title"])
    print()
    print(text[:a.max_chars] + ("\n... (%d more chars)" % (len(text) - a.max_chars) if len(text) > a.max_chars else ""))


if __name__ == "__main__":
    main()
