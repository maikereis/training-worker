"""Training Worker - Consumes jobs and trains models."""

import asyncio
import json
import logging
from datetime import UTC, datetime

import aiormq
import aiormq.abc
import mlflow
import numpy as np
from sklearn.ensemble import IsolationForest  # type: ignore[import-untyped]

from worker.config import get_settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class TrainingWorker:
    """Worker that consumes training jobs and trains models."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.connection: aiormq.abc.AbstractConnection | None = None
        self.channel: aiormq.abc.AbstractChannel | None = None

        # Setup MLflow
        mlflow.set_tracking_uri(str(self.settings.mlflow_tracking_uri))
        mlflow.set_experiment(self.settings.mlflow_experiment_name)

    async def connect(self) -> None:
        """Connect to RabbitMQ."""
        logger.info(f"Connecting to RabbitMQ: {self.settings.rabbitmq_uri}")

        self.connection = await aiormq.connect(str(self.settings.rabbitmq_uri))
        self.channel = await self.connection.channel()
        await self.channel.basic_qos(prefetch_count=1)

        # Declare exchange
        await self.channel.exchange_declare(
            exchange=self.settings.rabbitmq_exchange,
            exchange_type="topic",
            durable=True,
        )

        # Declare queue
        await self.channel.queue_declare(
            queue=self.settings.training_queue,
            durable=True,
        )

        # Bind queue to exchange
        await self.channel.queue_bind(
            queue=self.settings.training_queue,
            exchange=self.settings.rabbitmq_exchange,
            routing_key="training.job.#",
        )

        logger.info(
            f"Connected to RabbitMQ, consuming from '{self.settings.training_queue}'"
        )

    async def disconnect(self) -> None:
        """Disconnect from RabbitMQ."""
        if self.connection:
            await self.connection.close()
        logger.info("Disconnected from RabbitMQ")

    async def process_job(self, message: aiormq.abc.DeliveredMessage) -> None:
        """Process a training job."""
        if not self.channel:
            logger.error("Cannot process job: channel not initialized")
            return

        try:
            # Parse job data
            job_data = json.loads(message.body)
            job_id = job_data["job_id"]
            series_id = job_data["series_id"]
            timestamps = job_data["timestamps"]
            values = job_data["values"]

            logger.info(f"Processing job {job_id} for series {series_id}")

            # Train model
            await self.train_model(
                series_id=series_id,
                job_id=job_id,
                timestamps=timestamps,
                values=values,
            )

            # Publish completion event
            await self.publish_completion(job_id, series_id, "success")

            # Acknowledge message
            await self.channel.basic_ack(message.delivery.delivery_tag)  # type: ignore[union-attr,arg-type]

            logger.info(f"Job {job_id} completed successfully")

        except Exception as e:
            logger.error(f"Error processing job: {e}", exc_info=True)
            try:
                job_id = json.loads(message.body).get("job_id", "unknown")
                series_id = json.loads(message.body).get("series_id", "unknown")
                await self.publish_completion(job_id, series_id, "failed", str(e))
            except Exception as pub_error:
                logger.error(f"Failed to publish error event: {pub_error}")

            # Reject message
            await self.channel.basic_nack(message.delivery.delivery_tag, requeue=False)  # type: ignore[union-attr,arg-type]

    async def train_model(
        self,
        series_id: str,
        job_id: str,
        timestamps: list[int],
        values: list[float],
    ) -> None:
        """Train IsolationForest model and register in MLflow."""

        # Sort data
        data = sorted(zip(timestamps, values, strict=True), key=lambda x: x[0])
        _, sorted_values = zip(*data, strict=True)

        # Prepare data
        X = np.array(sorted_values).reshape(-1, 1)

        # Start MLflow run
        with mlflow.start_run(run_name=f"train_{series_id}_{job_id[:8]}"):
            # Log parameters
            mlflow.log_param("series_id", series_id)
            mlflow.log_param("job_id", job_id)
            mlflow.log_param("n_samples", len(values))
            mlflow.log_param("contamination", self.settings.contamination)
            mlflow.log_param("n_estimators", self.settings.n_estimators)
            mlflow.log_param("max_samples", self.settings.max_samples)
            mlflow.log_param("random_state", self.settings.random_state)

            # Log data statistics
            mlflow.log_metric("data_mean", float(np.mean(values)))
            mlflow.log_metric("data_std", float(np.std(values)))
            mlflow.log_metric("data_min", float(np.min(values)))
            mlflow.log_metric("data_max", float(np.max(values)))

            # Train model
            logger.info(f"Training IsolationForest for series {series_id}")
            model = IsolationForest(
                contamination=self.settings.contamination,
                n_estimators=self.settings.n_estimators,
                max_samples=self.settings.max_samples,
                random_state=self.settings.random_state,
                n_jobs=-1,
            )

            model.fit(X)

            # Get anomaly scores for training data
            scores = model.score_samples(X)
            mlflow.log_metric("avg_anomaly_score", float(np.mean(scores)))
            mlflow.log_metric("min_anomaly_score", float(np.min(scores)))
            mlflow.log_metric("max_anomaly_score", float(np.max(scores)))

            # Log model with signature
            from mlflow.models import infer_signature

            signature = infer_signature(X, model.predict(X))

            model_name = f"model_od_{series_id}"

            # Log model to MLflow
            model_info = mlflow.sklearn.log_model(
                model,
                artifact_path="model",
                registered_model_name=model_name,
                signature=signature,
            )

            # Transition model version to Experiment stage
            client = mlflow.MlflowClient()
            client.transition_model_version_stage(
                name=model_name,
                version=model_info.registered_model_version,
                stage="Experiment",
                archive_existing_versions=True,
            )
            logger.info(
                f"Transitioned {model_name} version {model_info.registered_model_version} to Experiment"
            )

    async def publish_completion(
        self,
        job_id: str,
        series_id: str,
        status: str,
        error: str | None = None,
    ) -> None:
        """Publish job completion event."""
        if not self.channel:
            logger.error("Cannot publish completion: not connected to RabbitMQ")
            return

        completion_data = {
            "job_id": job_id,
            "series_id": series_id,
            "status": status,
            "completed_at": datetime.now(UTC).isoformat(),
            "error": error,
        }

        routing_key = f"training.completed.{status}"

        await self.channel.basic_publish(
            body=json.dumps(completion_data).encode(),
            exchange=self.settings.rabbitmq_exchange,
            routing_key=routing_key,
            properties=aiormq.spec.Basic.Properties(
                delivery_mode=2,  # persistent
                content_type="application/json",
            ),
        )

        logger.info(f"Published completion event for job {job_id}: {status}")

    async def start(self) -> None:
        """Start consuming jobs."""
        await self.connect()

        logger.info("Worker started, waiting for jobs...")

        if self.channel is None:
            raise RuntimeError("Channel not initialized")

        # Start consuming
        await self.channel.basic_consume(
            queue=self.settings.training_queue,
            consumer_callback=self.process_job,
        )

        # Keep running
        await asyncio.Future()

    async def stop(self) -> None:
        """Stop worker gracefully."""
        logger.info("Stopping worker...")
        await self.disconnect()


async def main() -> None:
    """Main entry point."""
    worker = TrainingWorker()

    try:
        await worker.start()
    except KeyboardInterrupt:
        logger.info("Received shutdown signal")
    finally:
        await worker.stop()


if __name__ == "__main__":
    asyncio.run(main())
