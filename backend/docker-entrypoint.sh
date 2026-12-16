#!/bin/sh
# Migrate, run the pipeline (generates the synthetic data once; files already loaded are skipped), serve.
set -eu
opsdash migrate
opsdash run
exec uvicorn opsdash.api:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers
