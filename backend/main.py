"""FastAPI — เสิร์ฟคะแนนความเสี่ยงอุบัติเหตุ

เปิดเซิร์ฟเวอร์
    uvicorn backend.main:app --reload
แล้วเปิดเอกสาร API อัตโนมัติที่ http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

# ต้องใส่ path ก่อน import roadrisk เพราะโปรเจกต์ไม่ได้ติดตั้งเป็นแพ็กเกจ
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from roadrisk.config import get_settings  # noqa: E402

from .deps import state  # noqa: E402
from .routers import health, risk  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    """โหลดโมเดลตอนเซิร์ฟเวอร์เริ่มทำงาน — ครั้งเดียว ไม่ใช่ทุก request"""
    print("กำลังโหลดโมเดล ...")
    state.startup()
    if state.service is not None:
        print(
            f"พร้อมใช้งาน — โมเดล {state.service.bundle.algorithm} "
            f"({len(state.service.points):,} จุดถนน)"
        )
    else:
        print(f"ยังไม่มีโมเดลให้ใช้งาน: {state.load_error}")
        print("ให้รัน `make train` แล้วเปิดเซิร์ฟเวอร์ใหม่")
    yield
    print("ปิดเซิร์ฟเวอร์")


settings = get_settings()

app = FastAPI(
    title="RoadRisk API",
    description=(
        "API ทำนายความเสี่ยงอุบัติเหตุทางถนนแบบพลวัต\n\n"
        "คะแนน 0-100 คำนวณจากสภาพอากาศ ลักษณะถนน ช่วงเวลา และเทศกาล "
        "พร้อมคำอธิบายด้วย SHAP ว่าปัจจัยใดทำให้เสี่ยง"
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# เปิดให้เว็บแผนที่และ dashboard ที่รันคนละพอร์ตเรียกได้
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get("api.cors_origins", ["*"]),
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(risk.router)


@app.get("/", include_in_schema=False)
def index() -> JSONResponse:
    """หน้าแรก บอกว่ามีอะไรให้เรียกบ้าง"""
    return JSONResponse(
        {
            "name": "RoadRisk API",
            "docs": "/docs",
            "endpoints": {
                "GET /health": "ตรวจสถานะระบบ",
                "GET /metrics": "ผลการวัดคุณภาพโมเดล",
                "GET /risk/points": "จุดเสี่ยงในกรอบแผนที่",
                "GET /risk/ahead": "จุดเสี่ยงข้างหน้าพร้อมระยะทางเป็นเมตร",
                "GET /risk/explain/{point_id}": "เหตุผลว่าทำไมจุดนั้นเสี่ยง",
                "GET /risk/grid": "คะแนนสรุปเป็นกริดสำหรับ heatmap",
            },
        }
    )
