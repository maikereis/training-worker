.PHONY: help install-dev test test-cov lint format type-check clean
.PHONY: build run-docker run-local
.PHONY: rabbitmq-up rabbitmq-down rabbitmq-logs mlflow-ui

help:
	@echo "Training Worker - Available targets:"
	@echo "  install-dev    - Install development dependencies"
	@echo "  test          - Run tests"
	@echo "  test-cov      - Run tests with coverage"
	@echo "  lint          - Run ruff linter"
	@echo "  format        - Format code with ruff"
	@echo "  type-check    - Run type checking"
	@echo "  clean         - Remove cache and build artifacts"
	@echo ""
	@echo "  build         - Build Docker image"
	@echo "  run-docker    - Run worker in Docker"
	@echo "  run-local     - Run worker locally"
	@echo ""
	@echo "  rabbitmq-up   - Start RabbitMQ with Docker Compose"
	@echo "  rabbitmq-down - Stop RabbitMQ"
	@echo "  mlflow-ui     - Start MLflow UI"

install-dev:
	uv sync --all-extras
	uv run pre-commit install

test:
	uv run pytest tests/ -v

test-cov:
	uv run pytest tests/ --cov=worker --cov-report=term-missing --cov-report=html

lint:
	uv run ruff check src/worker/ tests/

format:
	uv run ruff format src/worker/ tests/
	uv run ruff check --fix src/worker/ tests/

type-check:
	uv run mypy src/worker/

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	rm -rf htmlcov/ .coverage

# Docker targets
build:
	docker build -t training-worker:latest .

run-docker:
	docker run --rm \
		--network host \
		-e RABBITMQ_URI=amqp://training:training-service-123@localhost:5672/ml-training \
		-e MLFLOW_TRACKING_URI=http://localhost:5000 \
		training-worker:latest

run-local:
	uv run python -m worker.main

# Development infrastructure
rabbitmq-up:
	docker compose -f ../docker-compose.rabbitmq.yml up -d
	@echo "RabbitMQ Management: http://localhost:15672"
	@echo "User: training / Pass: training-service-123"

rabbitmq-down:
	docker compose -f ../docker-compose.rabbitmq.yml down

rabbitmq-logs:
	docker compose -f ../docker-compose.rabbitmq.yml logs -f

mlflow-ui:
	@echo "Starting MLflow UI on http://localhost:5000"
	uv run mlflow ui --host 0.0.0.0 --port 5000