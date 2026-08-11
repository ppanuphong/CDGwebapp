"""ฟีเจอร์วันหยุดและเทศกาลไทย

ใช้ไลบรารี ``holidays`` เป็นฐาน แล้วเติมสิ่งที่ไลบรารีไม่มีแต่สำคัญมาก
กับเรื่องอุบัติเหตุ นั่นคือช่วง "7 วันอันตราย" ของปีใหม่และสงกรานต์
ซึ่งเป็นช่วงที่สถิติอุบัติเหตุในไทยพุ่งสูงที่สุดของปี
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from typing import Dict, Set

import numpy as np
import pandas as pd

# ช่วง 7 วันอันตราย กำหนดเป็น (เดือน, วัน) เริ่ม-จบ
# ปีใหม่: 29 ธ.ค. - 4 ม.ค. (คร่อมปี)  สงกรานต์: 11-17 เม.ย.
NEW_YEAR_WINDOW = ((12, 29), (1, 4))
SONGKRAN_WINDOW = ((4, 11), (4, 17))


@lru_cache(maxsize=8)
def _thai_holidays(year: int) -> Set[date]:
    """วันหยุดราชการไทยของปีที่ระบุ

    ถ้าไลบรารี holidays ใช้ไม่ได้ด้วยเหตุใดก็ตาม จะถอยไปใช้ชุดวันหยุดคงที่
    เพื่อให้ระบบยังรันต่อได้ ไม่ล้มทั้งกระบวนการเพราะเรื่องนี้เรื่องเดียว
    """
    try:
        import holidays as holidays_lib

        return set(holidays_lib.Thailand(years=year).keys())
    except Exception:
        # วันหยุดที่ตรงกับวันที่เดิมทุกปี (วันที่ขึ้นกับจันทรคติจะขาดไป)
        fixed = [(1, 1), (4, 6), (4, 13), (4, 14), (4, 15), (5, 1), (5, 4),
                 (7, 28), (8, 12), (10, 13), (10, 23), (12, 5), (12, 10), (12, 31)]
        return {date(year, m, d) for m, d in fixed}


def _in_window(d: date, window) -> bool:
    """อยู่ในช่วงเทศกาลหรือไม่ รองรับช่วงที่คร่อมปี เช่น 29 ธ.ค. ถึง 4 ม.ค."""
    (m1, d1), (m2, d2) = window
    start_key = (m1, d1)
    end_key = (m2, d2)
    key = (d.month, d.day)
    if start_key <= end_key:
        return start_key <= key <= end_key
    # ช่วงคร่อมปี: นับตั้งแต่ต้นช่วงถึงสิ้นปี หรือตั้งแต่ต้นปีถึงปลายช่วง
    return key >= start_key or key <= end_key


def is_dangerous_period(d: date) -> bool:
    """อยู่ในช่วง 7 วันอันตรายหรือไม่"""
    return _in_window(d, NEW_YEAR_WINDOW) or _in_window(d, SONGKRAN_WINDOW)


def is_holiday(d: date) -> bool:
    return d in _thai_holidays(d.year)


def is_pre_holiday(d: date) -> bool:
    """วันก่อนวันหยุดยาว (วันหยุดติดกันตั้งแต่ 2 วันขึ้นไป)

    เป็นวันที่คนออกเดินทางกลับต่างจังหวัดพร้อมกัน การจราจรหนาแน่นผิดปกติ
    """
    nxt = d + timedelta(days=1)
    if not (is_holiday(nxt) or nxt.weekday() >= 5):
        return False
    after = d + timedelta(days=2)
    return is_holiday(after) or after.weekday() >= 5


def calendar_features(timestamps: pd.DatetimeIndex) -> Dict[str, np.ndarray]:
    """คำนวณฟีเจอร์ปฏิทินสำหรับชุดเวลาที่ให้มา

    คำนวณเฉพาะวันที่ไม่ซ้ำกันก่อนแล้วค่อยกระจายกลับ เพราะข้อมูลจริงมักมี
    หลายแสนแถวแต่มีวันที่ต่างกันแค่หลักสิบ การคำนวณตรง ๆ จะช้าโดยไม่จำเป็น
    """
    dates = pd.DatetimeIndex(timestamps).normalize()
    unique = dates.unique()

    lookup_holiday = {}
    lookup_danger = {}
    lookup_pre = {}
    for ts in unique:
        d = ts.date()
        lookup_holiday[ts] = int(is_holiday(d))
        lookup_danger[ts] = int(is_dangerous_period(d))
        lookup_pre[ts] = int(is_pre_holiday(d))

    return {
        "is_holiday": np.array([lookup_holiday[d] for d in dates], dtype=int),
        "is_dangerous_days": np.array([lookup_danger[d] for d in dates], dtype=int),
        "is_pre_holiday": np.array([lookup_pre[d] for d in dates], dtype=int),
    }


def describe_day(d: date) -> str:
    """คำอธิบายสั้น ๆ ของวันนั้น ใช้แสดงใน dashboard"""
    parts = []
    if is_dangerous_period(d):
        parts.append("ช่วง 7 วันอันตราย")
    if is_holiday(d):
        parts.append("วันหยุดราชการ")
    elif is_pre_holiday(d):
        parts.append("วันก่อนหยุดยาว")
    if d.weekday() >= 5 and not parts:
        parts.append("วันหยุดสุดสัปดาห์")
    return " · ".join(parts) if parts else "วันทำงานปกติ"
