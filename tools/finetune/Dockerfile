# Fine-tuning and evaluation harness for the Laya decision model: docs/guides/fine-tuning.md.
# Built on the Laya image so that training, evaluation and serving all use the same laya, torch and transformers.
ARG LAYA_IMAGE=ghcr.io/darkwanderer/laya:latest
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.15
FROM ${UV_IMAGE} AS uv
FROM ${LAYA_IMAGE}

USER root
# The base image already ships pytest; coverage reporting is the only missing test dependency. Installed into the
# image's system Python, next to laya, because the harness must run against exactly the packages Laya serves with.
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    uv pip install --system --no-cache pytest-cov==7.1.0 coverage==7.18.0
# The runner overrides this with the host uid so files written to the mounted repo stay the user's.
USER 10001

WORKDIR /repo
ENV PYTHONPATH=/repo/tools
ENTRYPOINT ["python", "-m", "finetune"]
