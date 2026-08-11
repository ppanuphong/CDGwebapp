"""แถบควบคุมด้านซ้ายของ dashboard

รวมทุก slider และตัวเลือกไว้ที่นี่ เพื่อให้ app.py อ่านง่ายและเห็นภาพรวมได้เร็ว
"""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Dict, List

import streamlit as st

# ค่าที่ใช้บ่อยสำหรับปุ่มลัด "จำลองสถานการณ์"
SCENARIOS: Dict[str, Dict[str, Any]] = {
    "ปกติ ฟ้าใส": {"rain_mm": 0.0, "visibility_m": 20000.0, "temperature_c": 31.0},
    "ฝนตกปรอย": {"rain_mm": 2.0, "visibility_m": 12000.0, "temperature_c": 28.0},
    "ฝนตกหนัก": {"rain_mm": 15.0, "visibility_m": 3000.0, "temperature_c": 26.0},
    "หมอกลงจัด": {"rain_mm": 0.0, "visibility_m": 800.0, "temperature_c": 22.0},
    "พายุ": {"rain_mm": 35.0, "visibility_m": 500.0, "temperature_c": 24.0},
}


def render_sidebar(provinces: List[str]) -> Dict[str, Any]:
    """วาดแถบควบคุมและคืนค่าที่ผู้ใช้เลือกทั้งหมดเป็น dict เดียว"""
    st.sidebar.title("ตั้งค่าการจำลอง")

    # ---------- พื้นที่ ----------
    st.sidebar.subheader("พื้นที่")
    options = ["ทั้งประเทศ"] + sorted(provinces)
    province = st.sidebar.selectbox("จังหวัด", options, index=0)

    # ---------- สภาพอากาศ ----------
    st.sidebar.subheader("สภาพอากาศ")
    st.sidebar.caption("เลื่อนแล้วดูจุดเสี่ยงเปลี่ยนสีทันที")

    scenario = st.sidebar.selectbox("สถานการณ์สำเร็จรูป", ["กำหนดเอง"] + list(SCENARIOS.keys()))
    preset = SCENARIOS.get(scenario, {})

    rain_mm = st.sidebar.slider(
        "ปริมาณฝน (มม./ชม.)",
        min_value=0.0,
        max_value=50.0,
        value=float(preset.get("rain_mm", 0.0)),
        step=0.5,
        help="ฝนทำให้ถนนลื่นและระยะเบรกยาวขึ้น เป็นปัจจัยที่มีน้ำหนักสูงมาก",
    )
    visibility_km = st.sidebar.slider(
        "ทัศนวิสัย (กม.)",
        min_value=0.1,
        max_value=30.0,
        value=float(preset.get("visibility_m", 20000.0)) / 1000.0,
        step=0.1,
        help="ต่ำกว่า 2 กม. ถือว่าทัศนวิสัยต่ำ มักเกิดจากฝนหนักหรือหมอก",
    )
    temperature_c = st.sidebar.slider(
        "อุณหภูมิ (°C)",
        min_value=10.0,
        max_value=45.0,
        value=float(preset.get("temperature_c", 30.0)),
        step=0.5,
    )

    # ---------- เวลา ----------
    st.sidebar.subheader("ช่วงเวลา")
    now = datetime.now()
    picked_date: date = st.sidebar.date_input("วันที่", value=now.date())
    hour = st.sidebar.slider(
        "ชั่วโมง",
        min_value=0,
        max_value=23,
        value=now.hour,
        help="กลางคืนและชั่วโมงเร่งด่วนมีความเสี่ยงสูงกว่าช่วงอื่น",
    )
    when = datetime.combine(picked_date, time(hour=hour))

    # ---------- การแสดงผล ----------
    st.sidebar.subheader("การแสดงผล")
    min_score = st.sidebar.slider("แสดงเฉพาะคะแนนตั้งแต่", 0, 100, 0, step=5)
    max_points = st.sidebar.slider("จำนวนจุดสูงสุดบนแผนที่", 100, 3000, 800, step=100)
    show_heatmap = st.sidebar.checkbox("แสดง heatmap", value=True)
    show_markers = st.sidebar.checkbox("แสดงหมุดรายจุด", value=True)

    return {
        "province": None if province == "ทั้งประเทศ" else province,
        "weather": {
            "rain_mm": rain_mm,
            "rain_3h_mm": rain_mm * 2.0,
            "visibility_m": visibility_km * 1000.0,
            "temperature_c": temperature_c,
        },
        "when": when,
        "min_score": min_score,
        "max_points": max_points,
        "show_heatmap": show_heatmap,
        "show_markers": show_markers,
    }
