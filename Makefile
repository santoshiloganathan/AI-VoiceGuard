.PHONY: run backend frontend test benchmark generate-100k docker-up docker-down

PYTHON ?= python

run: backend

backend:
	$(PYTHON) -m uvicorn src.main:app --host 0.0.0.0 --port 8000

frontend:
	cd frontend && npm run dev

build-frontend:
	cd frontend && npm run build

test:
	$(PYTHON) -m pytest -v

benchmark:
	$(PYTHON) -m benchmarks.benchmark_runner --count 100000

generate-100k:
	$(PYTHON) -m src.ingestion.data_generator --count 100000 --output sample_data/synthetic_100k.jsonl

docker-up:
	docker compose up --build

docker-down:
	docker compose down
