FROM python:3.15.0-slim

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
COPY palamedes ./palamedes
COPY config ./config
COPY models ./models
COPY services/common ./services/common
COPY services/scorer ./services/scorer
RUN pip install --no-cache-dir pydantic pyyaml numpy xgboost kafka-python-ng

USER 10001
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import palamedes; print('ok')"
CMD ["python", "-m", "services.scorer.main"]
