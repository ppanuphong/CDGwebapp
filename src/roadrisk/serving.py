"""ชั้นบริการคำนวณคะแนนความเสี่ยง

ทั้ง FastAPI และ Streamlit dashboard เรียกใช้คลาสนี้ตัวเดียวกัน จึงมั่นใจได้ว่า
คะแนนที่เห็นบน dashboard กับที่เว็บแผนที่ได้จาก API เป็นตัวเลขชุดเดียวกันเสมอ

หน้าที่หลักคือ "ประกอบฟีเจอร์ตอนใช้งานจริง": ตารางจุดถนนเก็บแต่คุณสมบัติที่ไม่เปลี่ยน
(ความโค้ง จำนวนเลน ประวัติอุบัติเหตุ) ส่วนเวลาและสภาพอากาศเปลี่ยนทุกครั้งที่เรียก
จึงต้องเติมเข้าไปสด ๆ แล้วค่อยส่งให้โมเดล
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .config import PATHS, Settings, get_settings
from .features.schema import (
    DEFAULT_SPEED_BY_RANK,
    FEATURE_COLUMNS,
    ROAD_FEATURES,
    HISTORY_FEATURES,
)
from .ingest.calendar_th import calendar_features, describe_day
from .model.bundle import ModelBundle
from .utils import geo

POINTS_PATH = PATHS["data_interim"] / "road_points.parquet"

# สภาพอากาศเริ่มต้นเมื่อยังดึงข้อมูลจริงไม่ได้ — วันฟ้าใส ไม่ใช่วันเลวร้าย
# เลือกค่าแบบนี้เพื่อไม่ให้ระบบเตือนเกินจริงเวลาข้อมูลอากาศขาด
DEFAULT_WEATHER: Dict[str, float] = {
    "rain_mm": 0.0,
    "rain_3h_mm": 0.0,
    "temperature_c": 30.0,
    "visibility_m": 20000.0,
    "wind_kmh": 8.0,
}


def resolve_weather(weather: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """เติมค่าอากาศที่ขาดให้ครบ แล้วคืนชุดที่จะถูกใช้คำนวณจริง

    ต้องมีฟังก์ชันนี้เพราะสองที่ต้องเห็นค่าตรงกัน: ตัวประกอบฟีเจอร์ที่ป้อนโมเดล
    และ API ที่ตอบกลับไปว่า "คำนวณด้วยอากาศชุดนี้" ถ้าต่างคนต่างเติมค่าเอง
    API จะรายงานค่าที่ไม่ตรงกับที่โมเดลใช้จริง
    """
    resolved = dict(DEFAULT_WEATHER)
    if weather:
        resolved.update({k: v for k, v in weather.items() if v is not None})

    # ไม่ได้ระบุฝนสะสมมา ให้ประมาณจากฝนชั่วโมงนี้คูณสอง (สมมติว่าตกมาสักพักแล้ว)
    if not weather or weather.get("rain_3h_mm") is None:
        resolved["rain_3h_mm"] = resolved["rain_mm"] * 2.0

    return resolved


class RiskService:
    """คำนวณคะแนนความเสี่ยงของจุดถนน ณ เวลาและสภาพอากาศที่กำหนด"""

    def __init__(self, bundle: ModelBundle, points: pd.DataFrame, settings: Settings | None = None):
        self.bundle = bundle
        self.settings = settings or get_settings()
        self.points = points.reset_index(drop=True)
        self._explainer = None  # สร้างตอนเรียกใช้ครั้งแรก เพราะ import shap ช้า

        # เก็บพิกัดเป็น numpy ไว้ล่วงหน้า เพื่อค้นหาเชิงพื้นที่ได้เร็ว
        self._lats = self.points["lat"].to_numpy(dtype=float)
        self._lons = self.points["lon"].to_numpy(dtype=float)

    # -----------------------------------------------------------
    # การโหลด
    # -----------------------------------------------------------

    @classmethod
    def load(cls, settings: Settings | None = None, points_path: Path | None = None) -> "RiskService":
        """โหลดโมเดลและตารางจุดถนนจากดิสก์

        ถ้ายังไม่มีตารางจุดถนน จะสร้างชุดจำลองให้ เพื่อให้ API เปิดขึ้นมาใช้ได้ทันที
        """
        settings = settings or get_settings()
        bundle = ModelBundle.load()
        path = Path(points_path) if points_path else POINTS_PATH

        if path.exists():
            points = pd.read_parquet(path)
        else:
            from .features.mock import make_road_points

            points = make_road_points(settings)
            path.parent.mkdir(parents=True, exist_ok=True)
            points.to_parquet(path, index=False)

        return cls(bundle, points, settings)

    # -----------------------------------------------------------
    # การเลือกจุด
    # -----------------------------------------------------------

    def in_bbox(self, bbox: Optional[List[float]], limit: int | None = None) -> pd.DataFrame:
        """จุดถนนที่อยู่ในกรอบแผนที่ที่ขอมา

        ``bbox`` = [lon_min, lat_min, lon_max, lat_max] ถ้าเป็น None คืนทุกจุด
        """
        df = self.points
        if bbox:
            lon_min, lat_min, lon_max, lat_max = bbox
            mask = (
                (self._lons >= lon_min)
                & (self._lons <= lon_max)
                & (self._lats >= lat_min)
                & (self._lats <= lat_max)
            )
            df = df.loc[mask]

        cap = limit or int(self.settings.get("api.max_points", 2000))
        if len(df) > cap:
            # เมื่อจุดเยอะเกินไป ให้เลือกจุดที่มีประวัติแย่ที่สุดไว้ก่อน
            # ผู้ใช้สนใจจุดอันตรายมากกว่าจุดที่ปลอดภัยอยู่แล้ว
            if "hist_risk_prior" in df.columns:
                df = df.nlargest(cap, "hist_risk_prior")
            else:
                df = df.head(cap)
        return df

    # -----------------------------------------------------------
    # การประกอบฟีเจอร์
    # -----------------------------------------------------------

    def build_features(
        self,
        points: pd.DataFrame,
        when: datetime,
        weather: Optional[Dict[str, float]] = None,
    ) -> pd.DataFrame:
        """เติมฟีเจอร์เวลา/อากาศ/ปฏิทิน ให้ตารางจุดถนน แล้วคืนตารางที่พร้อมป้อนโมเดล"""
        df = points.copy().reset_index(drop=True)
        n = len(df)

        # ---- ฟีเจอร์ถนน: เติมค่าที่ขาดด้วยค่าประมาณตามระดับถนน ----
        if "highway_rank" not in df.columns:
            df["highway_rank"] = 3
        for col in ROAD_FEATURES:
            if col not in df.columns:
                if col == "speed_limit":
                    df[col] = [DEFAULT_SPEED_BY_RANK.get(int(r), 60) for r in df["highway_rank"]]
                else:
                    df[col] = 0
        for col in HISTORY_FEATURES:
            if col not in df.columns:
                df[col] = 0.0

        # ---- ฟีเจอร์อากาศ: ใช้ค่าที่ส่งมา ไม่ครบก็เติมด้วยค่าเริ่มต้น ----
        w = resolve_weather(weather)
        for key, value in w.items():
            df[key] = value

        df["is_raining"] = int(w["rain_mm"] > 0.1)
        df["low_visibility"] = int(w["visibility_m"] < 2000)

        # ---- ฟีเจอร์เวลา ----
        hour = when.hour
        dow = when.weekday()
        df["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
        df["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
        df["day_of_week"] = dow
        df["is_weekend"] = int(dow >= 5)
        df["is_night"] = int(hour >= 19 or hour <= 5)
        df["is_rush_hour"] = int((7 <= hour <= 9) or (16 <= hour <= 19))

        # ---- ฟีเจอร์ปฏิทิน (คำนวณครั้งเดียวเพราะทุกแถวเป็นเวลาเดียวกัน) ----
        cal = calendar_features(pd.DatetimeIndex([when]))
        for key, values in cal.items():
            df[key] = int(values[0])

        # จัดลำดับคอลัมน์ให้ตรงกับตอนเทรน
        return df[[c for c in df.columns if c not in FEATURE_COLUMNS] + FEATURE_COLUMNS]

    # -----------------------------------------------------------
    # การให้คะแนน
    # -----------------------------------------------------------

    def score_points(
        self,
        bbox: Optional[List[float]] = None,
        when: Optional[datetime] = None,
        weather: Optional[Dict[str, float]] = None,
        limit: Optional[int] = None,
        points: Optional[pd.DataFrame] = None,
    ) -> pd.DataFrame:
        """คืนตารางจุดเสี่ยงพร้อมคะแนน 0-100 เรียงจากเสี่ยงมากไปน้อย

        ส่ง ``points`` มาเองได้เมื่อกรองจุดไว้แล้ว (เช่น dashboard เลือกเฉพาะจังหวัด)
        ถ้าไม่ส่งมาจะเลือกจากกรอบ ``bbox`` ให้เอง
        """
        when = when or datetime.now()
        if points is None:
            points = self.in_bbox(bbox, limit)
        else:
            cap = limit or int(self.settings.get("api.max_points", 2000))
            if len(points) > cap:
                points = (
                    points.nlargest(cap, "hist_risk_prior")
                    if "hist_risk_prior" in points.columns
                    else points.head(cap)
                )

        if points.empty:
            return pd.DataFrame(columns=["point_id", "lat", "lon", "score", "level", "level_label", "color"])

        feats = self.build_features(points, when, weather)
        probs = self.bundle.predict_proba(feats)
        annotated = self.bundle.scorer.annotate(probs)

        out = pd.DataFrame(
            {
                "point_id": points["point_id"].to_numpy(),
                "lat": points["lat"].to_numpy(),
                "lon": points["lon"].to_numpy(),
                "road_name": points.get("road_name", pd.Series([""] * len(points))).to_numpy(),
                "province": points.get("province", pd.Series([""] * len(points))).to_numpy(),
                "probability": np.round(probs, 5),
                "score": [a["score"] for a in annotated],
                "level": [a["level"] for a in annotated],
                "level_label": [a["level_label"] for a in annotated],
                "color": [a["color"] for a in annotated],
            }
        )
        return out.sort_values("score", ascending=False).reset_index(drop=True)

    def ahead(
        self,
        lat: float,
        lon: float,
        heading: Optional[float] = None,
        radius_m: float = 3000.0,
        when: Optional[datetime] = None,
        weather: Optional[Dict[str, float]] = None,
        min_score: float = 0.0,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """จุดเสี่ยงที่อยู่ข้างหน้ารถ พร้อมระยะทางเป็นเมตร

        นี่คือฟังก์ชันที่ป้อนแผง HUD บนเว็บแผนที่ — ตอบว่า "อีกกี่เมตรจะถึงจุดเสี่ยง"
        """
        when = when or datetime.now()

        idx, dists = geo.points_ahead(lat, lon, heading, self._lats, self._lons, radius_m)
        if len(idx) == 0:
            return []

        # จำกัดจำนวนก่อนคำนวณคะแนน เพื่อไม่ให้เสียเวลากับจุดที่ยังไงก็ไม่ได้แสดง
        idx = idx[: limit * 4]
        dists = dists[: limit * 4]

        points = self.points.iloc[idx]
        feats = self.build_features(points, when, weather)
        probs = self.bundle.predict_proba(feats)
        annotated = self.bundle.scorer.annotate(probs)

        results: List[Dict[str, Any]] = []
        for k in range(len(idx)):
            a = annotated[k]
            if a["score"] < min_score:
                continue
            row = points.iloc[k]
            brg = geo.bearing(lat, lon, float(row["lat"]), float(row["lon"]))
            results.append(
                {
                    "point_id": str(row["point_id"]),
                    "lat": float(row["lat"]),
                    "lon": float(row["lon"]),
                    "road_name": str(row.get("road_name", "")),
                    "province": str(row.get("province", "")),
                    "distance_m": round(float(dists[k]), 1),
                    "bearing": round(brg, 1),
                    "score": a["score"],
                    "level": a["level"],
                    "level_label": a["level_label"],
                    "color": a["color"],
                }
            )

        results.sort(key=lambda r: r["distance_m"])
        return results[:limit]

    def explain_point(
        self,
        point_id: str,
        when: Optional[datetime] = None,
        weather: Optional[Dict[str, float]] = None,
        top_k: int = 3,
    ) -> Dict[str, Any]:
        """อธิบายว่าทำไมจุดนี้ได้คะแนนเท่านี้"""
        when = when or datetime.now()
        match = self.points[self.points["point_id"].astype(str) == str(point_id)]
        if match.empty:
            raise KeyError(f"ไม่พบจุดรหัส {point_id}")

        feats = self.build_features(match, when, weather)
        prob = float(self.bundle.predict_proba(feats)[0])
        annotated = self.bundle.scorer.annotate([prob])[0]

        if self._explainer is None:
            from .model.explain import build_explainer

            self._explainer = build_explainer(self.bundle)

        from .model.explain import explain_rows, to_thai_sentences

        items = explain_rows(self.bundle, feats, top_k=top_k, explainer=self._explainer)[0]

        row = match.iloc[0]
        return {
            "point_id": str(point_id),
            "lat": float(row["lat"]),
            "lon": float(row["lon"]),
            "road_name": str(row.get("road_name", "")),
            "province": str(row.get("province", "")),
            "score": annotated["score"],
            "level": annotated["level"],
            "level_label": annotated["level_label"],
            "color": annotated["color"],
            "probability": round(prob, 5),
            "at": when.isoformat(timespec="seconds"),
            "day_context": describe_day(when.date()),
            "factors": items,
            "summary": " · ".join(to_thai_sentences(items)) or "ไม่มีปัจจัยใดดันคะแนนขึ้นชัดเจน",
        }
