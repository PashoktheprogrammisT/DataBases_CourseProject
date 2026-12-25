FROM node:22-alpine AS assets
WORKDIR /ui
RUN npm install --ignore-scripts --no-audit --no-fund bootstrap@5.3.3

FROM python:3.12-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY scripts scripts
COPY sql sql
COPY examples examples
COPY --from=assets /ui/node_modules/bootstrap/dist/css/bootstrap.min.css app/static/bootstrap.min.css
COPY --from=assets /ui/node_modules/bootstrap/LICENSE app/static/bootstrap.LICENSE
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5000"]

FROM runtime AS checks
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY pyproject.toml Dockerfile compose.yaml ./
COPY tests tests
CMD ["python", "-m", "scripts.verify"]
