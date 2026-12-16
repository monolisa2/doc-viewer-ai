-- 0004_ocr: 스캔 쪽을 OCR(글자 인식)로 읽은 쪽 수. 0 이면 OCR 을 쓰지 않은 문서.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS ocr_pages integer NOT NULL DEFAULT 0;
