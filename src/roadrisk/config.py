"""โหลดค่าตั้งต้นจาก config/settings.yaml

ทุกโมดูลในโปรเจกต์เรียกใช้ ``get_settings()`` เพื่อให้ค่าที่ใช้ตรงกันทั้งระบบ
และไม่ต้องส่งพารามิเตอร์ยาว ๆ ต่อกันไปทีละชั้น
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

import yaml

# รากของโปรเจกต์ = โฟลเดอร์ที่อยู่เหนือ src/ ขึ้นไปสองชั้น
ROOT = Path(__file__).resolve().parents[2]

# เส้นทางมาตรฐานของโฟลเดอร์ต่าง ๆ รวมไว้ที่เดียว จะได้ไม่ต้องเขียน path ซ้ำ
PATHS = {
    "root": ROOT,
    "config": ROOT / "config",
    "data_raw": ROOT / "data" / "raw",
    "data_external": ROOT / "data" / "external",
    "data_interim": ROOT / "data" / "interim",
    "data_processed": ROOT / "data" / "processed",
    "models": ROOT / "models",
    "plots": ROOT / "models" / "plots",
    "cache": ROOT / os.getenv("ROADRISK_CACHE_DIR", ".cache"),
}


class Settings:
    """ห่อ dict จาก YAML ให้เรียกใช้สะดวกและอ่านง่ายกว่าการ index ด้วยสตริงเปล่า ๆ"""

    def __init__(self, raw: Dict[str, Any]):
        self.raw = raw

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    def get(self, path: str, default: Any = None) -> Any:
        """ดึงค่าด้วยเส้นทางแบบจุด เช่น ``get("weather.grid_deg")``"""
        node: Any = self.raw
        for part in path.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    # --- ทางลัดที่ใช้บ่อย ---

    @property
    def area_mode(self) -> str:
        # ตัวแปรสภาพแวดล้อมมีสิทธิ์ทับค่าใน YAML เพื่อให้สลับโหมดตอนทดสอบได้เร็ว
        return os.getenv("ROADRISK_AREA_MODE") or self.get("area.mode", "area")

    @property
    def bbox(self) -> List[float]:
        """กรอบพิกัด [lon_min, lat_min, lon_max, lat_max]"""
        return list(self.get("area.bbox", [97.3, 5.6, 105.7, 20.5]))

    @property
    def force_mock(self) -> bool:
        return os.getenv("ROADRISK_FORCE_MOCK", "0") == "1"

    @property
    def api_url(self) -> str:
        return os.getenv("ROADRISK_API_URL", "http://127.0.0.1:8000")

    def level_of(self, score: float) -> Dict[str, Any]:
        """แปลงคะแนน 0-100 เป็นระดับความเสี่ยง (ปลอดภัย / เฝ้าระวัง / เสี่ยง / อันตราย)"""
        for level in self.get("scoring.levels", []):
            if level["min"] <= score <= level["max"]:
                return level
        # คะแนนหลุดช่วง (ไม่ควรเกิด) ให้ถือว่าอันตรายไว้ก่อน ปลอดภัยกว่าเดาต่ำ
        return {"key": "danger", "label": "อันตราย", "color": "#ff3b30"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """อ่าน settings.yaml ครั้งเดียวแล้วเก็บไว้ใช้ซ้ำ"""
    path = PATHS["config"] / "settings.yaml"
    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return Settings(raw)


def ensure_dirs() -> None:
    """สร้างโฟลเดอร์ที่ระบบต้องใช้ ถ้ายังไม่มี"""
    for key in ("data_raw", "data_external", "data_interim", "data_processed", "models", "plots", "cache"):
        PATHS[key].mkdir(parents=True, exist_ok=True)
