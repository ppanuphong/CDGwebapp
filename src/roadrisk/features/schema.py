"""นิยามคอลัมน์กลางของระบบ

ไฟล์นี้คือ "สัญญา" ระหว่างทุกส่วน: ตัวดึงข้อมูล ตัวเทรนโมเดล API และ dashboard
ต่างอ้างอิงชื่อคอลัมน์จากที่นี่ที่เดียว ถ้าจะเพิ่มฟีเจอร์ใหม่ให้แก้ไฟล์นี้ก่อน
"""
from __future__ import annotations

from typing import Dict, List

# ---------------------------------------------------------------
# คอลัมน์ระบุตัวตนของจุด (ไม่ได้ป้อนเข้าโมเดล ใช้อ้างอิงและแสดงผล)
# ---------------------------------------------------------------
ID_COLUMNS: List[str] = [
    "point_id",     # รหัสช่วงถนน
    "lat",
    "lon",
    "road_name",
    "province",
    "timestamp",
]

# ---------------------------------------------------------------
# ฟีเจอร์ที่ป้อนเข้าโมเดล แยกตามกลุ่มเพื่อให้อ่านผล SHAP ง่าย
# ---------------------------------------------------------------
WEATHER_FEATURES: List[str] = [
    "rain_mm",           # ปริมาณฝนในชั่วโมงนั้น (มม.)
    "rain_3h_mm",        # ฝนสะสม 3 ชั่วโมงย้อนหลัง — ถนนลื่นค้างแม้ฝนหยุดแล้ว
    "temperature_c",
    "visibility_m",      # ทัศนวิสัย (เมตร)
    "wind_kmh",
    "is_raining",        # ฝนตกหรือไม่ (0/1)
    "low_visibility",    # ทัศนวิสัยต่ำกว่า 2 กม. หรือไม่ (0/1)
]

ROAD_FEATURES: List[str] = [
    "highway_rank",      # ระดับถนน 1=รอง ... 4=มอเตอร์เวย์ (แปลงจากข้อความเป็นตัวเลข)
    "lanes",
    "speed_limit",
    "curvature",         # องศาที่เลี้ยวสะสมต่อ 100 เมตร
    "junction_count",    # จำนวนทางแยกในรัศมี 200 เมตร
    "is_oneway",
    "is_intersection",
]

TIME_FEATURES: List[str] = [
    "hour_sin",          # แปลงชั่วโมงเป็นวงกลม เพื่อให้ 23 นาฬิกาใกล้กับ 0 นาฬิกา
    "hour_cos",
    "day_of_week",
    "is_weekend",
    "is_night",          # 19:00-05:00
    "is_rush_hour",      # 07:00-09:00 และ 16:00-19:00
]

CALENDAR_FEATURES: List[str] = [
    "is_holiday",           # วันหยุดราชการไทย
    "is_dangerous_days",    # ช่วง 7 วันอันตราย (ปีใหม่ / สงกรานต์)
    "is_pre_holiday",       # วันก่อนวันหยุดยาว คนเดินทางออกต่างจังหวัด
]

HISTORY_FEATURES: List[str] = [
    "hist_injured",      # ยอดผู้บาดเจ็บในอดีตของช่วงถนนนี้ (จากข้อมูลจริง)
    "hist_killed",       # ยอดผู้เสียชีวิตในอดีต
    "hist_risk_prior",   # คะแนนความเสี่ยงเชิงพื้นที่ที่คำนวณจากสองค่าข้างบน
]

FEATURE_COLUMNS: List[str] = (
    WEATHER_FEATURES + ROAD_FEATURES + TIME_FEATURES + CALENDAR_FEATURES + HISTORY_FEATURES
)

TARGET_COLUMN = "accident"

# ---------------------------------------------------------------
# ชื่อภาษาไทยของแต่ละฟีเจอร์ ใช้แสดงผลใน dashboard และคำอธิบาย SHAP
# ---------------------------------------------------------------
FEATURE_LABELS_TH: Dict[str, str] = {
    "rain_mm": "ปริมาณฝน",
    "rain_3h_mm": "ฝนสะสม 3 ชั่วโมง",
    "temperature_c": "อุณหภูมิ",
    "visibility_m": "ทัศนวิสัย",
    "wind_kmh": "ความเร็วลม",
    "is_raining": "กำลังมีฝนตก",
    "low_visibility": "ทัศนวิสัยต่ำ",
    "highway_rank": "ระดับความสำคัญของถนน",
    "lanes": "จำนวนเลน",
    "speed_limit": "ความเร็วจำกัด",
    "curvature": "ความโค้งของถนน",
    "junction_count": "จำนวนทางแยกใกล้เคียง",
    "is_oneway": "ถนนเดินรถทางเดียว",
    "is_intersection": "อยู่บริเวณทางแยก",
    "hour_sin": "ช่วงเวลาของวัน",
    "hour_cos": "ช่วงเวลาของวัน",
    "day_of_week": "วันในสัปดาห์",
    "is_weekend": "วันหยุดสุดสัปดาห์",
    "is_night": "ช่วงกลางคืน",
    "is_rush_hour": "ชั่วโมงเร่งด่วน",
    "is_holiday": "วันหยุดราชการ",
    "is_dangerous_days": "ช่วง 7 วันอันตราย",
    "is_pre_holiday": "วันก่อนหยุดยาว",
    "hist_injured": "สถิติผู้บาดเจ็บในอดีต",
    "hist_killed": "สถิติผู้เสียชีวิตในอดีต",
    "hist_risk_prior": "ประวัติความเสี่ยงของจุดนี้",
}

