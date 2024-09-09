FROM python:3.15.0-slim

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
COPY pyproject.toml .
COPY palamedes ./palamedes
COPY services/common ./services/common
COPY services/replayer ./services/replayer
RUN pip install --no-cache-dir pydantic pyyaml pandas pyarrow kafka-python-ng

USER 10001
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import palamedes; print('ok')"
CMD ["python", "-m", "services.replayer.main"]
