# Training Worker

![CI](https://github.com/maikereis/training-worker/actions/workflows/ci-cd.yaml/badge.svg)
![Coverage](https://raw.githubusercontent.com/maikereis/training-worker/gh-pages/coverage.svg)
[![Python](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
![Issues](https://img.shields.io/github/issues/maikereis/training-worker)

Asynchronous worker service that consumes training jobs from RabbitMQ, trains IsolationForest models, and registers them in MLflow.

---

## Overview

The training worker is part of an asynchronous ML training pipeline:

```
Training API → RabbitMQ → Training Workers → MLflow
```


---

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                   Training Worker                        │
│                                                          │
│  ┌────────────────────────────────────────────────────┐  │
│  │         RabbitMQ Consumer                          │  │
│  │  • Queue: training-jobs                            │  │
│  │  • Routing: training.job.#                         │  │
│  │  • QoS: prefetch_count=1                           │  │
│  └──────────────────────────┬─────────────────────────┘  │
│                             │                            │
│  ┌──────────────────────────▼─────────────────────────┐  │
│  │         Job Processor                              │  │
│  │  • Parse message                                   │  │
│  │  • Validate data                                   │  │
│  │  • Train model                                     │  │
│  └──────────────────────────┬─────────────────────────┘  │
│                             │                            │
│                   ┌─────────┴─────────┐                  │
│                   │                   │                  │
│            ┌──────▼──────┐    ┌──────▼──────┐            │
│            │   MLflow    │    │  RabbitMQ   │            │
│            │  Register   │    │  Publish    │            │
│            │   Model     │    │ Completion  │            │
│            └─────────────┘    └─────────────┘            │
└──────────────────────────────────────────────────────────┘
```

---

## Job Processing Flow

1. **Consume** message from `training-jobs` queue
2. **Parse** job data (series_id, timestamps, values)
3. **Prepare** data as numpy array
4. **Train** IsolationForest model
5. **Log** to MLflow:
   - Parameters (contamination, n_estimators, etc.)
   - Metrics (anomaly scores, data statistics)
   - Model artifact with signature
6. **Register** model as `model_od_{series_id}`
7. **Transition** to Experiment stage
8. **Publish** completion event to `training-events` exchange
9. **Acknowledge** message

---

## Project Structure

```
training-worker/
├── src/
│   └──worker/
│      ├── __init__.py
│      ├── config.py
│      └── main.py
├── tests/
│   ├── conftest.py
│   └── test_worker.py
├── Dockerfile
├── Makefile
└── pyproject.toml
```

---

## Configuration

All settings via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `RABBITMQ_URI` | `amqp://training:...@rabbitmq:5672/ml-training` | RabbitMQ connection |
| `RABBITMQ_EXCHANGE` | `training-events` | Exchange name |
| `TRAINING_QUEUE` | `training-jobs` | Queue to consume from |
| `MLFLOW_TRACKING_URI` | `http://mlflow-server:5000` | MLflow server URL |
| `MLFLOW_EXPERIMENT_NAME` | `anomaly-detection-training` | Experiment name |
| `CONTAMINATION` | `0.1` | Expected outlier proportion |
| `N_ESTIMATORS` | `100` | Number of trees |
| `MAX_SAMPLES` | `auto` | Samples per tree |
| `RANDOM_STATE` | `42` | Random seed |

---

## Getting Started

### Installation

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh

cd training-worker
uv sync
```

### Run Locally

```bash
# Start dependencies
make rabbitmq-up
make mlflow-ui  # In another terminal

# Run worker
make run-local
```

### Run with Docker

```bash
make build
make run-docker
```

---

## Message Format

**Input (from training-jobs queue):**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "series_id": "sensor_001",
  "timestamps": [1704067200, 1704070800, 1704074400],
  "values": [23.5, 24.1, 23.8],
  "created_at": "2024-12-11T10:30:00Z"
}
```

**Output (to training-events exchange):**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "series_id": "sensor_001",
  "status": "success",
  "completed_at": "2024-12-11T10:35:23Z",
  "error": null
}
```

Routing keys:
- `training.completed.success`
- `training.completed.failed`

---

## MLflow Integration

### Model Registry

Models are registered with naming pattern: `model_od_{series_id}`

**Example:**
- Series ID: `sensor_001`
- Model name: `model_od_sensor_001`
- Versions: 1, 2, 3, ...
- Stage: Production (latest)

### Logged Artifacts

Each training run logs:

**Parameters:**
- series_id
- job_id
- n_samples
- contamination
- n_estimators
- max_samples
- random_state

**Metrics:**
- data_mean, data_std, data_min, data_max
- avg_anomaly_score
- min_anomaly_score, max_anomaly_score

**Artifacts:**
- Trained sklearn model with signature

---

## Deployment

### Kubernetes

```bash
# Apply manifests
kubectl apply -f k8s/

# Check status
kubectl get pods -n ml-dev -l app=training-worker

# View logs
kubectl logs -n ml-dev -l app=training-worker -f

# Scale workers
kubectl scale deployment training-worker -n ml-dev --replicas=5
```

### Horizontal Scaling

Workers can be scaled horizontally. RabbitMQ distributes jobs using round-robin:

```bash
# Scale to 10 workers
kubectl scale deployment training-worker --replicas=10
```

With `prefetch_count=1`, each worker processes one job at a time, ensuring fair distribution.

---

## Monitoring

### Key Metrics

- Jobs processed per minute
- Training duration
- MLflow registration success rate
- RabbitMQ queue depth
- Worker CPU/memory usage

### Logging

Workers log:
- Job received: `Processing job {job_id} for series {series_id}`
- Training started: `Training IsolationForest for series {series_id}`
- Model registered: `Transitioned {model_name} version {version} to Production`
- Job completed: `Job {job_id} completed successfully`
- Errors: Full stack trace

---

## Error Handling

### Retry Mechanism

- Failed jobs are **not** automatically retried by worker
- RabbitMQ can be configured with DLX (Dead Letter Exchange)
- Completion events published even on failure

### Graceful Shutdown

- Workers finish processing current job before shutdown
- `terminationGracePeriodSeconds: 30` in K8s
- RabbitMQ automatically requeues unacknowledged messages

---

## Development

### Running Tests

```bash
make test
make test-cov  # with coverage
```

### Linting

```bash
make lint
make format
make type-check
```

---

## Troubleshooting

### Worker not consuming jobs

**Check:**
1. RabbitMQ connection: `kubectl logs -n ml-dev -l app=training-worker`
2. Queue bindings in RabbitMQ Management UI
3. Message routing keys match

### MLflow registration fails

**Check:**
1. MLflow server reachable
2. MinIO/S3 credentials correct
3. Network connectivity

### Jobs stuck in queue

**Check:**
1. Worker pod status
2. Worker resource limits (CPU/memory)
3. Training duration vs timeout settings

---

## License

MIT