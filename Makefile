.DEFAULT_GOAL := native
.PHONY: fetch native smoke smoke-native test

PYTHON ?= python3
DENO ?= deno
ENGINE ?= quickjs
JOBS ?= 2

fetch:
	$(PYTHON) scripts/fetch.py

native:
	$(PYTHON) scripts/build.py --engine $(ENGINE) --jobs $(JOBS)

smoke:
	$(PYTHON) scripts/smoke.py -- $(DENO)

smoke-native: native
	$(PYTHON) scripts/smoke.py -- ./build/native-quickjs/deno

test:
	$(PYTHON) -m unittest discover -s tests -v
