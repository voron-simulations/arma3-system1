#!/usr/bin/env bash
# Runs the fine-tuning harness in Docker: docs/guides/fine-tuning.md.
# Usage: tools/finetune/run.sh build|test|generate|eval|compare|train|bench|serve [args]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LAYA_IMAGE="${LAYA_IMAGE:-ghcr.io/darkwanderer/laya:latest}"
IMAGE="${FINETUNE_IMAGE:-system1-finetune:latest}"

harness() {
    mkdir -p "$ROOT/target/finetune"
    # The host uid keeps files in target/ the user's; HOME and the caches point at the container's own /tmp
    # because that uid has no home in the image.
    docker run --rm --gpus all \
        --user "$(id -u):$(id -g)" \
        --tmpfs /tmp:rw,nosuid,nodev,size=4g \
        -e HOME=/tmp/home -e XDG_CACHE_HOME=/tmp/cache -e TRITON_CACHE_DIR=/tmp/triton \
        -e COVERAGE_FILE=/repo/target/finetune/.coverage \
        -v "$ROOT:/repo" -w /repo \
        "$@"
}

cmd="${1:-}"
[ $# -gt 0 ] && shift
case "$cmd" in
    build)
        docker build --build-arg "LAYA_IMAGE=$LAYA_IMAGE" -t "$IMAGE" "$ROOT/tools/finetune"
        ;;
    test)
        harness --entrypoint python "$IMAGE" -m pytest -c tools/finetune/pyproject.toml \
            --cov=finetune --cov=sqf_mirror --cov-config=tools/finetune/pyproject.toml --cov-report=term-missing \
            --cov-report=html:target/finetune/coverage "$@" tools/finetune/tests
        ;;
    generate|eval|compare|train|bench)
        harness "$IMAGE" "$cmd" "$@"
        ;;
    serve)
        checkpoint="$(cd "${1:?usage: run.sh serve <checkpoint dir>}" && pwd)"
        # Same hardening as the Laya container in docs/guides/development.md; the checkpoint replaces the shipped one.
        docker run -d --rm --name laya --gpus all --read-only --tmpfs /tmp:rw,nosuid,nodev,size=1g \
            --cap-drop=ALL --security-opt=no-new-privileges -p 127.0.0.1:8000:8000 \
            -v "$checkpoint:/opt/model:ro" "$LAYA_IMAGE"
        ;;
    *)
        echo "usage: $0 build|test|generate|eval|compare|train|bench|serve [args]" >&2
        exit 2
        ;;
esac
