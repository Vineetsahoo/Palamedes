FROM python:3.15.0-slim

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
COPY palamedes ./palamedes
COPY adapters ./adapters
COPY config ./config
COPY services/common ./services/common
COPY services/fixbot ./services/fixbot
RUN pip install --no-cache-dir pydantic pyyaml kafka-python-ng "psycopg[binary]"

USER 10001
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import palamedes; print('ok')"
CMD ["python", "-m", "services.fixbot.main"]
