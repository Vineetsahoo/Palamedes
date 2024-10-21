FROM python:3.15.0-slim

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
COPY palamedes ./palamedes
COPY console ./console
COPY assets ./assets
COPY injector ./injector
COPY evaluation ./evaluation
COPY services ./services
COPY adapters ./adapters
COPY config ./config
COPY --chown=10001 packs ./packs
RUN pip install --no-cache-dir fastapi uvicorn jinja2 pydantic pyyaml numpy scikit-learn xgboost python-multipart "psycopg[binary]"

USER 10001
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')"
CMD ["uvicorn", "console.app:app", "--host", "0.0.0.0", "--port", "8080"]