# ชื่อภาษาอังกฤษ ใช้เฉพาะกับกราฟที่วาดด้วย matplotlib
#
# ทำไมไม่ใช้ภาษาไทยในกราฟ: matplotlib ไม่รองรับการจัดวางอักขระเชิงซ้อน
# (complex text shaping) สระบน สระล่าง และวรรณยุกต์ของไทยจะลอยผิดตำแหน่ง
# เช่น "ความเร็วจำกัด" กลายเป็น "ความเรว็จำกัด" อ่านได้แต่ดูผิดชัดเจน
# ส่วนคำอธิบายภาษาไทยยังแสดงครบใน dashboard และ API เพราะเบราว์เซอร์จัดวางถูกต้อง
FEATURE_LABELS_EN: Dict[str, str] = {
    "rain_mm": "Rainfall",
    "rain_3h_mm": "Rain (3h total)",
    "temperature_c": "Temperature",
    "visibility_m": "Visibility",
    "wind_kmh": "Wind speed",
    "is_raining": "Currently raining",
    "low_visibility": "Low visibility",
    "highway_rank": "Road class",
    "lanes": "Lane count",
    "speed_limit": "Speed limit",
    "curvature": "Road curvature",
    "junction_count": "Nearby junctions",
    "is_oneway": "One-way road",
    "is_intersection": "At intersection",
    "hour_sin": "Time of day (sin)",
    "hour_cos": "Time of day (cos)",
    "day_of_week": "Day of week",
    "is_weekend": "Weekend",
    "is_night": "Night time",
    "is_rush_hour": "Rush hour",
    "is_holiday": "Public holiday",
    "is_dangerous_days": "7 dangerous days",
    "is_pre_holiday": "Day before long holiday",
    "hist_injured": "Past injuries",
    "hist_killed": "Past fatalities",
    "hist_risk_prior": "Historical risk of location",
}

# หน่วยของแต่ละฟีเจอร์ ใช้ประกอบข้อความอธิบาย เช่น "ปริมาณฝน 8 มม."
FEATURE_UNITS_TH: Dict[str, str] = {
    "rain_mm": "มม.",
    "rain_3h_mm": "มม.",
    "temperature_c": "°C",
    "visibility_m": "ม.",
    "wind_kmh": "กม./ชม.",
    "speed_limit": "กม./ชม.",
    "curvature": "°/100ม.",
    "junction_count": "แยก",
    "lanes": "เลน",
}

# ---------------------------------------------------------------
# แปลงประเภทถนนของ OpenStreetMap เป็นตัวเลข
# ตัวเลขสูง = ถนนใหญ่ ความเร็วสูง ปริมาณรถมาก
# ---------------------------------------------------------------
HIGHWAY_RANK: Dict[str, int] = {
    "motorway": 6,
    "motorway_link": 5,
    "trunk": 5,
    "trunk_link": 4,
    "primary": 4,
    "primary_link": 3,
    "secondary": 3,
    "secondary_link": 2,
    "tertiary": 2,
    "residential": 1,
    "unclassified": 1,
    "service": 1,
}

# ค่าประมาณความเร็วจำกัด (กม./ชม.) เมื่อ OSM ไม่ได้ระบุไว้
DEFAULT_SPEED_BY_RANK: Dict[int, int] = {6: 120, 5: 100, 4: 90, 3: 80, 2: 60, 1: 50}


def highway_rank(value: str) -> int:
    """แปลงข้อความประเภทถนนเป็นตัวเลข ถ้าไม่รู้จักให้ถือว่าเป็นถนนเล็ก"""
    if not value:
        return 1
    return HIGHWAY_RANK.get(str(value).lower().strip(), 1)


# ---------------------------------------------------------------
# schema กลางของข้อมูลอุบัติเหตุที่ดึงมาจากแหล่งภายนอก
# ตัว normalizer ใน ingest/accidents.py จะแปลงทุกแหล่งให้ออกมาหน้าตาแบบนี้
# ---------------------------------------------------------------
ACCIDENT_COLUMNS: List[str] = [
    "lat",
    "lon",
    "year",
    "injured",
    "killed",
    "province",
    "district",
    "road_name",
    "source",
]

# ชื่อคอลัมน์ภาษาไทยที่พบจริงในไฟล์จาก data.go.th แต่ละจังหวัดเขียนไม่เหมือนกัน
# ฝั่งซ้ายคือชื่อกลางของเรา ฝั่งขวาคือคำที่เคยเจอ (เทียบแบบไม่สนตัวพิมพ์และช่องว่าง)
COLUMN_ALIASES: Dict[str, List[str]] = {
    "lat": ["ละติจูด", "latitude", "lat", "พิกัดละติจูด", "y", "เส้นรุ้ง"],
    "lon": ["ลองจิจูด", "longitude", "lon", "lng", "พิกัดลองจิจูด", "x", "เส้นแวง"],
    "year": ["ปี พศ", "ปีพศ", "ปี", "year", "ปีงบประมาณ", "พ.ศ."],
    "injured": ["เจ็บ", "ผู้บาดเจ็บ", "บาดเจ็บ", "injured", "จำนวนผู้บาดเจ็บ"],
    "killed": ["ตาย", "เสียชีวิต", "ผู้เสียชีวิต", "killed", "death", "จำนวนผู้เสียชีวิต"],
    "province": ["จังหวัด", "province"],
    "district": ["อำเภอ", "เขต", "district", "อ."],
    "road_name": ["สถานที่", "ชื่อถนน", "ถนน", "road", "location", "บริเวณ", "จุดเสี่ยง"],
}
