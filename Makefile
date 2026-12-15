.DEFAULT_GOAL := help
TEST ?=
KEEP ?= 0
VERSION ?=
BUMP ?=
OUT ?= dist/candidate
BASE ?=
DEV = uv run --no-project --python '>=3.11' scripts/dev.py
export PVM_CALLER_PATH := $(PATH)
export UV_PROJECT_ENVIRONMENT := $(CURDIR)/.venv

.PHONY: help setup dev test check check-docs demo version doctor install uninstall candidate

help:
	@printf '%s\n' \
	  'PVM development — run here, or make -C /path/to/checkout TARGET' \
	  '' \
	  'Start developing: make dev          Prepare and enter a development shell; exit to leave' \
	  'Prepare only:     make setup        Sync this checkout’s editable .venv; no tool install' \
	  'Try the loop:     make demo         Verified disposable example (KEEP=1 keeps it)' \
	  'While editing:    make test         All tests; TEST=substring focuses feedback' \
	  'Before handoff:   make check        Lock, all tests (including the complete demo), whitespace' \
	  'Docs-only edit:   make check-docs BASE=<verified-commit>   Refuses non-documentation changes' \
	  'Build candidate:  make candidate   Local wheel + guide + checksums; OUT=new/folder' \
	  'Compare versions: make version      Development versus independently installed identity' \
	  'Designate:        make version VERSION=0.2.0a3.dev0   Or BUMP=patch; no release or install' \
	  'Troubleshoot:     make doctor       Context, tools, identity, and PATH selection' \
	  'Install/update:   make install      Independent snapshot, including same-version changes' \
	  'Remove install:   make uninstall    Remove uv’s PVM tool; keep development and projects' \
	  '' \
	  'Inside make dev: use pvm directly, from any project directory.' \
	  'Prerequisites and journeys: docs/development/README.md'

setup:
	@uv sync

dev: setup
	@printf '%s\n' 'PVM development shell: use pvm anywhere; exit returns to your parent environment.'
	@BASH_SILENCE_DEPRECATION_WARNING=1 PS1='(pvm-dev) \w \$$ ' uv run --locked /bin/bash --noprofile --norc -i

test:
	@uv run python scripts/verify.py tests $(if $(TEST),--match "$(TEST)",)

# Recipes stay sequential under make -j. A focused TEST never narrows this gate.
check:
	@uv lock --check
	@uv run --locked python scripts/verify.py tests
	@git diff --check
	@git diff --cached --check

check-docs:
	@uv run --no-project --python '>=3.11' scripts/verify.py docs --base "$(BASE)"

demo:
	@uv run python examples/first_loop.py --human $(if $(filter 1,$(KEEP)),--keep,)

version:
	@$(DEV) version $(if $(VERSION),--set "$(VERSION)",) $(if $(BUMP),--bump "$(BUMP)",)

doctor:
	@$(DEV) doctor

install:
	@$(DEV) install

uninstall:
	@$(DEV) uninstall

candidate:
	@uv run --locked python scripts/candidate.py --to "$(OUT)"
