#!/bin/sh
# Run tools/browse.py in jev-ultrafast's environment. JEV_ULTRAFAST overrides where that checkout lives.
here=$(cd "$(dirname "$0")" && pwd)
# jev's text helper (used only when the agent types into a field) defaults to api.deepseek.com, but
# TEXT_MODEL_API_KEY here is an OpenRouter key, so default to OpenRouter unless these are already set.
# .env.example names inception/mercury-2.5, which OpenRouter no longer lists (404). gemini-3.5-flash-lite returns
# 400 with TEXT_MODEL_REASONING=none; any other value makes jev send reasoning effort "low", which works.
export TEXT_MODEL_BASE_URL="${TEXT_MODEL_BASE_URL:-https://openrouter.ai/api/v1}"
export TEXT_MODEL="${TEXT_MODEL:-google/gemini-3.5-flash-lite}"
export TEXT_MODEL_REASONING="${TEXT_MODEL_REASONING:-low}"
exec uv run --quiet --project "${JEV_ULTRAFAST:-$HOME/code/jev-ultrafast}" python "$here/browse.py" "$@"
