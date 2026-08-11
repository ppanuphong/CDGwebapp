"""ประกอบข้อมูลจากทุกแหล่งเป็นตารางเดียวที่พร้อมเทรน

ลำดับการประกอบ
  1. เอาจุดถนน (จาก OSM) เป็นแกนหลัก — หนึ่งแถว = ช่วงถนนหนึ่งช่วง
  2. ผนวกประวัติอุบัติเหตุจริงเข้าไปตามตำแหน่ง (จุดเสี่ยงที่อยู่ใกล้ช่วงถนนไหน)
  3. กางตารางออกตามชั่วโมง แล้วผนวกสภาพอากาศของชั่วโมงนั้น
  4. เติมฟีเจอร์เวลาและปฏิทิน
  5. สร้างคอลัมน์เป้าหมาย

**เรื่องที่ต้องพูดให้ชัดเกี่ยวกับข้อ 5**
ชุดข้อมูลเปิดที่หาได้บอกว่า "จุดนี้เคยมีคนเจ็บกี่คนในหนึ่งปี" แต่ไม่ได้บอกว่า
อุบัติเหตุแต่ละครั้งเกิดวันไหนเวลาใด จึงสร้างป้ายกำกับ 0/1 รายชั่วโมงจากข้อมูลจริง
โดยตรงไม่ได้ ระบบนี้จึงใช้วิธีผสม

  - **มิติพื้นที่มาจากข้อมูลจริง** — จุดที่สถิติเจ็บ/ตายสูงจะมีโอกาสพื้นฐานสูงกว่า
  - **มิติเวลาเป็นการสังเคราะห์** — ใช้ความสัมพันธ์ที่งานวิจัยด้านความปลอดภัยทางถนน
    ยอมรับกันทั่วไป (ฝนตก กลางคืน เทศกาล ชั่วโมงเร่งด่วน เพิ่มความเสี่ยง)

ผลที่ได้จึงสาธิตแนวคิดและกลไกทั้งระบบได้ครบ แต่ยังไม่ใช่โมเดลที่ผ่านการตรวจสอบ
ทางระบาดวิทยา และไม่ควรใช้ตัดสินใจเชิงนโยบายจริงจนกว่าจะมีข้อมูลรายเหตุการณ์จริง
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from ..config import PATHS, Settings, get_settings
from ..ingest.calendar_th import calendar_features
from .schema import FEATURE_COLUMNS, TARGET_COLUMN

OUTPUT_PATH = PATHS["data_processed"] / "features.parquet"
EARTH_RADIUS_M = 6_371_000.0

# รัศมีที่ถือว่าจุดเสี่ยงจากข้อมูลจริง "เป็นของ" ช่วงถนนนั้น
MATCH_RADIUS_M = 400.0


def attach_history(points: pd.DataFrame, accidents: pd.DataFrame) -> pd.DataFrame:
    """ผนวกสถิติอุบัติเหตุจริงเข้ากับช่วงถนนที่อยู่ใกล้ที่สุด

    ใช้ BallTree แบบ haversine หาคู่ที่อยู่ในรัศมี แล้วรวมยอดเจ็บ/ตายเข้าด้วยกัน
    """
    df = points.copy()
    df["hist_injured"] = 0.0
    df["hist_killed"] = 0.0

    if accidents.empty or df.empty:
        df["hist_risk_prior"] = 0.0
        return df

    from sklearn.neighbors import BallTree

    tree = BallTree(np.radians(df[["lat", "lon"]].to_numpy()), metric="haversine")
    neighbours = tree.query_radius(
        np.radians(accidents[["lat", "lon"]].to_numpy()),
        r=MATCH_RADIUS_M / EARTH_RADIUS_M,
    )

    injured = df["hist_injured"].to_numpy(dtype=float)
    killed = df["hist_killed"].to_numpy(dtype=float)
    acc_injured = accidents["injured"].to_numpy(dtype=float)
    acc_killed = accidents["killed"].to_numpy(dtype=float)
    provinces = df["province"].astype(str).to_numpy() if "province" in df.columns else None
    acc_provinces = accidents["province"].astype(str).to_numpy()

    matched = 0
    for i, idx in enumerate(neighbours):
        if len(idx) == 0:
            continue
        matched += 1
        # กระจายยอดให้ทุกช่วงถนนที่อยู่ในรัศมีเท่า ๆ กัน
        injured[idx] += acc_injured[i] / len(idx)
        killed[idx] += acc_killed[i] / len(idx)
        # เติมชื่อจังหวัดให้ช่วงถนนที่ยังว่างอยู่ (โหมดทั้งประเทศจะไม่มีข้อมูลนี้)
        if provinces is not None and acc_provinces[i]:
            blank = idx[provinces[idx] == ""]
            provinces[blank] = acc_provinces[i]

    df["hist_injured"] = injured
    df["hist_killed"] = killed
    if provinces is not None:
        df["province"] = provinces
        df.loc[df["province"].isin(["", "nan", "None"]), "province"] = "ไม่ระบุจังหวัด"

    # ย่อสถิติเป็นคะแนน 0-1 โดยถ่วงน้ำหนักผู้เสียชีวิตมากกว่าผู้บาดเจ็บ 5 เท่า
    #
    # ใช้เปอร์เซ็นไทล์แทนการหารด้วยค่าสูงสุด เพราะยอดผู้บาดเจ็บมีหางยาวมาก
    # (จุดแย่ที่สุดจุดเดียวอาจสูงกว่าค่ากลางหลายสิบเท่า) ถ้าหารด้วยค่าสูงสุด
    # จุดเกือบทั้งหมดจะได้ค่าใกล้ 0 จนฟีเจอร์นี้ไม่มีประโยชน์
    severity = df["hist_injured"] + df["hist_killed"] * 5.0
    df["hist_risk_prior"] = severity.rank(pct=True) if severity.max() > 0 else 0.0

    print(f"จับคู่ข้อมูลอุบัติเหตุจริงได้ {matched:,} จาก {len(accidents):,} จุด")
    return df


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60, 60)))


def _solve_intercept(logits: np.ndarray, target_rate: float) -> float:
    """หาค่าคงที่ที่ทำให้อัตราการเกิดเฉลี่ยเท่ากับที่ตั้งไว้ (แบ่งครึ่งช่วง)"""
    lo, hi = -20.0, 20.0
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if _sigmoid(logits + mid).mean() < target_rate:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def synthesize_target(df: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """สร้างคอลัมน์เป้าหมาย 0/1

    น้ำหนักแต่ละปัจจัยตั้งตามทิศทางที่งานวิจัยด้านความปลอดภัยทางถนนรายงานตรงกัน
    ค่าที่มีน้ำหนักมากที่สุดคือประวัติของจุดนั้นเอง ซึ่งมาจากข้อมูลจริง
    """
    rng = np.random.default_rng(int(settings.get("mock.random_state", 7)))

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
    ).to_numpy(dtype=float)

    # ความไม่แน่นอน — โลกจริงไม่ได้ทำนายได้ 100% และโมเดลไม่ควรได้ AUC 1.00
    logit += rng.normal(0, 0.8, size=len(logit))
    logit += _solve_intercept(logit, float(settings.get("mock.base_rate", 0.02)))

    prob = _sigmoid(logit)
    df[TARGET_COLUMN] = rng.binomial(1, prob)
    df["_true_prob"] = prob
    return df


def build(
    points: pd.DataFrame,
    weather: pd.DataFrame,
    accidents: pd.DataFrame,
    settings: Optional[Settings] = None,
) -> pd.DataFrame:
    """ประกอบทุกอย่างเข้าด้วยกันเป็นตารางฝึกสอน"""
    settings = settings or get_settings()
    grid_deg = float(settings.get("weather.grid_deg", 0.25))

    print("\n--- ประกอบตารางฝึกสอน ---")
    points = attach_history(points, accidents)

    from ..ingest.weather import attach_to_points

    df = attach_to_points(points, weather, grid_deg)
    if df.empty:
        raise ValueError(
            "เชื่อมข้อมูลอากาศกับจุดถนนไม่ได้เลย — ตรวจว่าดึงสภาพอากาศสำเร็จหรือไม่"
        )
    print(f"กางตารางเป็น (ช่วงถนน × ชั่วโมง) ได้ {len(df):,} แถว")

    # ---- ฟีเจอร์เวลา ----
    ts = pd.DatetimeIndex(df["timestamp"])
    hour = ts.hour.to_numpy()
    dow = ts.dayofweek.to_numpy()
    df["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
    df["day_of_week"] = dow
    df["is_weekend"] = (dow >= 5).astype(int)
    df["is_night"] = ((hour >= 19) | (hour <= 5)).astype(int)
    df["is_rush_hour"] = (((hour >= 7) & (hour <= 9)) | ((hour >= 16) & (hour <= 19))).astype(int)

    # ---- ฟีเจอร์ปฏิทิน ----
    for name, values in calendar_features(ts).items():
        df[name] = values

    # ---- เติมคอลัมน์ที่อาจขาด ----
    for col in FEATURE_COLUMNS:
        if col not in df.columns:
            df[col] = 0
    if "province" not in df.columns:
        df["province"] = "ไม่ระบุจังหวัด"
    if "road_name" not in df.columns:
        df["road_name"] = ""

    df = synthesize_target(df, settings)

    keep = ["point_id", "lat", "lon", "road_name", "province", "timestamp"] + FEATURE_COLUMNS
    keep += [TARGET_COLUMN, "_true_prob"]
    result = df[keep].copy()

    rate = result[TARGET_COLUMN].mean()
    print(f"ตารางสุดท้าย {len(result):,} แถว — สัดส่วนที่เกิดอุบัติเหตุ {rate*100:.2f}%")
    return result


def save(df: pd.DataFrame, path=None):
    path = path or OUTPUT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path
