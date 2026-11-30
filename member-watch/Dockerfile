FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV DB_PATH=/data/watch.db PORT=8000
VOLUME /data
EXPOSE 8000
# One worker process on purpose: it also runs the morning scheduler. Threads handle concurrent staff.
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--timeout", "120", "--bind", "0.0.0.0:8000", "app:app"]
