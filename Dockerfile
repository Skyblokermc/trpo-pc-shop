FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py *.html *.yaml ./
COPY static/ ./static/
USER 10001
EXPOSE 8000
CMD ["gunicorn","--workers=1","--threads=6","--bind=0.0.0.0:8000","--access-logfile=-","server:create_app()"]
