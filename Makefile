# Offline harness smoke. No SEMTWIN_KEY / ANTHROPIC_API_KEY required.
.PHONY: smoke smoke-contracts

# --inexact keeps the opt-in live / vision groups installed.
smoke:
	uv sync --group dev --inexact
	uv run pytest -m "not live and not vision"
	uv run python -m sem_hunt.practice --dry-run --task try-hunt-particle-find
	uv run python -m sem_hunt.sandbox_adversity --dry-run --engine staged-vision --trials 1

smoke-contracts:
	uv run pytest tests/test_staged_hunt.py tests/test_vision_filter.py tests/test_vision_prompts.py -q
