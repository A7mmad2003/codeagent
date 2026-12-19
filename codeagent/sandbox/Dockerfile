# Minimal image used to run generated code. Built automatically on first use.
FROM python:3.12-slim
RUN pip install --no-cache-dir "pytest>=8,<10" "pytest-timeout>=2.3" \
    && useradd --uid 1000 --create-home sandbox
WORKDIR /work
USER 1000:1000
