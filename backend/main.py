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
from fastapi.staticfiles import StaticFiles  # noqa: E402

from roadrisk.config import PATHS, get_settings  # noqa: E402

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


@app.get("/api", include_in_schema=False)
def api_index() -> JSONResponse:
    """สารบัญ API (หน้าแรก / ถูกใช้เสิร์ฟเว็บแผนที่แทน)"""
    return JSONResponse(
        {
            "name": "RoadRisk API",
            "docs": "/docs",
            "web": "/",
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


# ---------------------------------------------------------------
# เสิร์ฟไฟล์เว็บจากพอร์ตเดียวกับ API
#
# ทำแบบนี้เพื่อให้ทุกอย่างอยู่ที่พอร์ตเดียว ไม่ต้องเปิดเซิร์ฟเวอร์แยกและ
# ไม่ต้องกังวลเรื่อง CORS เพราะเว็บกับ API กลายเป็น origin เดียวกัน
#
# ลำดับสำคัญมาก: ต้อง mount หลังจาก include_router ทั้งหมดแล้ว
# เพราะ Starlette จับคู่เส้นทางตามลำดับที่ลงทะเบียน ถ้า mount "/" ก่อน
# มันจะกลืนทุก path จนเรียก /health หรือ /risk/* ไม่ได้เลย
# ---------------------------------------------------------------

# กราฟ SHAP และกราฟปรับเทียบที่สร้างตอนเทรน ให้หน้าเว็บดึงไปแสดงได้
if PATHS["plots"].exists():
    app.mount("/plots", StaticFiles(directory=str(PATHS["plots"])), name="plots")

FRONTEND_DIR = ROOT / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="web")
else:
    print(f"ไม่พบโฟลเดอร์เว็บที่ {FRONTEND_DIR} — จะเสิร์ฟเฉพาะ API")
