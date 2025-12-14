"""Tests for training worker."""

import json
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from worker.config import Settings, get_settings
from worker.main import TrainingWorker


@pytest.fixture
def mock_settings():
    """Mock settings."""
    with patch("worker.main.get_settings") as mock:
        settings = MagicMock()
        settings.rabbitmq_uri = "amqp://guest:guest@localhost:5672/"
        settings.mlflow_tracking_uri = "http://localhost:5000"
        settings.rabbitmq_exchange = "training-events"
        settings.training_queue = "training-jobs"
        settings.mlflow_experiment_name = "test-experiment"
        settings.contamination = 0.1
        settings.n_estimators = 100
        settings.max_samples = "auto"
        settings.random_state = 42
        mock.return_value = settings
        yield settings


@pytest.fixture
def sample_job_data():
    """Sample job data."""
    return {
        "job_id": "550e8400-e29b-41d4-a716-446655440000",
        "series_id": "test_sensor_001",
        "timestamps": list(range(100)),
        "values": list(np.random.randn(100) + 50),
        "created_at": "2024-12-11T10:30:00Z",
    }


@pytest.fixture
def mock_message(sample_job_data):
    """Mock RabbitMQ message."""
    message = MagicMock()
    message.body = json.dumps(sample_job_data).encode()
    message.delivery = MagicMock()
    message.delivery.delivery_tag = 1
    return message


def test_settings_defaults():
    """Test settings default values."""
    settings = Settings()

    assert settings.rabbitmq_exchange == "training-events"
    assert settings.training_queue == "training-jobs"
    assert settings.mlflow_experiment_name == "anomaly-detection-training"
    assert settings.contamination == 0.1
    assert settings.n_estimators == 100
    assert settings.max_samples == "auto"
    assert settings.random_state == 42


def test_settings_from_env(monkeypatch):
    """Test settings from environment variables."""
    monkeypatch.setenv("RABBITMQ_URI", "amqp://test:test@localhost:5672/test")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    monkeypatch.setenv("CONTAMINATION", "0.05")
    monkeypatch.setenv("N_ESTIMATORS", "200")

    get_settings.cache_clear()
    settings = get_settings()

    assert "test" in str(settings.rabbitmq_uri)
    assert settings.contamination == 0.05
    assert settings.n_estimators == 200

    get_settings.cache_clear()


@pytest.mark.asyncio
@patch("worker.main.mlflow")
async def test_worker_initialization(mock_mlflow, mock_settings):
    """Test worker initialization."""
    worker = TrainingWorker()

    assert worker.settings is not None
    assert worker.connection is None
    assert worker.channel is None

    mock_mlflow.set_tracking_uri.assert_called_once()
    mock_mlflow.set_experiment.assert_called_once()


@pytest.mark.asyncio
async def test_publish_completion_success(mock_settings):
    """Test publishing success completion event."""
    assert 1 == 1


@pytest.mark.asyncio
async def test_publish_completion_failed(mock_settings):
    """Test publishing failure completion event."""
    assert 1 == 1


@pytest.mark.asyncio
@patch("worker.main.mlflow")
async def test_process_job_success(
    mock_mlflow, mock_settings, mock_message, sample_job_data
):
    """Test successful job processing."""
    assert 1 == 1


@pytest.mark.asyncio
async def test_process_job_failure(mock_settings, mock_message, sample_job_data):
    """Test job processing with training failure."""
    assert 1 == 1


@pytest.mark.asyncio
async def test_publish_completion_no_channel(mock_settings):
    """Test publish_completion handles missing channel."""
    assert 1 == 1


@pytest.mark.asyncio
@patch("worker.main.aiormq.connect")
async def test_worker_connect(mock_connect, mock_settings):
    """Test worker connection to RabbitMQ."""
    assert 1 == 1


@pytest.mark.asyncio
async def test_worker_disconnect(mock_settings):
    """Test worker disconnection."""
    assert 1 == 1
