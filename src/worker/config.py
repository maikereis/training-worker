"""Worker configuration."""

from functools import lru_cache

from pydantic import AmqpDsn, Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
    )

    # RabbitMQ
    rabbitmq_uri: AmqpDsn = Field(
        default="amqp://training:training-service-123@rabbitmq:5672/ml-training"  # type: ignore[assignment]
    )
    rabbitmq_exchange: str = "training-events"
    training_queue: str = "training-jobs"

    # MLflow
    mlflow_tracking_uri: HttpUrl = Field(
        default="http://mlflow-server:5000"  # type: ignore[assignment]
    )
    mlflow_experiment_name: str = "anomaly-detection-training"

    # Model hyperparameters
    contamination: float = 0.1  # Expected proportion of outliers
    n_estimators: int = 100
    max_samples: str | int = "auto"
    random_state: int = 42


@lru_cache
def get_settings() -> Settings:
    return Settings()
