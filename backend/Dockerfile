FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends chromium && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini .
COPY datasets ./datasets
CMD ["sh", "-c", "alembic upgrade head && python -m app.checkpoints && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
