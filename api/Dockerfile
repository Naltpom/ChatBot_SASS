FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    poppler-utils \
    ffmpeg \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Migrations Alembic : exécutées au démarrage (lifespan -> alembic upgrade head)
COPY alembic.ini ./
COPY alembic/ ./alembic/

# Base de géolocalisation DB-IP IP to City Lite (CC BY 4.0) du mois GEOIP_MONTH (AAAA-MM, posé par deploy.sh) :
# téléchargée seulement si l'argument est posé, avant src/ pour rester en cache jusqu'au mois suivant. Sans base ou
# en échec, l'image se construit quand même et les inscriptions sont relevées sans pays ni ville.
ARG GEOIP_MONTH=
COPY scripts/geoip_download.py ./scripts/geoip_download.py
RUN if [ -n "$GEOIP_MONTH" ]; then python scripts/geoip_download.py "$GEOIP_MONTH" /app/geoip/dbip-city-lite.mmdb; fi
ENV GEOIP_CITY_DB=/app/geoip/dbip-city-lite.mmdb

COPY src/ ./src/
# scripts/ : seed du catalogue de facturation (lancé manuellement au go-live).
COPY scripts/ ./scripts/

# Version déployée (tag git, calculé par deploy.sh) : GET /api/version, notée sur les avis. « dev » sinon.
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION

EXPOSE 8000

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
