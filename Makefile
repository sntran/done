.PHONY: fetch smoke

PYTHON ?= python3
DENO ?= deno

fetch:
	$(PYTHON) scripts/fetch.py

smoke:
	$(PYTHON) scripts/smoke.py -- $(DENO)
