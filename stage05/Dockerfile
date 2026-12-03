FROM python:3.12-slim

WORKDIR /lesson
COPY worker.py /lesson/worker.py
WORKDIR /work
USER 65534:65534
ENTRYPOINT ["python", "-I", "/lesson/worker.py"]
