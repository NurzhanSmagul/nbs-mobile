# NBS PREMIUM Mobile: сервер телефонной версии (те же движки, что в программе для ПК)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 NBS_DATA=/data PORT=8080
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY mobile/requirements.txt /app/mobile/requirements.txt
RUN pip install --no-cache-dir -r mobile/requirements.txt && python -m playwright install --with-deps chromium
COPY . /app
# FFmpeg с ограничением потоков (иначе на хостинге он берёт все ядра физической машины и съедает память)
RUN sed -i 's/\r$//' mobile/ffmpeg && install -m 755 mobile/ffmpeg /usr/local/bin/ffmpeg && ffmpeg -version | head -1
# большие папки лежат в репозитории архивами (сайт GitHub принимает до 100 файлов за раз и рассыпает папки) — распаковываем при сборке
RUN set -e; \
    for z in games3d.zip toon_previews.zip lib3d_previews.zip; do \
      if [ -f "$z" ]; then python -m zipfile -e "$z" . && rm "$z"; fi; \
    done; \
    if [ -f games3d/assets/flags.zip ]; then python -m zipfile -e games3d/assets/flags.zip games3d/assets/ && rm games3d/assets/flags.zip; fi; \
    test -f games3d/run_job.py && test -d games3d/assets/flags && test -f mobile/server.py; \
    echo "flags: $(ls games3d/assets/flags | wc -l), toon_previews: $(ls toon_previews | wc -l)"; \
    mkdir -p /data
EXPOSE 8080
CMD ["python", "mobile/server.py"]
