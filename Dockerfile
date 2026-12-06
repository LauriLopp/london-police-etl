FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Lähtekood ühendatakse arenduse ajal docker-compose kaudu (volume),
# kuid kopeerime selle ka pildi sisse, et pilt töötaks ka iseseisvalt.
COPY . .
