FROM python:3.12-slim
WORKDIR /app
COPY . /app
# Database + uploaded photos live on the persistent disk mounted at /data
ENV HOST=0.0.0.0 NO_BROWSER=1 DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "server.py"]
