FROM flink:1.20.1-scala_2.12-java17

RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/palamedes
COPY palamedes ./palamedes
COPY streaming ./streaming
RUN pip3 install --no-cache-dir apache-flink==1.20.1 numpy xgboost
USER flink
