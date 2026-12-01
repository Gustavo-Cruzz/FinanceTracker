FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home carteira && mkdir -p /app/data/cvm /app/data/backups /app/keys && chown -R carteira:carteira /app
USER carteira
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
