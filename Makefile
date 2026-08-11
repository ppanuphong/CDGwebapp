# คำสั่งลัดสำหรับรันระบบทั้งหมด — พิมพ์ `make` เฉย ๆ เพื่อดูรายการ
.PHONY: help setup ingest ingest-real train api dash web test lint clean

PY := .venv/bin/python
PIP := .venv/bin/pip

help:
	@echo ""
	@echo "  make setup       สร้าง virtualenv และติดตั้งไลบรารีทั้งหมด (ต้องมี Python 3.12)"
	@echo "  make ingest      เตรียมข้อมูลด้วยชุดจำลอง (เร็ว ไม่ต้องต่อเน็ต)"
	@echo "  make ingest-real ดึงข้อมูลจริง: data.go.th + Open-Meteo + OSM"
	@echo "  make train       เทรนโมเดลและสร้างกราฟ SHAP"
	@echo "  make api         เปิด FastAPI ที่ http://127.0.0.1:8000/docs"
	@echo "  make dash        เปิด Streamlit dashboard"
	@echo "  make web         เปิดเว็บแผนที่ 3 มิติที่ http://127.0.0.1:8123"
	@echo "  make test        รันชุดทดสอบ"
	@echo "  make clean       ลบไฟล์ที่สร้างขึ้นระหว่างทาง"
	@echo ""

setup:
	python3.12 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo "ติดตั้งเสร็จแล้ว — ขั้นต่อไป: make ingest && make train"

ingest:
	$(PY) scripts/run_ingest.py --mock

ingest-real:
	$(PY) scripts/run_ingest.py --real

train:
	$(PY) scripts/run_train.py

api:
	.venv/bin/uvicorn backend.main:app --reload --port 8000

dash:
	.venv/bin/streamlit run dashboard/app.py

web:
	$(PY) scripts/serve_frontend.py

test:
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check src backend dashboard scripts tests

clean:
	rm -rf data/interim/* data/processed/* models/*.pkl models/plots/* .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
