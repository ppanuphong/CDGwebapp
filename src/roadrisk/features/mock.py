"""สร้างข้อมูลจำลองที่สมจริง

ใช้เมื่อยังไม่ได้ดึงข้อมูลจริง หรืออยากทดสอบระบบทั้งเส้นทางโดยไม่ต้องต่อเน็ต
ข้อมูลที่ได้มีหน้าตาเหมือนข้อมูลจริงทุกประการ (คอลัมน์เดียวกัน ช่วงค่าเหมือนกัน)
จึงสลับไปใช้ข้อมูลจริงภายหลังได้โดยไม่ต้องแก้โค้ดส่วนอื่น

หลักการสร้าง: กำหนด "ความเสี่ยงที่แท้จริง" จากปัจจัยที่งานวิจัยด้านความปลอดภัย
ทางถนนพบว่าสัมพันธ์กับอุบัติเหตุ (ฝน กลางคืน ทางโค้ง เทศกาล ฯลฯ) แล้วสุ่ม
ว่าเกิดอุบัติเหตุหรือไม่จากความน่าจะเป็นนั้น โมเดลจะต้องเรียนรู้ให้ได้ว่า
ปัจจัยไหนสำคัญ ซึ่งเราตรวจสอบได้เพราะเรารู้คำตอบที่ซ่อนไว้
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List

import numpy as np
import pandas as pd

from ..config import Settings, get_settings
from .schema import DEFAULT_SPEED_BY_RANK, FEATURE_COLUMNS, TARGET_COLUMN

# เมืองใหญ่ของไทย ใช้เป็นศูนย์กลางการกระจายจุดถนน
# (ชื่อจังหวัด, lat, lon, น้ำหนักความหนาแน่นของถนน)
CITY_CLUSTERS: List[tuple] = [
    ("กรุงเทพมหานคร", 13.7563, 100.5018, 0.28),
    ("ชลบุรี", 13.3611, 100.9847, 0.09),
    ("นครราชสีมา", 14.9799, 102.0977, 0.09),
    ("เชียงใหม่", 18.7883, 98.9853, 0.08),
    ("ขอนแก่น", 16.4419, 102.8360, 0.07),
    ("สงขลา", 7.1897, 100.5954, 0.06),
    ("ภูเก็ต", 7.8804, 98.3923, 0.05),
    ("พระนครศรีอยุธยา", 14.3532, 100.5689, 0.06),
    ("สุราษฎร์ธานี", 9.1382, 99.3215, 0.05),
    ("อุดรธานี", 17.4138, 102.7870, 0.05),
    ("นครสวรรค์", 15.7047, 100.1372, 0.04),
    ("ศรีสะเกษ", 15.1186, 104.3220, 0.04),
    ("ประจวบคีรีขันธ์", 11.8126, 99.7957, 0.04),
]


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def _solve_intercept(logits: np.ndarray, target_rate: float) -> float:
    """หาค่าคงที่ที่ต้องบวกเข้า logit เพื่อให้อัตราการเกิดเฉลี่ยเท่ากับที่ตั้งไว้

    ใช้วิธีแบ่งครึ่งช่วง (bisection) เพราะ mean(sigmoid(logit + c)) เพิ่มตาม c เสมอ
    ทำแบบนี้เพื่อให้ค่า base_rate ใน settings.yaml มีความหมายจริง ๆ
    """
    lo, hi = -20.0, 20.0
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if _sigmoid(logits + mid).mean() < target_rate:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def make_road_points(settings: Settings | None = None, n_points: int | None = None) -> pd.DataFrame:
    """สร้างช่วงถนนจำลองพร้อมคุณลักษณะทางกายภาพ

    หนึ่งแถว = หนึ่งช่วงถนน (จุดเสี่ยงหนึ่งจุด) ยังไม่มีมิติเวลา
    """
    settings = settings or get_settings()
    rng = np.random.default_rng(settings.get("mock.random_state", 7))
    n = n_points or int(settings.get("mock.n_points", 1200))

    # กระจายจุดตามเมืองใหญ่ตามน้ำหนักความหนาแน่น ให้ดูเหมือนโครงข่ายถนนจริง
    weights = np.array([c[3] for c in CITY_CLUSTERS], dtype=float)
    weights = weights / weights.sum()
    choice = rng.choice(len(CITY_CLUSTERS), size=n, p=weights)

    provinces = np.array([CITY_CLUSTERS[i][0] for i in choice])
    base_lat = np.array([CITY_CLUSTERS[i][1] for i in choice])
    base_lon = np.array([CITY_CLUSTERS[i][2] for i in choice])

    # กระจายรอบเมืองแบบกระจุกตรงกลาง (ยิ่งไกลเมืองยิ่งมีถนนน้อย)
    spread = rng.gamma(shape=1.6, scale=0.22, size=n)
    angle = rng.uniform(0, 2 * np.pi, size=n)
    lat = base_lat + spread * np.sin(angle)
    lon = base_lon + spread * np.cos(angle) * 1.03  # ชดเชยระยะลองจิจูดที่สั้นกว่าใกล้เส้นศูนย์สูตร

    # บังคับให้อยู่ในกรอบประเทศไทย
    lon_min, lat_min, lon_max, lat_max = settings.bbox
    lat = np.clip(lat, lat_min, lat_max)
    lon = np.clip(lon, lon_min, lon_max)

    # ระดับถนน: ถนนใหญ่มีน้อยกว่าถนนเล็กตามความเป็นจริง
    highway_rank = rng.choice([1, 2, 3, 4, 5, 6], size=n, p=[0.24, 0.24, 0.22, 0.16, 0.09, 0.05])
    lanes = np.clip(rng.poisson(lam=highway_rank * 0.7, size=n) + 1, 1, 8)
    speed_limit = np.array([DEFAULT_SPEED_BY_RANK[int(r)] for r in highway_rank], dtype=float)
    speed_limit += rng.normal(0, 6, size=n)
    speed_limit = np.clip(speed_limit, 30, 130)

    # ความโค้ง: ถนนสายรองในภูเขาโค้งมากกว่าทางหลวงสายหลัก
    curvature = np.abs(rng.gamma(shape=1.5, scale=4.0 / np.sqrt(highway_rank), size=n))
    curvature = np.clip(curvature, 0, 60)

    junction_count = rng.poisson(lam=np.where(highway_rank <= 2, 3.2, 1.1), size=n)
    is_intersection = (junction_count >= 3).astype(int)
    is_oneway = (rng.random(n) < np.where(highway_rank >= 5, 0.85, 0.15)).astype(int)

    # ประวัติอุบัติเหตุของจุดนั้น: จุดที่ถนนใหญ่ โค้งมาก แยกเยอะ มักมีสถิติสูงกว่า
    latent_bad = (
        0.35 * (highway_rank - 3)
        + 0.05 * curvature
        + 0.25 * junction_count
        + rng.normal(0, 1.0, size=n)
    )
    hist_injured = rng.poisson(np.clip(np.exp(latent_bad * 0.35), 0.05, 40))
    hist_killed = rng.binomial(hist_injured, 0.07)

    # ย่อประวัติให้เป็นคะแนน 0-1 เพื่อใช้เป็นฟีเจอร์เดียว (ผู้เสียชีวิตถ่วงน้ำหนักมากกว่า)
    #
    # ใช้ "เปอร์เซ็นไทล์" ไม่ใช่ "หารด้วยค่าสูงสุด" เพราะยอดผู้บาดเจ็บมีหางยาวมาก
    # จุดแย่ที่สุดจุดเดียวอาจสูงกว่าค่ากลางหลายสิบเท่า ถ้าหารด้วยค่าสูงสุด
    # จุดเกือบทั้งหมดจะได้ค่าใกล้ 0 จนฟีเจอร์นี้แทบไม่มีผลต่อโมเดล
    severity = hist_injured + hist_killed * 5.0
    hist_risk_prior = pd.Series(severity).rank(pct=True).to_numpy()

    return pd.DataFrame(
        {
            "point_id": [f"MOCK{i:06d}" for i in range(n)],
            "lat": lat,
            "lon": lon,
            "province": provinces,
            "road_name": [
                f"ทางหลวงหมายเลข {rng.integers(1, 4300)}" if r >= 4 else f"ถนนสายรอง {i}"
                for i, r in enumerate(highway_rank)
            ],
            "highway_rank": highway_rank,
            "lanes": lanes,
            "speed_limit": speed_limit,
            "curvature": curvature,
            "junction_count": junction_count,
            "is_intersection": is_intersection,
            "is_oneway": is_oneway,
            "hist_injured": hist_injured,
            "hist_killed": hist_killed,
            "hist_risk_prior": hist_risk_prior,
        }
    )


def make_weather_series(hours: pd.DatetimeIndex, n_cells: int, rng: np.random.Generator) -> Dict[str, np.ndarray]:
    """สร้างสภาพอากาศจำลองรูปแบบ (ช่องกริด × ชั่วโมง)

    จำลองสองอย่างที่เห็นได้จริงในไทย:
      1. อุณหภูมิขึ้นลงตามเวลาของวัน (ร้อนสุดบ่าย เย็นสุดตอนเช้ามืด)
      2. ฝนตกเป็นช่วง ๆ ไม่กระจายสุ่มทีละชั่วโมง (ใช้สถานะฝนที่ต่อเนื่องกัน)
    """
    n_hours = len(hours)
    hour_of_day = hours.hour.to_numpy()

    # อุณหภูมิ: ค่ากลาง 29 องศา แกว่ง ±4 ตามเวลาของวัน บวกความต่างรายพื้นที่
    daily = -4.0 * np.cos(2 * np.pi * (hour_of_day - 15) / 24.0)
    temp = 29.0 + daily[None, :] + rng.normal(0, 1.2, size=(n_cells, n_hours))
    temp += rng.normal(0, 1.5, size=(n_cells, 1))  # บางพื้นที่เย็นกว่าโดยรวม เช่น ภาคเหนือ

    # ฝน: เดินสถานะแบบมาร์คอฟ ฝนตกแล้วมีแนวโน้มตกต่อ จึงได้ช่วงฝนยาวเหมือนจริง
    raining = np.zeros((n_cells, n_hours), dtype=bool)
    state = rng.random(n_cells) < 0.12
    for t in range(n_hours):
        # ช่วงบ่ายถึงค่ำมีโอกาสเริ่มตกมากกว่า ตามรูปแบบฝนในเขตร้อน
        start_p = 0.10 if 13 <= hour_of_day[t] <= 20 else 0.04
        stop_p = 0.35
        flip_start = (~state) & (rng.random(n_cells) < start_p)
        flip_stop = state & (rng.random(n_cells) < stop_p)
        state = (state | flip_start) & ~flip_stop
        raining[:, t] = state

    rain_mm = np.where(raining, rng.gamma(shape=1.4, scale=2.6, size=(n_cells, n_hours)), 0.0)
    rain_mm = np.round(rain_mm, 2)

    # ฝนสะสม 3 ชั่วโมงย้อนหลัง (รวมชั่วโมงปัจจุบัน)
    rain_3h = np.zeros_like(rain_mm)
    for t in range(n_hours):
        lo = max(0, t - 2)
        rain_3h[:, t] = rain_mm[:, lo : t + 1].sum(axis=1)

    # ทัศนวิสัย: ปกติราว 20 กม. ลดลงมากเมื่อฝนตกหนักหรือช่วงเช้ามืดที่มีหมอก
    visibility = 20000.0 - rain_mm * 900.0
    fog = (hour_of_day >= 3) & (hour_of_day <= 7)
    visibility -= fog[None, :] * rng.uniform(2000, 9000, size=(n_cells, n_hours))
    visibility += rng.normal(0, 900, size=(n_cells, n_hours))
    visibility = np.clip(visibility, 150, 30000)

    wind = np.clip(rng.gamma(2.0, 3.0, size=(n_cells, n_hours)) + raining * 6.0, 0, 60)

    return {
        "temperature_c": temp,
        "rain_mm": rain_mm,
        "rain_3h_mm": rain_3h,
        "visibility_m": visibility,
        "wind_kmh": wind,
    }


def make_dataset(settings: Settings | None = None) -> pd.DataFrame:
    """สร้างตารางฝึกสอนเต็มรูปแบบ: หนึ่งแถว = (ช่วงถนน × ชั่วโมง)

    คืน DataFrame ที่มีครบทั้งคอลัมน์ระบุตัวตน ฟีเจอร์ทุกตัว และคอลัมน์เป้าหมาย
    """
    from ..ingest.calendar_th import calendar_features  # นำเข้าตรงนี้เพื่อเลี่ยง import วน

    settings = settings or get_settings()
    rng = np.random.default_rng(settings.get("mock.random_state", 7))

    points = make_road_points(settings)
    n_points = len(points)
    n_hours = int(settings.get("mock.n_hours", 336))

    # ไล่ย้อนหลังจากตอนนี้ไปตามจำนวนชั่วโมงที่กำหนด
    end = datetime.now().replace(minute=0, second=0, microsecond=0)
    hours = pd.date_range(end=end, periods=n_hours, freq="h")

    # จับจุดถนนเข้าช่องกริดหยาบ จุดที่อยู่ช่องเดียวกันใช้สภาพอากาศชุดเดียวกัน
    grid_deg = float(settings.get("weather.grid_deg", 0.25))
    cell_key = (
        np.round(points["lat"].to_numpy() / grid_deg).astype(int) * 1000
        + np.round(points["lon"].to_numpy() / grid_deg).astype(int)
    )
    _, cell_idx = np.unique(cell_key, return_inverse=True)
    n_cells = cell_idx.max() + 1

    weather = make_weather_series(hours, n_cells, rng)

    # กางตารางเป็น (จุด × ชั่วโมง) โดยทำซ้ำข้อมูลจุดตามจำนวนชั่วโมง
    df = points.loc[points.index.repeat(n_hours)].reset_index(drop=True)
    df["timestamp"] = np.tile(hours.to_numpy(), n_points)

    # ดึงค่าอากาศของ (ช่องกริดของจุดนั้น, ชั่วโมงนั้น) ออกมาเรียงให้ตรงกับตาราง
    point_cell = np.repeat(cell_idx, n_hours)
    hour_idx = np.tile(np.arange(n_hours), n_points)
    for name, matrix in weather.items():
        df[name] = matrix[point_cell, hour_idx]

    df["is_raining"] = (df["rain_mm"] > 0.1).astype(int)
    df["low_visibility"] = (df["visibility_m"] < 2000).astype(int)

    # ---- ฟีเจอร์ด้านเวลา ----
    ts = pd.DatetimeIndex(df["timestamp"])
    hour = ts.hour.to_numpy()
    dow = ts.dayofweek.to_numpy()
    df["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
    df["day_of_week"] = dow
    df["is_weekend"] = (dow >= 5).astype(int)
    df["is_night"] = ((hour >= 19) | (hour <= 5)).astype(int)
    df["is_rush_hour"] = (((hour >= 7) & (hour <= 9)) | ((hour >= 16) & (hour <= 19))).astype(int)

    # ---- ฟีเจอร์วันหยุด/เทศกาล (ใช้ตัวจริงจากไลบรารี holidays) ----
    cal = calendar_features(ts)
    for col, values in cal.items():
        df[col] = values

    # ---- คำนวณความเสี่ยงที่แท้จริง แล้วสุ่มว่าเกิดอุบัติเหตุหรือไม่ ----
    # ค่าสัมประสิทธิ์ด้านล่างคือ "คำตอบที่ซ่อนไว้" ที่โมเดลต้องเรียนรู้ให้เจอ
    logit = (
        0.95 * df["is_raining"]
        + 0.06 * np.minimum(df["rain_mm"], 20)
        + 0.03 * np.minimum(df["rain_3h_mm"], 30)
        + 0.65 * df["low_visibility"]
        + 0.55 * df["is_night"]
        + 0.40 * df["is_rush_hour"]
        + 0.75 * df["is_dangerous_days"]
        + 0.30 * df["is_holiday"]
        + 0.25 * df["is_pre_holiday"]
        + 0.18 * (df["highway_rank"] - 3)
        + 0.025 * df["curvature"]
        + 0.12 * df["junction_count"]
        + 0.013 * (df["speed_limit"] - 60)
        + 1.30 * df["hist_risk_prior"]
        + 0.10 * df["is_weekend"]
    ).to_numpy()

    # ใส่ความไม่แน่นอนเข้าไป เพื่อไม่ให้โมเดลทำนายได้แม่นเกินจริง (AUC 1.00 คือสัญญาณว่าข้อมูลปลอมเกินไป)
    logit = logit + rng.normal(0, 0.8, size=len(logit))

    base_rate = float(settings.get("mock.base_rate", 0.02))
    logit = logit + _solve_intercept(logit, base_rate)

    prob = _sigmoid(logit)
    df[TARGET_COLUMN] = rng.binomial(1, prob)

    # เก็บความน่าจะเป็นจริงไว้ตรวจสอบคุณภาพโมเดล (ไม่ได้ป้อนเข้าโมเดล)
    df["_true_prob"] = prob

    keep = ["point_id", "lat", "lon", "road_name", "province", "timestamp"] + FEATURE_COLUMNS + [TARGET_COLUMN, "_true_prob"]
    return df[keep]
