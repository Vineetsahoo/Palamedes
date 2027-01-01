FROM python:3.15.0-slim AS base

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
RUN pip install --no-cache-dir pydantic==2.14.4 PyYAML==6.0.5 numpy==2.5.5 xgboost==3.5.0 kafka-python-ng==2.2.3 cryptography==51.0.1 pqcrypto==1.0.0
COPY palamedes ./palamedes

# models/ is git-ignored, so train the deterministic seeded model here instead of copying it.
FROM base AS trainer
COPY injector ./injector
COPY evaluation ./evaluation
RUN python -m evaluation.train --model-dir /app/models

FROM base
COPY config ./config
COPY services/common ./services/common
COPY services/scorer ./services/scorer
COPY --from=trainer /app/models ./models
RUN mkdir -p logs && chown 10001 logs

USER 10001
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import palamedes; print('ok')"
CMD ["python", "-m", "services.scorer.main"]
