# InvestDashboard API (Flask + gunicorn). One worker: the scheduler lives in-process.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt "psycopg[binary]>=3.2,<3.3"
COPY . .
RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app /data
USER app
ENV FLASK_ENV=production DATA_DIR=/data HOST=0.0.0.0 PORT=5000
EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5000/api/health')" || exit 1
CMD ["gunicorn", "-w", "1", "--threads", "8", "-b", "0.0.0.0:5000", "--timeout", "120", "wsgi:application"]
