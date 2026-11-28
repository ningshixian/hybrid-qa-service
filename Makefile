PYTHON ?= python

.PHONY: run-api run-etl run-pathway run-index test lint typecheck check

run-api:
	$(PYTHON) -m uvicorn hybrid_qa_service.main:app --reload --port 8080

run-etl:
	$(PYTHON) -m hybrid_qa_service.workers.etl_worker

run-pathway:
	$(PYTHON) -m hybrid_qa_service.workers.pathway_worker

run-index:
	$(PYTHON) -m hybrid_qa_service.workers.index_worker

test:
	pytest tests -q

lint:
	ruff check .

typecheck:
	mypy hybrid_qa_service

check: lint typecheck test
