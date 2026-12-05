FROM python:3.12.12-slim@sha256:f3fa41d74a768c2fce8016b98c191ae8c1bacd8f1152870a3f9f87d350920b7c
WORKDIR /app
COPY requirements-server.txt .
ADD https://files.pythonhosted.org/packages/f7/46/19ce73424bc4bcac3f0c104950fa776abdfa4515f25104916a62b63b672a/gunicorn-27.0.1-py3-none-any.whl /tmp/wheels/gunicorn-27.0.1-py3-none-any.whl
RUN python -m pip install --no-index --find-links=/tmp/wheels --no-cache-dir --require-hashes -r requirements-server.txt
COPY tracker/ tracker/
ENV PYTHONDONTWRITEBYTECODE=1 TRACKER_HOME=/data/workspace
USER 65532:65532
RUN python -c "import os; from gunicorn.app.wsgiapp import WSGIApplication; from tracker.web import STATIC; assert os.geteuid() == 65532; (STATIC / 'index.html').read_bytes()"
EXPOSE 8743
CMD ["gunicorn","--bind","0.0.0.0:8743","--no-control-socket","--workers","2","--preload","--timeout","30","tracker.web:make_app()"]
