PYTHON ?= python3
PYTEST ?= pytest

.PHONY: help test lint demo verify-claims up down

help:
	@echo "Available targets:"
	@echo "  make test           - Run pytest suite"
	@echo "  make lint           - Compile-check all Python sources"
	@echo "  make demo           - One-command placeholder-profile demo run (screenplay -> MP4/bundle when ffmpeg present)"
	@echo "  make verify-claims  - Verify README/capability-matrix claims against the capability registry"
	@echo "  make up             - Start the single-service Docker Compose studio"
	@echo "  make down           - Stop Docker Compose services"

test:
	$(PYTEST) -q

lint:
	$(PYTHON) -m compileall -q src tests scripts
	ruff check src tests scripts
	mypy src/previs

demo:
	$(PYTHON) scripts/demo.py

verify-claims:
	$(PYTHON) scripts/verify_claims.py

up:
	docker compose up --build

down:
	docker compose down
