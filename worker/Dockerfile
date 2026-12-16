# 빌드 컨텍스트: 저장소 루트. 하나의 이미지를 worker / converter / embed 세 서비스가 함께 쓴다.
FROM node:22-bookworm-slim AS node

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/models
# LibreOffice(문서 변환), 한글 글꼴, 스캔 쪽 OCR(tesseract + 한국어 학습 데이터). 매크로는 converter 가 사용자 프로필에서 끈다.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libreoffice-writer-nogui libreoffice-calc-nogui \
      fonts-nanum fonts-noto-cjk tesseract-ocr tesseract-ocr-kor \
 && rm -rf /var/lib/apt/lists/*
# rhwp(@rhwp/core, WASM)를 돌릴 Node.js
COPY --from=node /usr/local/bin/node /usr/local/bin/node

WORKDIR /app
COPY worker/requirements.txt ./
RUN pip install -r requirements.txt
COPY worker/hwp/package.json worker/hwp/package-lock.json ./hwp/
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN cd hwp && node /usr/local/lib/node_modules/npm/bin/npm-cli.js ci --no-audit --no-fund \
 && rm -rf /usr/local/lib/node_modules/npm /root/.npm

# 로컬 임베딩 모델을 빌드 때 내려받아 둔다(실행 중에는 외부 네트워크가 필요 없다).
ARG EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
ENV EMBEDDING_MODEL=${EMBEDDING_MODEL}
RUN python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['EMBEDDING_MODEL'], cache_dir='/models')"

COPY worker/app ./app
COPY worker/hwp/extract.mjs worker/hwp/convert.mjs ./hwp/
RUN useradd --create-home --uid 10001 app && mkdir -p /data/files /data/jobs && chown -R app /data
USER app
CMD ["python", "-m", "app.main"]
