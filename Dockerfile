FROM python:3.12.12-slim@sha256:f3fa41d74a768c2fce8016b98c191ae8c1bacd8f1152870a3f9f87d350920b7c
WORKDIR /app
COPY requirements-server.txt .
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-server.txt
COPY tracker/ tracker/
ENV PYTHONDONTWRITEBYTECODE=1 TRACKER_HOME=/data/workspace
USER 65532:65532
EXPOSE 8743
CMD ["gunicorn","--bind","0.0.0.0:8743","--workers","2","--preload","--timeout","30","tracker.web:make_app()"]
