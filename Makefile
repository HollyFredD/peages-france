.PHONY: web web-serve install lint lint-scripts test test-all pipeline collect-all check-updates geo serve validate clean

PY := .venv/bin/python
PIP := .venv/bin/pip
PEAGES := .venv/bin/peages

install:
	python3 -m venv .venv
	$(PIP) install --quiet --upgrade pip
	$(PIP) install --quiet -e ".[dev]"

lint:
	.venv/bin/ruff check src tests

lint-scripts:
	bash -n proxmox/*.sh proxmox/lib/*.sh
	@if command -v shellcheck >/dev/null; then shellcheck -x proxmox/*.sh proxmox/lib/*.sh; else echo "shellcheck absent (bash -n uniquement)"; fi

test:
	.venv/bin/pytest -q -m "not integration"

test-all:
	.venv/bin/pytest -q

collect-all:
	$(PEAGES) collect-all

check-updates:
	$(PEAGES) check-updates

pipeline:
	$(PEAGES) pipeline

geo:
	$(PEAGES) geo

serve:
	$(PEAGES) serve --host 127.0.0.1 --port 8000

validate:
	@for f in data/exports/*.parquet; do \
		echo "== $$f"; \
		$(PEAGES) validate "$$f" || exit 1; \
	done

clean:
	rm -rf .pytest_cache .ruff_cache dist build

web:
	$(PY) scripts/build_web_data.py

web-serve: web
	python3 -m http.server 8080 -d web
