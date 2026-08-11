"""ตรวจสถานะระบบ"""
from __future__ import annotations

from fastapi import APIRouter

from ..deps import state
from ..schemas import HealthResponse

router = APIRouter(tags=["ระบบ"])


@router.get("/health", response_model=HealthResponse, summary="ตรวจว่าระบบพร้อมใช้งานไหม")
def health() -> HealthResponse:
    service = state.service
    if service is None:
        return HealthResponse(status="model_not_loaded", model_loaded=False)

    return HealthResponse(
        status="ok",
        model_loaded=True,
        algorithm=service.bundle.algorithm,
        trained_at=service.bundle.trained_at,
        n_points=len(service.points),
        roc_auc=service.bundle.metrics.get("roc_auc"),
    )


@router.get("/metrics", summary="ผลการวัดคุณภาพโมเดลทั้งหมด")
def metrics() -> dict:
    if state.service is None:
        return {"detail": "ยังไม่ได้โหลดโมเดล", "hint": "รัน `make train` ก่อน"}
    return state.service.bundle.metrics
