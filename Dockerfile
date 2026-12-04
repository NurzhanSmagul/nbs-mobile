# NBS PREMIUM Mobile: сервер телефонной версии (те же движки, что в программе для ПК)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 NBS_DATA=/data PORT=8080
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY mobile/requirements.txt /app/mobile/requirements.txt
RUN pip install --no-cache-dir -r mobile/requirements.txt && python -m playwright install --with-deps chromium
COPY . /app
RUN mkdir -p /data
EXPOSE 8080
CMD ["python", "mobile/server.py"]
