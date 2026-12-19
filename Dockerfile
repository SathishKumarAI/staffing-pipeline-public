# The app and its daily read, in one image. compose.yaml runs it twice: `serve`
# for the UI and `schedule` for the daily read. See docs/DOCKER.md.
FROM python:3.12-slim

# pdftotext reads a PDF resume (resumefile.py); without it a PDF upload is a 400.
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
RUN pip install --no-cache-dir fastapi "uvicorn[standard]"
# Run from the source tree, not an installed wheel: api.py finds web/ beside src/.
COPY src ./src
COPY web ./web
# The starter firm list: an empty database loads it on first start (cli.starter_import).
COPY data ./data
COPY scripts/seed_volume.py ./scripts/
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1

# Not root. The data folder exists in the image with this owner, so a new named
# volume mounted on it starts with the same owner.
RUN useradd --create-home app && mkdir -p /home/app/.staffing-pipeline \
    && chown app /home/app/.staffing-pipeline
USER app
VOLUME /home/app/.staffing-pipeline

EXPOSE 8010
CMD ["python", "-m", "staffing", "serve", "--host", "0.0.0.0", "--port", "8010"]
