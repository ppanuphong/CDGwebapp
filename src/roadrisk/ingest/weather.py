"""ดึงสภาพอากาศจาก Open-Meteo (ฟรี ไม่ต้องใช้ API key)

จุดสำคัญเรื่องประสิทธิภาพ
--------------------------
ถ้ายิงคำขอหนึ่งครั้งต่อจุดถนนหนึ่งจุด ระดับประเทศจะกลายเป็นหลายหมื่นคำขอ
ซึ่งช้ามากและเป็นการใช้บริการฟรีอย่างไม่รับผิดชอบ ไฟล์นี้จึงทำสองอย่าง

  1. **ปัดพิกัดเข้ากริด 0.25 องศา** (~25 กม.) จุดถนนที่อยู่ใกล้กันหลายพันจุด
     ยุบเหลือช่องเดียว ทั้งประเทศไทยเหลือราว 300 ช่อง สภาพอากาศแทบไม่ต่างกันอยู่แล้ว
  2. **ส่งหลายพิกัดในคำขอเดียว** Open-Meteo รองรับ latitude=a,b,c&longitude=x,y,z
     (ตรวจสอบแล้วว่าใช้ได้จริง) ทั้งประเทศจึงจบใน ~6 คำขอ
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from ..config import PATHS, Settings, get_settings
from ..utils.geo import snap_to_grid

OUTPUT_PATH = PATHS["data_interim"] / "weather.parquet"

# ชื่อตัวแปรของ Open-Meteo -> ชื่อคอลัมน์ในระบบเรา
VAR_MAP = {
    "temperature_2m": "temperature_c",
    "precipitation": "rain_mm",
    "visibility": "visibility_m",
    "wind_speed_10m": "wind_kmh",
}


def _session(settings: Settings):
    """สร้าง session ที่จำผลไว้ เพื่อไม่ยิงซ้ำระหว่างพัฒนา

    ถ้าไม่มี requests-cache ติดตั้งอยู่ ให้ใช้ requests ธรรมดาแทน — ยังทำงานได้
    เพียงแต่จะยิงคำขอใหม่ทุกครั้ง
    """
    hours = int(settings.get("weather.cache_hours", 1))
    try:
        import requests_cache

        PATHS["cache"].mkdir(parents=True, exist_ok=True)
        return requests_cache.CachedSession(
            str(PATHS["cache"] / "open_meteo"),
            expire_after=hours * 3600,
            allowable_codes=[200],
        )
    except ImportError:
        import requests

        return requests.Session()


def unique_cells(lats: Sequence[float], lons: Sequence[float], grid_deg: float) -> List[Tuple[float, float]]:
    """แปลงพิกัดจำนวนมากเป็นรายการช่องกริดที่ไม่ซ้ำกัน"""
    cells = {snap_to_grid(float(la), float(lo), grid_deg) for la, lo in zip(lats, lons)}
    return sorted(cells)


def fetch_grid(
    cells: Sequence[Tuple[float, float]],
    settings: Optional[Settings] = None,
) -> pd.DataFrame:
    """ดึงพยากรณ์รายชั่วโมงของทุกช่องกริด

    คืน DataFrame คอลัมน์: cell_lat, cell_lon, timestamp และตัวแปรอากาศทั้งหมด
    """
    settings = settings or get_settings()
    base_url = settings.get("weather.base_url", "https://api.open-meteo.com/v1/forecast")
    hourly_vars = list(settings.get("weather.hourly_vars", list(VAR_MAP.keys())))
    batch_size = int(settings.get("weather.batch_size", 50))
    past_days = int(settings.get("weather.past_days", 2))
    forecast_days = int(settings.get("weather.forecast_days", 2))

    session = _session(settings)
    frames: List[pd.DataFrame] = []

    total_batches = (len(cells) + batch_size - 1) // batch_size
    print(f"ขอสภาพอากาศ {len(cells)} ช่องกริด ({total_batches} คำขอ)")

    for i in range(0, len(cells), batch_size):
        batch = cells[i : i + batch_size]
        params = {
            "latitude": ",".join(f"{c[0]:.4f}" for c in batch),
            "longitude": ",".join(f"{c[1]:.4f}" for c in batch),
            "hourly": ",".join(hourly_vars),
            "past_days": past_days,
            "forecast_days": forecast_days,
            "timezone": "Asia/Bangkok",
        }

        try:
            res = session.get(base_url, params=params, timeout=60)
            res.raise_for_status()
            payload = res.json()
        except Exception as exc:
            print(f"  คำขอที่ {i // batch_size + 1} ล้มเหลว: {type(exc).__name__} — ข้ามช่วงนี้")
            continue

        # ขอพิกัดเดียวจะได้ dict ขอหลายพิกัดจะได้ list — ทำให้เป็น list เสมอ
        entries = payload if isinstance(payload, list) else [payload]

        for cell, entry in zip(batch, entries):
            hourly = entry.get("hourly") or {}
            if not hourly.get("time"):
                continue

            frame = pd.DataFrame({"timestamp": pd.to_datetime(hourly["time"])})
            for api_name, column in VAR_MAP.items():
                if api_name in hourly:
                    frame[column] = hourly[api_name]

            frame["cell_lat"] = cell[0]
            frame["cell_lon"] = cell[1]
            frames.append(frame)

        print(f"  คำขอที่ {i // batch_size + 1}/{total_batches} เสร็จ")

    if not frames:
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)
    return add_derived(df)


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    """เพิ่มฟีเจอร์ที่คำนวณต่อจากค่าดิบ"""
    if df.empty:
        return df

    df = df.sort_values(["cell_lat", "cell_lon", "timestamp"]).copy()

    # ฝนสะสม 3 ชั่วโมงย้อนหลัง — ถนนยังลื่นแม้ฝนเพิ่งหยุด
    if "rain_mm" in df.columns:
        df["rain_3h_mm"] = (
            df.groupby(["cell_lat", "cell_lon"])["rain_mm"]
            .rolling(window=3, min_periods=1)
            .sum()
            .reset_index(level=[0, 1], drop=True)
        )
    else:
        df["rain_mm"] = 0.0
        df["rain_3h_mm"] = 0.0

    for col, default in (("temperature_c", 30.0), ("visibility_m", 20000.0), ("wind_kmh", 8.0)):
        if col not in df.columns:
            df[col] = default
        df[col] = df[col].ffill().fillna(default)

    df["is_raining"] = (df["rain_mm"] > 0.1).astype(int)
    df["low_visibility"] = (df["visibility_m"] < 2000).astype(int)

    return df.reset_index(drop=True)


def attach_to_points(
    points: pd.DataFrame,
    weather: pd.DataFrame,
    grid_deg: float,
) -> pd.DataFrame:
    """เชื่อมตารางอากาศเข้ากับจุดถนน ได้ตารางแบบ (จุด × ชั่วโมง)

    ใช้การ merge บนคู่ (ช่องกริด, เวลา) ซึ่งเร็วกว่าการวนลูปมาก
    """
    if weather.empty or points.empty:
        return pd.DataFrame()

    pts = points.copy()
    pts["cell_lat"] = (pts["lat"] / grid_deg).round() * grid_deg
    pts["cell_lon"] = (pts["lon"] / grid_deg).round() * grid_deg

    # ปัดให้ตรงกันทั้งสองฝั่ง ไม่งั้นเลขทศนิยมจะจับคู่ไม่ติด
    pts["cell_lat"] = pts["cell_lat"].round(4)
    pts["cell_lon"] = pts["cell_lon"].round(4)
    wx = weather.copy()
    wx["cell_lat"] = wx["cell_lat"].round(4)
    wx["cell_lon"] = wx["cell_lon"].round(4)

    return pts.merge(wx, on=["cell_lat", "cell_lon"], how="inner")


def current_at(lat: float, lon: float, settings: Optional[Settings] = None) -> Dict[str, float]:
    """สภาพอากาศ ณ ขณะนี้ของพิกัดเดียว

    ใช้ตอน API ต้องการค่าอากาศจริงมาคำนวณคะแนน แทนที่จะใช้ค่าเริ่มต้น
    """
    settings = settings or get_settings()
    grid = float(settings.get("weather.grid_deg", 0.25))
    cell = snap_to_grid(lat, lon, grid)

    df = fetch_grid([cell], settings)
    if df.empty:
        return {}

    now = pd.Timestamp.now().floor("h")
    # เลือกแถวที่เวลาใกล้ปัจจุบันที่สุด
    idx = (df["timestamp"] - now).abs().idxmin()
    row = df.loc[idx]

    return {
        "rain_mm": float(row.get("rain_mm", 0.0)),
        "rain_3h_mm": float(row.get("rain_3h_mm", 0.0)),
        "temperature_c": float(row.get("temperature_c", 30.0)),
        "visibility_m": float(row.get("visibility_m", 20000.0)),
        "wind_kmh": float(row.get("wind_kmh", 8.0)),
    }


def save(df: pd.DataFrame, path=None):
    path = path or OUTPUT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path
