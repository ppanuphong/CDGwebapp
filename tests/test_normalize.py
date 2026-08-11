"""ทดสอบการแปลงข้อมูลเปิดของไทยให้เป็นรูปแบบมาตรฐาน

กรณีทดสอบทั้งหมดมาจากปัญหาที่พบจริงกับไฟล์จาก data.go.th
"""
from __future__ import annotations

import pandas as pd
import pytest

from roadrisk.ingest.accidents import normalize_columns, normalize_table
from roadrisk.ingest.ckan import decode_bytes, sniff_delimiter


def test_decode_utf8_thai():
    raw = "จังหวัด,จำนวน\nศรีสะเกษ,12\n".encode("utf-8")
    assert "ศรีสะเกษ" in decode_bytes(raw)


def test_decode_cp874_thai():
    """ไฟล์เก่าของหน่วยงานไทยจำนวนมากเข้ารหัสแบบ CP874 ไม่ใช่ UTF-8"""
    text = "ปี พศ,ละติจูด,ลองจิจูด\n2567,15.34,104.16\n"
    raw = text.encode("cp874")

    decoded = decode_bytes(raw)
    assert "ละติจูด" in decoded
    assert "�" not in decoded


def test_utf8_is_not_mistaken_for_cp874():
    """กันการถดถอยของบั๊กที่เคยเจอ

    ถ้าเอาไบต์ UTF-8 ภาษาไทยไปถอดเป็น CP874 จะได้อักษรไทยที่อ่านไม่รู้เรื่อง
    ซึ่ง *มีจำนวนตัวอักษรมากกว่า* ต้นฉบับราวสามเท่า การเลือกรหัสด้วยการนับ
    จำนวนอักษรไทยอย่างเดียวจึงเลือกผิดเสมอ ต้องลอง UTF-8 ก่อนเท่านั้น
    """
    original = "ถนนพระราม 4 ใกล้แยกคลองเตย"
    decoded = decode_bytes(original.encode("utf-8"))

    assert decoded == original
    assert "เธ" not in decoded  # ลายเซ็นของข้อความที่ถอดรหัสผิด


def test_decode_prefers_readable_thai():
    """ถอดรหัสผิดจะได้อักษรขยะ ตัวเลือกที่ถูกต้องมีอักษรไทยมากกว่าเสมอ"""
    text = "สถานที่,อำเภอ,ตำบล\nแยกการช่าง,กันทรลักษ์,กระแชง\n"
    for encoding in ("utf-8", "cp874"):
        decoded = decode_bytes(text.encode(encoding))
        assert "แยกการช่าง" in decoded


def test_sniff_delimiter():
    assert sniff_delimiter("a,b,c\n1,2,3") == ","
    assert sniff_delimiter("a\tb\tc\n1\t2\t3") == "\t"


def test_normalize_columns_thai_headers():
    """ชื่อคอลัมน์ไทยแบบที่พบในไฟล์จังหวัดศรีสะเกษ"""
    df = pd.DataFrame(
        {
            "ปี พศ": [2567],
            "ละติจูด": [15.3402],
            "ลองจิจูด": [104.1645],
            "สถานที่": ["ห้วยทับทัน - อุทุมพร"],
            "อำเภอ": ["เมือง"],
            "เจ็บ": [45],
            "ตาย": [2],
        }
    )
    out = normalize_columns(df)

    for column in ("year", "lat", "lon", "road_name", "district", "injured", "killed"):
        assert column in out.columns, f"ขาดคอลัมน์ {column}"


def test_normalize_columns_english_headers():
    df = pd.DataFrame({"latitude": [13.7], "longitude": [100.5], "province": ["กรุงเทพมหานคร"]})
    out = normalize_columns(df)
    assert {"lat", "lon", "province"}.issubset(out.columns)


def test_normalize_columns_partial_match():
    """ชื่อยาว ๆ ที่มีคำที่รู้จักอยู่ข้างในต้องจับคู่ได้"""
    df = pd.DataFrame({"จำนวนผู้บาดเจ็บ": [3], "จำนวนผู้เสียชีวิต": [1]})
    out = normalize_columns(df)
    assert "injured" in out.columns
    assert "killed" in out.columns


def test_normalize_table_converts_buddhist_year():
    """ปี พ.ศ. 2567 ต้องถูกแปลงเป็น ค.ศ. 2024"""
    df = pd.DataFrame(
        {"ละติจูด": [15.34], "ลองจิจูด": [104.16], "ปี พศ": [2567], "เจ็บ": [10], "ตาย": [1]}
    )
    out = normalize_table(df, source="test")

    assert len(out) == 1
    assert out.iloc[0]["year"] == 2024


def test_normalize_table_drops_points_outside_thailand():
    """พิกัดที่หลุดออกนอกประเทศต้องถูกคัดทิ้ง"""
    df = pd.DataFrame({"lat": [13.7, 35.6, 0.0], "lon": [100.5, 139.7, 0.0]})
    out = normalize_table(df, source="test")

    assert len(out) == 1
    assert out.iloc[0]["lat"] == pytest.approx(13.7)


def test_normalize_table_fixes_swapped_coordinates():
    """บางไฟล์สลับละติจูดกับลองจิจูด ระบบต้องตรวจจับและสลับกลับ"""
    df = pd.DataFrame({"lat": [100.5], "lon": [13.7]})
    out = normalize_table(df, source="test")

    assert len(out) == 1
    assert out.iloc[0]["lat"] == pytest.approx(13.7)
    assert out.iloc[0]["lon"] == pytest.approx(100.5)


def test_normalize_table_handles_numbers_with_commas():
    df = pd.DataFrame({"lat": ["13.7"], "lon": ["100.5"], "เจ็บ": ["1,234"]})
    out = normalize_table(df, source="test")
    assert out.iloc[0]["injured"] == 1234


def test_normalize_table_without_coordinates_returns_empty():
    """ไฟล์ที่มีแค่ยอดรวมรายอำเภอ (ไม่มีพิกัด) ต้องถูกข้ามไปอย่างสงบ"""
    df = pd.DataFrame({"จังหวัด": ["มุกดาหาร"], "ปี": [2562], "จำนวน": [6]})
    out = normalize_table(df, source="test")
    assert out.empty
