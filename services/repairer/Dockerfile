FROM python:3.15.0-slim

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
RUN pip install --no-cache-dir pydantic==2.14.4 PyYAML==6.0.5 numpy==2.5.5 kafka-python-ng==2.2.3 "psycopg[binary]==3.3.11" cryptography==51.0.1 pqcrypto==1.0.0
COPY palamedes ./palamedes
COPY config ./config
COPY services/common ./services/common
COPY services/repairer ./services/repairer
# The private seal key and the public one live in separate volumes, so others can read only the second.
RUN mkdir -p logs seal-private seal-public && chown 10001 logs seal-private seal-public && chmod 700 seal-private

USER 10001
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import palamedes; print('ok')"
CMD ["python", "-m", "services.repairer.main"]
