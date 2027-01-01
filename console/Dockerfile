FROM python:3.15.0-slim

RUN useradd --create-home --uid 10001 palamedes
WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.168.5 uvicorn==0.58.0 Jinja2==3.1.6 pydantic==2.14.4 PyYAML==6.0.5 numpy==2.5.5 scikit-learn==1.10.0 xgboost==3.5.0 python-multipart==0.0.37 "psycopg[binary]==3.3.11" cryptography==51.0.1 pqcrypto==1.0.0
COPY palamedes ./palamedes
COPY console ./console
COPY assets ./assets
COPY injector ./injector
COPY evaluation ./evaluation
COPY services ./services
COPY adapters ./adapters
COPY config ./config
COPY --chown=10001 packs ./packs
RUN mkdir -p logs && chown 10001 logs

USER 10001
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')"
CMD ["uvicorn", "console.app:app", "--host", "0.0.0.0", "--port", "8080"]
