FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 ffmpeg && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
# basic-pitch sans ses dépendances : elles tireraient TensorFlow, alors que son modèle ONNX tourne avec onnxruntime.
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps basic-pitch==0.4.0 && homr --init
COPY server.py audio.py ./

EXPOSE 8000
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
