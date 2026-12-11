FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements*.txt ./
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
RUN pip install -r requirements-dev.txt && groupadd -g 10001 grp && useradd -u 10001 -g grp -m grp && mkdir -p /data/originals && chown -R grp:grp /data
COPY app app
COPY alembic alembic
COPY alembic.ini .
COPY tests tests
RUN chmod -R a+rX app alembic tests && chmod a+r alembic.ini
USER grp
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
