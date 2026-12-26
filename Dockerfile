# DataPilot - Streamlit demo image.
# Build:  docker build -t datapilot .
# Run:    docker run --env-file .env -p 8501:8501 datapilot
# The Groq key is passed at run time only; it is never copied into the image (.dockerignore excludes .env).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN python data/generate_data.py \
    && useradd --create-home appuser \
    && mkdir -p uploads \
    && chown -R appuser /app
USER appuser

EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "ui/app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
