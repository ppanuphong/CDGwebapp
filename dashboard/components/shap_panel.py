"""แผงอธิบายเหตุผลจาก SHAP"""
from __future__ import annotations

from typing import Any, Dict, List

import streamlit as st


def render_explanation(result: Dict[str, Any]) -> None:
    """แสดงว่าจุดที่เลือกได้คะแนนเท่าไร และเพราะปัจจัยอะไร"""
    st.markdown(f"### {result.get('road_name') or 'จุดที่เลือก'}")

    col1, col2 = st.columns(2)
    col1.metric("คะแนนความเสี่ยง", f"{result['score']:.0f}", result["level_label"])
    col2.metric("โอกาสเกิดอุบัติเหตุ", f"{result['probability']*100:.2f}%")

    st.caption(
        f"{result.get('province', '')} · เวลา {result['at'].replace('T', ' ')} · {result.get('day_context', '')}"
    )

    factors: List[Dict[str, Any]] = result.get("factors", [])
    if not factors:
        st.info("ไม่มีปัจจัยใดดันคะแนนขึ้นอย่างชัดเจน — จุดนี้เสี่ยงตามค่าพื้นฐานเท่านั้น")
        return

    st.markdown("**ปัจจัยที่ทำให้จุดนี้เสี่ยง**")

    # หาค่าสูงสุดไว้ทำสเกลของแถบ เพื่อให้เทียบสัดส่วนกันได้ด้วยสายตา
    max_impact = max((abs(f["score_impact"]) for f in factors), default=1.0) or 1.0

    for f in factors:
        value = f" — {f['value_text']}" if f["value_text"] else ""
        st.markdown(f"**{f['label']}**{value}")
        st.progress(min(abs(f["score_impact"]) / max_impact, 1.0))
        st.caption(f"ดันคะแนนขึ้น {f['score_impact']:+.1f} คะแนน (ค่า SHAP {f['shap']:+.3f})")

    with st.expander("อ่านค่า SHAP อย่างไร"):
        st.markdown(
            """
            SHAP แจกแจงคำทำนายออกเป็นส่วน ๆ ว่าปัจจัยไหนดันขึ้นหรือดึงลงเท่าไร
            ผลรวมของทุกปัจจัยบวกค่าฐานจะเท่ากับคำทำนายจริงพอดี จึงตรวจย้อนกลับได้เสมอ

            ตัวเลข **"ดันคะแนนขึ้น N คะแนน"** คำนวณโดยลองตัดปัจจัยนั้นออกจากผลรวม
            แล้วดูว่าคะแนน 0-100 ลดลงเท่าไร — อ่านได้ตรงตัวว่า "ถ้าไม่มีปัจจัยนี้
            จุดนี้จะปลอดภัยขึ้นเท่าไร"
            """
        )


def render_global_plots(plot_dir) -> None:
    """แสดงกราฟ SHAP ภาพรวมที่สร้างไว้ตอนเทรน"""
    from pathlib import Path

    plot_dir = Path(plot_dir)
    beeswarm = plot_dir / "shap_beeswarm.png"
    importance = plot_dir / "shap_importance.png"
    calibration = plot_dir / "calibration.png"

    if not any(p.exists() for p in (beeswarm, importance, calibration)):
        st.info("ยังไม่มีกราฟ SHAP — รัน `make train` เพื่อสร้าง")
        return

    if importance.exists():
        st.image(str(importance), caption="อันดับความสำคัญของแต่ละปัจจัยโดยรวม", use_container_width=True)
    if beeswarm.exists():
        st.image(str(beeswarm), caption="ทิศทางและขนาดของผลกระทบรายตัวอย่าง", use_container_width=True)
    if calibration.exists():
        st.image(str(calibration), caption="ความน่าจะเป็นที่ทำนายตรงกับความจริงแค่ไหน", use_container_width=True)
