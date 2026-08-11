"""ฟังก์ชันคำนวณเชิงภูมิศาสตร์

ทุกฟังก์ชันในไฟล์นี้ใช้ระบบพิกัดองศา (lat/lon) และคืนระยะทางเป็น "เมตร"
สูตรที่ใช้คือ haversine ซึ่งคิดว่าโลกเป็นทรงกลม คลาดเคลื่อนไม่เกิน ~0.5%
เพียงพอมากสำหรับงานเตือนภัยระดับร้อยเมตร
"""
from __future__ import annotations

import math
from typing import Iterable, List, Sequence, Tuple

import numpy as np

EARTH_RADIUS_M = 6_371_000.0

Coord = Tuple[float, float]  # (lat, lon)


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """ระยะทางระหว่างสองพิกัด หน่วยเมตร"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def haversine_vec(lat1: float, lon1: float, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """คำนวณระยะจากจุดหนึ่งไปยังพิกัดจำนวนมากพร้อมกัน

    ใช้เวอร์ชันนี้เมื่อต้องเทียบกับจุดเป็นหมื่น เพราะเร็วกว่าวนลูปหลายสิบเท่า
    """
    p1 = math.radians(lat1)
    p2 = np.radians(lats)
    dphi = p2 - p1
    dlam = np.radians(lons - lon1)
    a = np.sin(dphi / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """ทิศจากจุดแรกไปจุดที่สอง เป็นองศา 0-360 (0 = ทิศเหนือ, 90 = ตะวันออก)"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlam = math.radians(lon2 - lon1)
    y = math.sin(dlam) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlam)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def bearing_vec(lat1: float, lon1: float, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """เวอร์ชันคำนวณทิศทางทีละหลายจุด"""
    p1 = math.radians(lat1)
    p2 = np.radians(lats)
    dlam = np.radians(lons - lon1)
    y = np.sin(dlam) * np.cos(p2)
    x = math.cos(p1) * np.sin(p2) - math.sin(p1) * np.cos(p2) * np.cos(dlam)
    return (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0


def angle_diff(a: float, b: float) -> float:
    """ผลต่างของมุมสองค่า คืนค่า 0-180 เสมอ (ไม่สนว่าเลี้ยวซ้ายหรือขวา)"""
    return abs((a - b + 540.0) % 360.0 - 180.0)


def angle_diff_vec(a: np.ndarray, b: float) -> np.ndarray:
    return np.abs((a - b + 540.0) % 360.0 - 180.0)


def destination(lat: float, lon: float, bearing_deg: float, meters: float) -> Coord:
    """หาพิกัดปลายทางเมื่อเดินจากจุดตั้งต้นไปตามทิศที่กำหนดเป็นระยะหนึ่ง"""
    d = meters / EARTH_RADIUS_M
    br = math.radians(bearing_deg)
    p1 = math.radians(lat)
    l1 = math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(br))
    l2 = l1 + math.atan2(
        math.sin(br) * math.sin(d) * math.cos(p1),
        math.cos(d) - math.sin(p1) * math.sin(p2),
    )
    return math.degrees(p2), math.degrees(l2)


def in_bbox(lat: float, lon: float, bbox: Sequence[float]) -> bool:
    """อยู่ในกรอบ [lon_min, lat_min, lon_max, lat_max] หรือไม่"""
    lon_min, lat_min, lon_max, lat_max = bbox
    return lat_min <= lat <= lat_max and lon_min <= lon <= lon_max


def snap_to_grid(lat: float, lon: float, step_deg: float) -> Coord:
    """ปัดพิกัดเข้าช่องกริด

    ใช้ตอนขอสภาพอากาศ: จุดถนนหลายพันจุดที่อยู่ใกล้กันจะถูกยุบเหลือช่องเดียว
    ทำให้เรียก API น้อยลงมาก โดยที่สภาพอากาศแทบไม่ต่างกันอยู่แล้ว
    """
    return (round(lat / step_deg) * step_deg, round(lon / step_deg) * step_deg)


def path_length_m(coords: Sequence[Coord]) -> float:
    """ความยาวรวมของเส้นทางที่ประกอบจากหลายพิกัด"""
    return sum(
        haversine(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1])
        for i in range(len(coords) - 1)
    )


def curvature(coords: Sequence[Coord]) -> float:
    """ความโค้งของเส้นถนน = องศาที่เลี้ยวสะสม หารด้วยความยาว (องศาต่อ 100 เมตร)

    ถนนตรงยาวจะได้ค่าใกล้ 0 ส่วนทางโค้งหักศอกจะได้ค่าสูง
    เป็นฟีเจอร์สำคัญเพราะทางโค้งสัมพันธ์กับอุบัติเหตุชัดเจน
    """
    if len(coords) < 3:
        return 0.0
    total_turn = 0.0
    for i in range(len(coords) - 2):
        b1 = bearing(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1])
        b2 = bearing(coords[i + 1][0], coords[i + 1][1], coords[i + 2][0], coords[i + 2][1])
        total_turn += angle_diff(b2, b1)
    length = path_length_m(coords)
    if length <= 0:
        return 0.0
    return total_turn / (length / 100.0)


