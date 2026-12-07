FROM python:3.12-slim
WORKDIR /work
COPY backend/worker.py /lesson/worker.py
USER 65534:65534
ENTRYPOINT ["python", "-I", "-X", "utf8", "/lesson/worker.py"]
