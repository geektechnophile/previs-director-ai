PYTHON ?= python3
PYTEST ?= pytest

.PHONY: help up down test lint bootstrap verify-infra profiles smoke clean ci-local cli

help:
	@echo "Available targets:"
	@echo "  make up           - Start Docker Compose stack and run bootstrap/checks"
	@echo "  make down         - Stop Docker Compose services"
	@echo "  make lint         - Run AST syntax check across Python files"
	@echo "  make test         - Run pytest suite"
	@echo "  make bootstrap    - Run adapter bootstrap check"
	@echo "  make verify-infra - Run infrastructure and adapter connectivity probe"
	@echo "  make profiles     - Inspect local/aws/oci/azure adapter profiles"
	@echo "  make smoke        - Run end-to-end smoke script"
	@echo "  make clean        - Clean local runtime and temporary test state directories"
	@echo "  make ci-local     - Run lint, health check, smoke test, pytest, and cleanup"
	@echo "  make cli          - Run CLI pipeline (pass SCRIPT_FILE=... or SCRIPT_TEXT=...)"

up:
	$(PYTHON) scripts/run_local_stack.py

down:
	docker compose down

lint:
	$(PYTHON) scripts/lint_and_verify.py

test:
	$(PYTEST) -q

bootstrap:
	$(PYTHON) scripts/bootstrap_adapters.py

verify-infra:
	$(PYTHON) scripts/verify_infra.py

profiles:
	$(PYTHON) scripts/check_adapter_profiles.py

smoke:
	$(PYTHON) scripts/smoke_all.py

clean:
	$(PYTHON) scripts/clean_local_state.py

ci-local:
	$(PYTHON) scripts/lint_and_verify.py && $(PYTHON) scripts/check_repo_health.py && $(PYTHON) scripts/smoke_all.py && $(PYTEST) -q && $(PYTHON) scripts/clean_local_state.py

cli:
	$(PYTHON) scripts/run_pipeline_cli.py --script-text "$(SCRIPT_TEXT)"