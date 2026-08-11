"""ทรัพยากรที่ใช้ร่วมกันทั้ง API

โมเดลถูกโหลดครั้งเดียวตอนเซิร์ฟเวอร์เริ่มทำงาน แล้วทุก request ใช้ตัวเดิม
ถ้าโหลดใหม่ทุกครั้งจะช้ามาก (หลายวินาทีต่อ request)
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

# ให้หาแพ็กเกจใน src/ เจอ โดยไม่ต้องติดตั้งโปรเจกต์
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from fastapi import HTTPException  # noqa: E402

from roadrisk.config import get_settings  # noqa: E402
from roadrisk.serving import RiskService  # noqa: E402


class AppState:
    """เก็บสถานะของเซิร์ฟเวอร์ไว้ที่เดียว"""

    def __init__(self) -> None:
        self.service: Optional[RiskService] = None
        self.load_error: Optional[str] = None

    def startup(self) -> None:
        """พยายามโหลดโมเดล ถ้าไม่สำเร็จให้จำข้อความผิดพลาดไว้

        จงใจไม่ให้เซิร์ฟเวอร์ล้มทั้งตัวเมื่อยังไม่ได้เทรนโมเดล เพราะ /health
        ควรตอบได้เสมอเพื่อบอกผู้ใช้ว่าต้องทำอะไรต่อ
        """
        try:
            self.service = RiskService.load(get_settings())
            self.load_error = None
        except Exception as exc:
            self.service = None
            self.load_error = f"{type(exc).__name__}: {exc}"

    def require_service(self) -> RiskService:
        if self.service is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    "ยังไม่ได้โหลดโมเดล — ให้รัน `make train` ก่อนแล้วเปิดเซิร์ฟเวอร์ใหม่"
                    + (f" (สาเหตุ: {self.load_error})" if self.load_error else "")
                ),
            )
        return self.service


state = AppState()


def get_service() -> RiskService:
    """ใช้เป็น dependency ของ FastAPI"""
    return state.require_service()


def parse_when(value: Optional[str]) -> datetime:
    """แปลงข้อความเวลาแบบ ISO เป็น datetime ไม่ส่งมาก็ใช้เวลาปัจจุบัน"""
    if not value:
        return datetime.now()
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"รูปแบบเวลาไม่ถูกต้อง: {value} — ต้องเป็น ISO เช่น 2026-08-11T18:30",
        )


def parse_bbox(value: Optional[str]) -> Optional[list]:
    """แปลงข้อความ 'lon_min,lat_min,lon_max,lat_max' เป็นลิสต์ตัวเลข"""
    if not value:
        return None
    parts = value.split(",")
    if len(parts) != 4:
        raise HTTPException(
            status_code=400,
            detail="bbox ต้องมี 4 ค่าคั่นด้วยจุลภาค: lon_min,lat_min,lon_max,lat_max",
        )
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise HTTPException(status_code=400, detail="bbox ต้องเป็นตัวเลขทั้งสี่ค่า")

    if nums[0] > nums[2] or nums[1] > nums[3]:
        raise HTTPException(status_code=400, detail="bbox ผิดลำดับ: ค่าต่ำสุดต้องมาก่อนค่าสูงสุด")
    return nums


def collect_weather(
    rain_mm: Optional[float],
    visibility_m: Optional[float],
    temperature_c: Optional[float],
    wind_kmh: Optional[float] = None,
    rain_3h_mm: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """รวมพารามิเตอร์อากาศที่ส่งเข้ามาเป็น dict เดียว ไม่ส่งมาเลยคืน None"""
    values = {
        "rain_mm": rain_mm,
        "rain_3h_mm": rain_3h_mm,
        "visibility_m": visibility_m,
        "temperature_c": temperature_c,
        "wind_kmh": wind_kmh,
    }
    filtered = {k: v for k, v in values.items() if v is not None}
    return filtered or None
