PYTHON ?= python3
PYTEST ?= pytest

.PHONY: help test lint demo verify-claims up down ui-install ui-dev ui-build

help:
	@echo "Available targets:"
	@echo "  make test           - Run pytest suite"
	@echo "  make lint           - Compile-check all Python sources"
	@echo "  make demo           - One-command placeholder-profile demo run (screenplay -> MP4/bundle when ffmpeg present)"
	@echo "  make verify-claims  - Verify README/capability-matrix claims against the capability registry"
	@echo "  make up             - Start the single-service Docker Compose studio"
	@echo "  make down           - Stop Docker Compose services"
	@echo "  make ui-install     - Install React Studio dependencies (frontend/)"
	@echo "  make ui-dev         - Vite dev server for the React Studio (:5173, proxies API)"
	@echo "  make ui-build       - Type-check + build the React Studio into frontend/dist"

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

ui-install:
	cd frontend && npm install

ui-dev:
	cd frontend && npm run dev

ui-build:
	cd frontend && npm run build
