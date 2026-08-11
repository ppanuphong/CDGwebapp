"""แผนที่ heatmap จุดเสี่ยงด้วย Folium"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import folium
import pandas as pd
from folium.plugins import HeatMap

# ไล่สีของ heatmap: เขียว -> เหลือง -> ส้ม -> แดง ตามคะแนนความเสี่ยง
HEAT_GRADIENT: Dict[float, str] = {
    0.0: "#1a9850",
    0.35: "#ffd60a",
    0.6: "#ff9f0a",
    0.85: "#ff3b30",
    1.0: "#8b0000",
}

# กึ่งกลางประเทศไทยโดยประมาณ ใช้เมื่อไม่มีข้อมูลให้ซูม
THAILAND_CENTER = (13.5, 100.9)


def _marker_radius(score: float) -> float:
    """จุดที่เสี่ยงกว่าให้วงใหญ่กว่า เพื่อให้สะดุดตาแม้ซูมออก"""
    return 3.0 + (score / 100.0) * 7.0


def build_map(
    df: pd.DataFrame,
    show_heatmap: bool = True,
    show_markers: bool = True,
    center: Optional[Tuple[float, float]] = None,
    zoom: int = 6,
) -> folium.Map:
    """สร้างแผนที่พร้อมชั้นข้อมูลความเสี่ยง

    ``df`` ต้องมีคอลัมน์ lat, lon, score, color, level_label, road_name, point_id
    """
    if center is None:
        center = (float(df["lat"].mean()), float(df["lon"].mean())) if not df.empty else THAILAND_CENTER

    fmap = folium.Map(
        location=list(center),
        zoom_start=zoom,
        tiles="CartoDB positron",   # พื้นหลังสีอ่อน ทำให้สีจุดเสี่ยงเด่นชัด
        control_scale=True,
    )

    if df.empty:
        folium.Marker(
            location=list(THAILAND_CENTER),
            popup="ไม่มีจุดที่ตรงกับเงื่อนไขที่เลือก",
            icon=folium.Icon(color="gray"),
        ).add_to(fmap)
        return fmap

    if show_heatmap:
        # น้ำหนักของแต่ละจุดคือคะแนนที่ปรับให้อยู่ในช่วง 0-1
        heat_data = [
            [float(r.lat), float(r.lon), float(r.score) / 100.0]
            for r in df.itertuples()
        ]
        HeatMap(
            heat_data,
            radius=18,
            blur=22,
            min_opacity=0.25,
            max_zoom=13,
            gradient=HEAT_GRADIENT,
            name="ความหนาแน่นความเสี่ยง",
        ).add_to(fmap)

    if show_markers:
        layer = folium.FeatureGroup(name="จุดเสี่ยงรายจุด")
        for r in df.itertuples():
            tooltip = (
                f"<b>{r.road_name}</b><br>"
                f"คะแนน {r.score:.0f} ({r.level_label})<br>"
                f"<span style='color:#666'>คลิกเพื่อดูเหตุผล</span>"
            )
            folium.CircleMarker(
                location=[float(r.lat), float(r.lon)],
                radius=_marker_radius(float(r.score)),
                color=r.color,
                weight=1,
                fill=True,
                fill_color=r.color,
                fill_opacity=0.75,
                tooltip=tooltip,
                popup=folium.Popup(f"{r.point_id}", max_width=200),
            ).add_to(layer)
        layer.add_to(fmap)

    folium.LayerControl(collapsed=True).add_to(fmap)
    _add_legend(fmap)
    return fmap


def _add_legend(fmap: folium.Map) -> None:
    """คำอธิบายสีมุมล่างขวา — ผู้ดูต้องรู้ว่าสีไหนแปลว่าอะไรโดยไม่ต้องเดา"""
    html = """
    <div style="
        position: fixed; bottom: 28px; right: 18px; z-index: 9999;
        background: rgba(255,255,255,0.94); padding: 10px 14px;
        border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.2);
        font-family: sans-serif; font-size: 12px; line-height: 1.7;">
      <b>ระดับความเสี่ยง</b><br>
      <span style="color:#30d158">&#9679;</span> 0-24 ปลอดภัย<br>
      <span style="color:#ffd60a">&#9679;</span> 25-49 เฝ้าระวัง<br>
      <span style="color:#ff9f0a">&#9679;</span> 50-74 เสี่ยง<br>
      <span style="color:#ff3b30">&#9679;</span> 75-100 อันตราย
    </div>
    """
    fmap.get_root().html.add_child(folium.Element(html))


def nearest_point(df: pd.DataFrame, lat: float, lon: float) -> Optional[Dict[str, Any]]:
    """หาจุดที่ใกล้พิกัดที่คลิกที่สุด

    ใช้แทนการอ่าน id จาก popup โดยตรง เพราะ streamlit-folium คืนพิกัดที่คลิก
    มาเสมอ แต่รูปแบบของ popup เปลี่ยนไปตามเวอร์ชัน
    """
    if df.empty:
        return None
    # ระยะแบบยุคลิดในหน่วยองศาก็พอ เพราะแค่หาว่าจุดไหนใกล้ที่สุด
    d2 = (df["lat"] - lat) ** 2 + (df["lon"] - lon) ** 2
    idx = d2.idxmin()
    return df.loc[idx].to_dict()
