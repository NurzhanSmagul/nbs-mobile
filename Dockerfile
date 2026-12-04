# NBS PREMIUM Mobile: сервер телефонной версии (те же движки, что в программе для ПК)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 NBS_DATA=/data PORT=8080
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY mobile/requirements.txt /app/mobile/requirements.txt
RUN pip install --no-cache-dir -r mobile/requirements.txt && python -m playwright install --with-deps chromium
COPY . /app
# большие папки лежат в репозитории архивами (GitHub через сайт принимает до 100 файлов за раз) — распаковываем при сборке
RUN set -e; \
    if [ -f games3d/assets/flags.zip ]; then python -m zipfile -e games3d/assets/flags.zip games3d/assets/ && rm games3d/assets/flags.zip; fi; \
    if [ -f toon_previews.zip ]; then python -m zipfile -e toon_previews.zip . && rm toon_previews.zip; fi; \
    if [ -f lib3d_previews.zip ]; then python -m zipfile -e lib3d_previews.zip . && rm lib3d_previews.zip; fi; \
    ls games3d/assets/flags | wc -l; mkdir -p /data
EXPOSE 8080
CMD ["python", "mobile/server.py"]
