# Adapted from the workshop Dockerfile (see THIRD_PARTY.md).
FROM python:3.13.14-slim AS base
WORKDIR /opt/program
COPY ml/requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
ENV PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1

FROM base AS training
COPY ml/train.py ml/dataset.py ml/evaluate.py ./
ENV TRIAGE_DATA_PATH=/opt/ml/input/data/train/disputes.csv \
    TRIAGE_MODEL_DIR=/opt/ml/model
ENTRYPOINT ["python", "train.py"]

# The same training and evaluation code, packaged as a Lambda pipeline step.
FROM base AS pipeline-lambda
RUN python -m pip install --no-cache-dir awslambdaric==4.2.3 boto3==1.45.11
COPY ml/train.py ml/dataset.py ml/evaluate.py ml/lambda_step.py ./
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["lambda_step.handler"]

FROM base AS serving
COPY ml/serve.py .
EXPOSE 8080
ENTRYPOINT ["python", "serve.py"]
CMD ["serve"]
