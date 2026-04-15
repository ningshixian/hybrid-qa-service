#!/usr/bin/env bash
set -euo pipefail
python -m hybrid_qa_service.workers.etl_worker
