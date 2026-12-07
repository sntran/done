.DEFAULT_GOAL := build
.PHONY: fetch native verify-native verify-native-relocated verify-ape verify-ape-relocated verify-ape-windows ape-attempt audit-abi probe probe-rust verify-probe verify-probe-windows smoke smoke-native test host-tools clean run

PYTHON ?= python3
DENO ?= deno
ENGINE ?= quickjs
JOBS ?= 2
HOST_TOOLS ?= pinned

fetch:
	$(PYTHON) scripts/fetch.py

.PHONY: build
build:
	$(PYTHON) scripts/ape.py --optimize --jobs $(JOBS)
	$(PYTHON) scripts/verify_native.py --ape --hide-source

native:
	$(PYTHON) scripts/build.py --engine $(ENGINE) --jobs $(JOBS) --host-tools $(HOST_TOOLS)

verify-native:
	$(PYTHON) scripts/verify_native.py

verify-native-relocated:
	$(PYTHON) scripts/verify_native.py --hide-source

verify-ape:
	$(PYTHON) scripts/verify_native.py --ape

verify-ape-relocated:
	$(PYTHON) scripts/verify_native.py --ape --hide-source

verify-ape-windows:
	$(PYTHON) scripts/verify_windows.py --export

ape-attempt:
	$(PYTHON) scripts/ape.py --jobs $(JOBS)

audit-abi:
	$(PYTHON) scripts/audit_abi.py

probe-rust:
	$(PYTHON) scripts/probe_rust.py

host-tools:
	$(PYTHON) scripts/bootstrap.py --libclang

probe:
	$(PYTHON) scripts/probe.py

.PHONY: audit-engine
audit-engine:
	$(PYTHON) scripts/audit_engine.py

.PHONY: test-adapter test-adapter-asan
test-adapter:
	$(PYTHON) scripts/test_adapter.py

test-adapter-asan:
	$(PYTHON) scripts/test_adapter.py --asan

.PHONY: capabilities capabilities-native capabilities-source-hidden capabilities-native-source-hidden
capabilities:
	$(PYTHON) scripts/capabilities.py

capabilities-native:
	$(PYTHON) scripts/capabilities.py --native

capabilities-source-hidden:
	$(PYTHON) scripts/capabilities.py --hide-source

capabilities-native-source-hidden:
	$(PYTHON) scripts/capabilities.py --native --hide-source

verify-probe:
	$(PYTHON) scripts/verify_probe.py

verify-probe-windows:
	$(PYTHON) scripts/verify_probe.py --windows

smoke:
	$(PYTHON) scripts/smoke.py -- $(DENO)

smoke-native:
	$(PYTHON) scripts/smoke.py -- ./build/native-quickjs/deno

test:
	$(PYTHON) -m unittest discover -s tests -v

.PHONY: test-portable-poll test-portable-poll-windows test-portable-poll-asan
test-portable-poll:
	$(PYTHON) scripts/test_portable_poll.py

test-portable-poll-windows:
	$(PYTHON) scripts/test_portable_poll.py --windows

test-portable-poll-asan:
	$(PYTHON) scripts/test_portable_poll.py --asan

clean:
	$(PYTHON) scripts/clean.py --apply

run:
	$(PYTHON) scripts/run.py $(ARGS)

.PHONY: size
size:
	$(PYTHON) scripts/binary_size.py

.PHONY: node-compat
node-compat:
	$(PYTHON) scripts/node_compat.py

.PHONY: node-apps test-socket-abi test-socket-abi-windows
node-apps:
	$(PYTHON) scripts/node_apps.py

.PHONY: node-features node-compat-extended
node-features:
	$(PYTHON) scripts/node_features.py --include-node-cli

.PHONY: node-npm
node-npm:
	$(PYTHON) scripts/node_npm.py

node-compat-extended:
	$(PYTHON) scripts/node_compat.py --extended

.PHONY: test-statfs-abi test-statfs-abi-windows
test-statfs-abi:
	$(PYTHON) scripts/test_statfs_abi.py

test-statfs-abi-windows:
	$(PYTHON) scripts/test_statfs_abi.py --windows

test-socket-abi:
	$(PYTHON) scripts/test_socket_abi.py

test-socket-abi-windows:
	$(PYTHON) scripts/test_socket_abi.py --windows

.PHONY: node-compat-baseline
node-compat-baseline:
	$(PYTHON) scripts/node_compat.py --check-baseline

.PHONY: test-buffer-ownership
test-buffer-ownership:
	$(PYTHON) scripts/test_buffer_ownership.py