def split_path(coords: Sequence[Coord], segment_m: float) -> List[List[Coord]]:
    """ตัดเส้นถนนยาว ๆ ออกเป็นช่วงสั้น ๆ ความยาวประมาณ ``segment_m``

    แต่ละช่วงที่ได้จะกลายเป็น "จุดเสี่ยง" หนึ่งจุดในระบบ
    การตัดเป็นช่วงเท่า ๆ กันทำให้เทียบคะแนนระหว่างถนนต่างสายได้อย่างเป็นธรรม
    """
    if len(coords) < 2:
        return []

    segments: List[List[Coord]] = []
    current: List[Coord] = [coords[0]]
    accumulated = 0.0

    for i in range(len(coords) - 1):
        a, b = coords[i], coords[i + 1]
        span = haversine(a[0], a[1], b[0], b[1])

        # ถ้าช่วงเดียวยาวเกินโควตา ให้แทรกจุดกลางเพิ่มจนกว่าจะพอดี
        while accumulated + span >= segment_m:
            remain = segment_m - accumulated
            frac = remain / span if span > 0 else 1.0
            cut = (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)
            current.append(cut)
            segments.append(current)
            current = [cut]
            a = cut
            span = haversine(a[0], a[1], b[0], b[1])
            accumulated = 0.0

        accumulated += span
        current.append(b)

    # เศษที่เหลือ เก็บไว้ถ้ายาวพอควร (สั้นกว่าครึ่งช่วงถือว่าไม่มีนัยสำคัญ)
    if len(current) >= 2 and path_length_m(current) > segment_m * 0.5:
        segments.append(current)

    return segments


def midpoint(coords: Sequence[Coord]) -> Coord:
    """จุดกึ่งกลางของเส้นทาง (ตามระยะทางจริง ไม่ใช่ค่าเฉลี่ยพิกัด)"""
    if not coords:
        raise ValueError("coords ว่าง")
    if len(coords) == 1:
        return coords[0]

    half = path_length_m(coords) / 2.0
    walked = 0.0
    for i in range(len(coords) - 1):
        a, b = coords[i], coords[i + 1]
        span = haversine(a[0], a[1], b[0], b[1])
        if walked + span >= half:
            frac = (half - walked) / span if span > 0 else 0.0
            return (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)
        walked += span
    return coords[-1]


def points_ahead(
    lat: float,
    lon: float,
    heading: float | None,
    lats: np.ndarray,
    lons: np.ndarray,
    radius_m: float,
    cone_deg: float = 75.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """หาจุดที่อยู่ "ข้างหน้า" ผู้ขับขี่

    คืนค่า (ดัชนีของจุดที่เข้าเงื่อนไข, ระยะทางเป็นเมตรของจุดเหล่านั้น)
    เรียงจากใกล้ไปไกล

    เงื่อนไข: อยู่ในรัศมีที่กำหนด และทิศไปยังจุดนั้นต่างจากทิศที่รถมุ่งหน้า
    ไม่เกิน ``cone_deg`` องศา — ถ้าไม่รู้ทิศรถ (heading เป็น None) จะเอาทุกจุดในรัศมี

    ค่าเริ่มต้น 75 องศาเลือกจากการชั่งน้ำหนักสองอย่าง: แคบเกินไปจะพลาดจุดเสี่ยง
    บนถนนที่กำลังจะโค้ง ส่วนกว้างเกินไป (เคยใช้ 100 องศา) จะเตือนถึงจุดที่อยู่
    เกือบตั้งฉากกับทิศทางรถ ซึ่งผู้ขับไม่ได้กำลังมุ่งหน้าไปหาเลย
    """
    if len(lats) == 0:
        return np.array([], dtype=int), np.array([])

    dist = haversine_vec(lat, lon, lats, lons)
    mask = dist <= radius_m

    if heading is not None:
        brg = bearing_vec(lat, lon, lats, lons)
        mask &= angle_diff_vec(brg, heading) <= cone_deg

    idx = np.flatnonzero(mask)
    order = np.argsort(dist[idx])
    idx = idx[order]
    return idx, dist[idx]


def bbox_of(lats: Iterable[float], lons: Iterable[float]) -> List[float]:
    """กรอบพิกัดที่ครอบคลุมทุกจุดที่ให้มา"""
    lats = list(lats)
    lons = list(lons)
    return [min(lons), min(lats), max(lons), max(lats)]
