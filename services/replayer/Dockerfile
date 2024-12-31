FROM python:3.15.0-slim

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
RUN pip install --no-cache-dir pydantic==2.14.4 PyYAML==6.0.5 pandas==3.1.2 pyarrow==27.0.0 kafka-python-ng==2.2.3
COPY pyproject.toml .
COPY palamedes ./palamedes
COPY services/common ./services/common
COPY services/replayer ./services/replayer
RUN mkdir -p logs && chown 10001 logs

USER 10001
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import palamedes; print('ok')"
CMD ["python", "-m", "services.replayer.main"]
