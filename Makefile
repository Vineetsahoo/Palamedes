SHELL := /bin/sh

PYTHON ?= python3
VENV ?= .venv
VENV_PYTHON := $(VENV)/bin/python
ifeq ($(OS),Windows_NT)
VENV_PYTHON := $(VENV)/Scripts/python.exe
endif
PIP_VERSION := 26.3.1
PYTHON_VERSION := $(shell cat .python-version)
P ?= core
S ?=

.PHONY: help setup up ps logs down reset data-check db-migrate format lint test \
	test-contract test-db test-integration test-load test-e2e test-gate secrets check \
	train replay dbt inject site site-data case-study console pack gate eval-dev eval-test chaos release-check

help:
	@printf '%s\n' \
		'Palamedes development commands:' \
		'  setup          Create the Python environment and install local hooks' \
		'  up P=core      Start a Compose profile (core, elt, logs, stream, ops, replay)' \
		'  console        Start the Website + Palamedes Console at http://127.0.0.1:8080' \
		'  check          Run ruff, mypy, unit tests, contract tests, and secret scan' \
		'  test-e2e       Run Playwright browser scenarios (optional S=S1)' \
		'  eval-dev       Run offline B1-B7 and shuffled-label evaluation' \
		'Use docs/AGENTS.md for the full command list.'

setup:
	"$(PYTHON)" -m venv "$(VENV)"
	"$(VENV_PYTHON)" -m pip install --upgrade "pip==$(PIP_VERSION)"
	"$(VENV_PYTHON)" -m pip install --editable '.[dev,console,streaming,viz]'
	"$(VENV_PYTHON)" -m playwright install chromium

up:
	docker compose --profile $(P) up -d --wait

ps:
	docker compose ps

logs:
	docker compose logs -f $(S)

down:
	docker compose down

reset:
	docker compose down -v

data-check:
	"$(VENV_PYTHON)" scripts/data_check.py

db-migrate:
	"$(VENV_PYTHON)" scripts/db_migrate.py

format:
	"$(VENV_PYTHON)" -m ruff format palamedes services console injector evaluation tests e2e

lint:
	"$(VENV_PYTHON)" -m ruff check palamedes services console injector evaluation tests e2e
	"$(VENV_PYTHON)" -m mypy --strict palamedes

test:
	"$(VENV_PYTHON)" -m pytest tests/unit --cov=palamedes --cov-fail-under=80

test-contract:
	"$(VENV_PYTHON)" -m pytest tests/contract

test-db:
	"$(VENV_PYTHON)" -m pytest tests/db

test-integration:
	"$(VENV_PYTHON)" -m pytest tests/integration

test-load:
	"$(VENV_PYTHON)" -m pytest tests/load

test-e2e:
	"$(VENV_PYTHON)" -m pytest e2e $(if $(S),-k "$(S)",)

test-live: ## run the live repair situations without containers
	"$(VENV_PYTHON)" -m live.run --on threads --seed $(or $(SEED),101)

quantum-safe: ## show what happens when a signature method breaks
	"$(VENV_PYTHON)" -m evaluation.quantum_safe

verify-seals: ## check every sealed record
	"$(VENV_PYTHON)" scripts/verify_seals.py --public .keys/seal.pub.json

gate:
	"$(VENV_PYTHON)" -m pytest tests/gate

secrets:
	"$(VENV_PYTHON)" scripts/secret_scan.py

check: lint test test-contract test-gate secrets

train:
	"$(VENV_PYTHON)" -m evaluation.train

replay:
	"$(VENV_PYTHON)" -m services.replayer.main

dbt:
	dbt build --project-dir warehouse --profiles-dir warehouse

inject:
	"$(VENV_PYTHON)" -m injector.mixed --type $(or $(TYPE),M1) --level $(or $(LEVEL),medium) --seed $(or $(SEED),7)

site-data: ## work out the numbers that the public website shows
	"$(VENV_PYTHON)" scripts/worked_example.py
	"$(VENV_PYTHON)" -m evaluation.simulated
	"$(VENV_PYTHON)" -m evaluation.tamper

case-study: ## make the case study PDF from the result files
	"$(VENV_PYTHON)" scripts/build_case_study.py

site: ## build the public website into dist/
	"$(VENV_PYTHON)" scripts/build_site.py dist

console:
	"$(VENV_PYTHON)" -m uvicorn console.app:app --host 127.0.0.1 --port 8080

pack:
	"$(VENV_PYTHON)" -c "from pathlib import Path; from evaluation.pack import load_replay_pack; print(load_replay_pack(Path('packs/$(or $(INCIDENT),sample-m1-seed7)')))"

gate:
	"$(VENV_PYTHON)" -m evaluation.gate --incident $(or $(INCIDENT),sample-m1-seed7) --all-past-packs

eval-dev:
	"$(VENV_PYTHON)" -m evaluation.eval_runner --split dev

eval-test:
	"$(VENV_PYTHON)" -m evaluation.eval_runner --split test

chaos:
	"$(VENV_PYTHON)" palamedes-deploy/chaos/run_chaos.py $(or $(ACTION),status)

release-check:
	"$(VENV_PYTHON)" scripts/release_check.py
