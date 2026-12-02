.DEFAULT_GOAL := native
.PHONY: fetch native probe verify-probe verify-probe-windows smoke smoke-native test host-tools

PYTHON ?= python3
DENO ?= deno
ENGINE ?= quickjs
JOBS ?= 2
HOST_TOOLS ?= pinned

fetch:
	$(PYTHON) scripts/fetch.py

native:
	$(PYTHON) scripts/build.py --engine $(ENGINE) --jobs $(JOBS) --host-tools $(HOST_TOOLS)

host-tools:
	$(PYTHON) scripts/bootstrap.py --libclang

probe:
	$(PYTHON) scripts/probe.py

verify-probe:
	$(PYTHON) scripts/verify_probe.py

verify-probe-windows:
	$(PYTHON) scripts/verify_probe.py --windows

smoke:
	$(PYTHON) scripts/smoke.py -- $(DENO)

smoke-native: native
	$(PYTHON) scripts/smoke.py -- ./build/native-quickjs/deno

test:
	$(PYTHON) -m unittest discover -s tests -v
