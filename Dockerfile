FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY webapp ./webapp

# Каталоги под БД (SQLite) и аудио монтируются volume'ами из docker-compose.
RUN mkdir -p /app/data /app/audio

CMD ["python", "-m", "app.main"]
