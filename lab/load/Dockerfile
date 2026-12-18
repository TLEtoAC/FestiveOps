# Observability | Single-process Locust task, built from the lab/load context
FROM python:3.12.12-slim
WORKDIR /app
RUN pip install --no-cache-dir locust==2.32.0 boto3==1.45.3
COPY driver.py metrics.py lab/load/
USER 65534:65534
ENTRYPOINT ["python", "-u", "-m", "lab.load.driver"]
