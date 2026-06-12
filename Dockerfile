# serverchi control plane. Needs the host Docker socket mounted to build
# and run user app containers.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/serverchi

COPY pyproject.toml README.md ./
COPY serverchi ./serverchi
RUN pip install --no-cache-dir ".[postgres]"

EXPOSE 8585

CMD ["uvicorn", "serverchi.api.main:app", "--host", "0.0.0.0", "--port", "8585"]
