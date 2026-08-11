"""รูปแบบข้อมูลที่ API รับและส่ง (pydantic)

การประกาศ schema ไว้ชัดเจนแบบนี้ทำให้ FastAPI สร้างหน้าเอกสารอัตโนมัติที่
/docs ได้ครบ และตรวจชนิดข้อมูลให้ก่อนเข้าโค้ดจริง
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(description="ok เมื่อระบบพร้อมใช้งาน")
    model_loaded: bool = Field(description="โหลดโมเดลสำเร็จหรือไม่")
    algorithm: Optional[str] = Field(default=None, description="อัลกอริทึมที่ใช้เทรน")
    trained_at: Optional[str] = Field(default=None, description="เวลาที่เทรนโมเดล")
    n_points: int = Field(default=0, description="จำนวนจุดถนนในระบบ")
    roc_auc: Optional[float] = Field(default=None, description="ค่า AUC จากชุดทดสอบ")


class RiskPoint(BaseModel):
    point_id: str
    lat: float
    lon: float
    road_name: str = ""
    province: str = ""
    score: float = Field(description="คะแนนความเสี่ยง 0-100")
    level: str = Field(description="รหัสระดับ: safe / watch / risky / danger")
    level_label: str = Field(description="ชื่อระดับภาษาไทย")
    color: str = Field(description="สีที่ใช้แสดงบนแผนที่")
    probability: float = Field(description="ความน่าจะเป็นที่ผ่านการปรับเทียบแล้ว")


class RiskPointsResponse(BaseModel):
    at: str = Field(description="เวลาที่ใช้คำนวณ")
    count: int
    weather: Dict[str, float] = Field(description="สภาพอากาศที่ใช้คำนวณ")
    points: List[RiskPoint]


class AheadPoint(BaseModel):
    point_id: str
    lat: float
    lon: float
    road_name: str = ""
    province: str = ""
    distance_m: float = Field(description="ระยะทางจากตำแหน่งปัจจุบัน หน่วยเมตร")
    bearing: float = Field(description="ทิศไปยังจุดนั้น 0-360 องศา")
    score: float
    level: str
    level_label: str
    color: str


class AheadResponse(BaseModel):
    at: str
    origin: Dict[str, float]
    heading: Optional[float] = None
    radius_m: float
    count: int
    points: List[AheadPoint]


class Factor(BaseModel):
    feature: str
    label: str = Field(description="ชื่อปัจจัยภาษาไทย")
    value: float
    value_text: str
    shap: float = Field(description="ค่า SHAP ดิบ (หน่วย log-odds)")
    score_impact: float = Field(description="ปัจจัยนี้ดันคะแนนขึ้นกี่คะแนน")


class ExplainResponse(BaseModel):
    point_id: str
    lat: float
    lon: float
    road_name: str = ""
    province: str = ""
    score: float
    level: str
    level_label: str
    color: str
    probability: float
    at: str
    day_context: str = Field(description="บริบทของวัน เช่น ช่วง 7 วันอันตราย")
    factors: List[Factor]
    summary: str = Field(description="สรุปเหตุผลเป็นภาษาไทยหนึ่งบรรทัด")


class GridCell(BaseModel):
    lat: float
    lon: float
    score: float
    count: int = Field(description="จำนวนจุดถนนในช่องนี้")


class GridResponse(BaseModel):
    at: str
    cell_deg: float
    count: int
    cells: List[GridCell]


class ErrorResponse(BaseModel):
    detail: str
    hint: Optional[str] = None


# ใช้ตอนส่งค่าอากาศเข้ามาทับ (dashboard ใช้เลื่อน slider)
class WeatherOverride(BaseModel):
    rain_mm: Optional[float] = Field(default=None, ge=0, le=200)
    rain_3h_mm: Optional[float] = Field(default=None, ge=0, le=500)
    temperature_c: Optional[float] = Field(default=None, ge=-10, le=60)
    visibility_m: Optional[float] = Field(default=None, ge=10, le=50000)
    wind_kmh: Optional[float] = Field(default=None, ge=0, le=200)

    def as_dict(self) -> Dict[str, Any]:
        return {k: v for k, v in self.model_dump().items() if v is not None}
