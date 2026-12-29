PYTHON ?= python3

.PHONY: plan ingest status test check-secrets
plan:
	PYTHONPATH=src $(PYTHON) -m comtrade_intelligence plan
ingest:
	PYTHONPATH=src $(PYTHON) -m comtrade_intelligence ingest
status:
	PYTHONPATH=src $(PYTHON) -m comtrade_intelligence status
test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v
check-secrets:
	$(PYTHON) scripts/check_secrets.py
