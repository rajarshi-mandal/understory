FROM maven:3.9-eclipse-temurin-21 AS planner
WORKDIR /src
COPY services/planner/pom.xml .
RUN mvn -q -B dependency:go-offline
COPY services/planner/src ./src
RUN mvn -q -B package && cp target/planner.jar /planner.jar

FROM python:3.13-slim AS python
RUN apt-get update && apt-get install -y --no-install-recommends build-essential clang cmake zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /venv
COPY requirements.txt /tmp/requirements.txt
RUN /venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt
COPY core/sim /src/core/sim
RUN CC=clang CXX=clang++ /venv/bin/pip install --no-cache-dir /src/core/sim

FROM python:3.13-slim
COPY --from=eclipse-temurin:21-jre /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk \
    PATH="/venv/bin:/opt/java/openjdk/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    UNDERSTORY_DATA_DIR=/app/data \
    UNDERSTORY_API_DIR=/runtime \
    PLANNER_URL=http://127.0.0.1:8090 \
    PORT=8080
COPY --from=python /venv /venv
COPY --from=planner /planner.jar /app/planner.jar
COPY services/api /app/services/api
COPY data /app/data
COPY start.sh /app/start.sh
WORKDIR /app/services/api
EXPOSE 8080
CMD ["/app/start.sh"]
