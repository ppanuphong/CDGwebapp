"""เส้นทาง API ที่เกี่ยวกับคะแนนความเสี่ยง"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

from roadrisk.serving import RiskService, resolve_weather

from ..deps import collect_weather, get_service, parse_bbox, parse_when
from ..schemas import (
    AheadResponse,
    ExplainResponse,
    GridResponse,
    RiskPointsResponse,
)

router = APIRouter(prefix="/risk", tags=["ความเสี่ยง"])


@router.get(
    "/points",
    response_model=RiskPointsResponse,
    summary="จุดเสี่ยงในกรอบแผนที่",
    description="ใช้ตอนผู้ใช้เลื่อนแผนที่ไปพื้นที่ใหม่ ส่ง bbox ของกรอบที่เห็นอยู่มา",
)
def risk_points(
    bbox: Optional[str] = Query(None, description="lon_min,lat_min,lon_max,lat_max"),
    at: Optional[str] = Query(None, description="เวลาที่ต้องการคำนวณ (ISO) ไม่ส่ง = ตอนนี้"),
    limit: int = Query(500, ge=1, le=5000, description="จำนวนจุดสูงสุดที่จะคืน"),
    min_score: float = Query(0, ge=0, le=100, description="กรองเอาเฉพาะจุดที่คะแนนถึงเกณฑ์"),
    rain_mm: Optional[float] = Query(None, description="ทับค่าปริมาณฝน (สำหรับจำลองสถานการณ์)"),
    visibility_m: Optional[float] = Query(None, description="ทับค่าทัศนวิสัย"),
    temperature_c: Optional[float] = Query(None, description="ทับค่าอุณหภูมิ"),
    service: RiskService = Depends(get_service),
) -> RiskPointsResponse:
    when = parse_when(at)
    weather = collect_weather(rain_mm, visibility_m, temperature_c)

    df = service.score_points(bbox=parse_bbox(bbox), when=when, weather=weather, limit=limit)
    if min_score > 0 and not df.empty:
        df = df[df["score"] >= min_score]

    # ใช้ตัวเดียวกับที่ประกอบฟีเจอร์ เพื่อให้ค่าที่ตอบกลับตรงกับที่โมเดลใช้จริง
    used = resolve_weather(weather)

    return RiskPointsResponse(
        at=when.isoformat(timespec="seconds"),
        count=len(df),
        weather={k: float(v) for k, v in used.items()},
        points=df.to_dict(orient="records"),
    )


@router.get(
    "/ahead",
    response_model=AheadResponse,
    summary="จุดเสี่ยงข้างหน้าพร้อมระยะทางเป็นเมตร",
    description=(
        "ตอบว่า 'อีกกี่เมตรจะถึงจุดเสี่ยง' สำหรับรถที่อยู่ตำแหน่งหนึ่งและมุ่งหน้าไปทิศหนึ่ง "
        "ถ้าไม่ส่ง heading มาจะคืนทุกจุดในรัศมีโดยไม่สนทิศทาง"
    ),
)
def risk_ahead(
    lat: float = Query(..., ge=-90, le=90, description="ละติจูดของรถ"),
    lon: float = Query(..., ge=-180, le=180, description="ลองจิจูดของรถ"),
    heading: Optional[float] = Query(None, ge=0, le=360, description="ทิศที่รถมุ่งหน้า 0=เหนือ"),
    radius_m: float = Query(3000, ge=100, le=50000, description="รัศมีที่จะมองไปข้างหน้า"),
    min_score: float = Query(0, ge=0, le=100),
    limit: int = Query(5, ge=1, le=50),
    at: Optional[str] = Query(None),
    rain_mm: Optional[float] = Query(None),
    visibility_m: Optional[float] = Query(None),
    temperature_c: Optional[float] = Query(None),
    service: RiskService = Depends(get_service),
) -> AheadResponse:
    when = parse_when(at)
    weather = collect_weather(rain_mm, visibility_m, temperature_c)

    points = service.ahead(
        lat=lat,
        lon=lon,
        heading=heading,
        radius_m=radius_m,
        when=when,
        weather=weather,
        min_score=min_score,
        limit=limit,
    )

    return AheadResponse(
        at=when.isoformat(timespec="seconds"),
        origin={"lat": lat, "lon": lon},
        heading=heading,
        radius_m=radius_m,
        count=len(points),
        points=points,
    )


@router.get(
    "/explain/{point_id}",
    response_model=ExplainResponse,
    summary="อธิบายว่าทำไมจุดนี้ถึงเสี่ยง",
    description="ใช้ SHAP แจกแจงว่าปัจจัยใดดันคะแนนขึ้นมากที่สุด พร้อมคำอธิบายภาษาไทย",
)
def risk_explain(
    point_id: str,
    at: Optional[str] = Query(None),
    top_k: int = Query(3, ge=1, le=10),
    rain_mm: Optional[float] = Query(None),
    visibility_m: Optional[float] = Query(None),
    temperature_c: Optional[float] = Query(None),
    service: RiskService = Depends(get_service),
) -> ExplainResponse:
    when = parse_when(at)
    weather = collect_weather(rain_mm, visibility_m, temperature_c)
    try:
        result = service.explain_point(point_id, when=when, weather=weather, top_k=top_k)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return ExplainResponse(**result)


@router.get(
    "/grid",
    response_model=GridResponse,
    summary="สรุปคะแนนเป็นตารางกริด สำหรับวาด heatmap",
    description="ยุบจุดถนนที่อยู่ใกล้กันเป็นช่องเดียว ทำให้วาด heatmap ระดับประเทศได้ไม่หนัก",
)
def risk_grid(
    bbox: Optional[str] = Query(None),
    cell_deg: float = Query(0.05, ge=0.005, le=1.0, description="ขนาดช่องกริดเป็นองศา"),
    at: Optional[str] = Query(None),
    limit: int = Query(3000, ge=1, le=20000),
    rain_mm: Optional[float] = Query(None),
    visibility_m: Optional[float] = Query(None),
    temperature_c: Optional[float] = Query(None),
    service: RiskService = Depends(get_service),
) -> GridResponse:
    when = parse_when(at)
    weather = collect_weather(rain_mm, visibility_m, temperature_c)

    df = service.score_points(bbox=parse_bbox(bbox), when=when, weather=weather, limit=limit)
    if df.empty:
        return GridResponse(at=when.isoformat(timespec="seconds"), cell_deg=cell_deg, count=0, cells=[])

    # ปัดพิกัดเข้าช่องกริด แล้วเอาคะแนนสูงสุดของแต่ละช่อง
    # ใช้ค่าสูงสุดไม่ใช่ค่าเฉลี่ย เพราะจุดอันตรายจุดเดียวในช่องก็ต้องเห็น
    grid = df.assign(
        cell_lat=(np.round(df["lat"] / cell_deg) * cell_deg).round(6),
        cell_lon=(np.round(df["lon"] / cell_deg) * cell_deg).round(6),
    )
    agg = (
        grid.groupby(["cell_lat", "cell_lon"], as_index=False)
        .agg(score=("score", "max"), count=("point_id", "count"))
        .rename(columns={"cell_lat": "lat", "cell_lon": "lon"})
    )

    return GridResponse(
        at=when.isoformat(timespec="seconds"),
        cell_deg=cell_deg,
        count=len(agg),
        cells=agg.to_dict(orient="records"),
    )
