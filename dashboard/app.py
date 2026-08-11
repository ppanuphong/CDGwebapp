"""Dashboard แสดง heatmap จุดเสี่ยงอุบัติเหตุ

เปิดด้วย
    streamlit run dashboard/app.py

สิ่งที่ทำได้
  - ดูจุดเสี่ยงทั่วประเทศหรือเลือกเฉพาะจังหวัด
  - เลื่อน slider สภาพอากาศแล้วเห็นจุดเปลี่ยนสีทันที
  - คลิกจุดบนแผนที่เพื่อดูว่า SHAP บอกว่าทำไมจุดนั้นเสี่ยง
"""
from __future__ import annotations

import sys
from pathlib import Path

# ต้องใส่ path ก่อน import roadrisk เพราะโปรเจกต์ไม่ได้ติดตั้งเป็นแพ็กเกจ
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from roadrisk.config import PATHS, get_settings  # noqa: E402
from roadrisk.ingest.calendar_th import describe_day  # noqa: E402
from roadrisk.serving import RiskService  # noqa: E402

from components.controls import render_sidebar  # noqa: E402
from components.map_view import build_map, nearest_point  # noqa: E402
from components.shap_panel import render_explanation, render_global_plots  # noqa: E402

st.set_page_config(
    page_title="แผนที่ความเสี่ยงอุบัติเหตุทางถนน",
    page_icon="⚠️",
    layout="wide",
)


@st.cache_resource(show_spinner="กำลังโหลดโมเดล ...")
def load_service() -> RiskService:
    """โหลดโมเดลครั้งเดียวแล้วใช้ซ้ำทุกครั้งที่หน้าเว็บรีเฟรช

    Streamlit รันสคริปต์ใหม่ทั้งไฟล์ทุกครั้งที่ผู้ใช้ขยับ slider
    ถ้าไม่ cache ไว้จะโหลดโมเดลใหม่ทุกครั้งจนใช้งานไม่ได้
    """
    return RiskService.load(get_settings())


@st.cache_data(show_spinner=False)
def compute_scores(_service: RiskService, province, when, weather, limit: int) -> pd.DataFrame:
    """คำนวณคะแนนตามเงื่อนไขที่เลือก

    ขีดล่างหน้า ``_service`` บอก Streamlit ว่าอย่าพยายาม hash ตัวนี้
    ส่วนพารามิเตอร์ที่เหลือถูกใช้เป็นกุญแจ cache — เลื่อน slider กลับไปค่าเดิม
    จะได้ผลลัพธ์ทันทีโดยไม่ต้องคำนวณซ้ำ
    """
    points = _service.points
    if province:
        points = points[points["province"] == province].reset_index(drop=True)
        if points.empty:
            return pd.DataFrame()

    return _service.score_points(points=points, when=when, weather=dict(weather), limit=limit)


def main() -> None:
    st.title("แผนที่ความเสี่ยงอุบัติเหตุทางถนน")

    try:
        service = load_service()
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.info("เปิดเทอร์มินัลแล้วรัน `make train` (หรือ `python scripts/run_train.py`) จากนั้นรีเฟรชหน้านี้")
        return

    provinces = sorted(service.points["province"].dropna().unique().tolist())
    opts = render_sidebar(provinces)

    # cache ต้องการค่าที่ hash ได้ จึงแปลง dict เป็น tuple ของคู่ค่า
    weather_key = tuple(sorted(opts["weather"].items()))
    df = compute_scores(service, opts["province"], opts["when"], weather_key, opts["max_points"])

    if opts["min_score"] > 0 and not df.empty:
        df = df[df["score"] >= opts["min_score"]]

    # ---------- แถบสรุปด้านบน ----------
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("จุดที่แสดง", f"{len(df):,}")
    c2.metric("จุดระดับอันตราย", f"{int((df['score'] >= 75).sum()):,}" if not df.empty else "0")
    c3.metric("คะแนนเฉลี่ย", f"{df['score'].mean():.1f}" if not df.empty else "—")
    c4.metric("คะแนนสูงสุด", f"{df['score'].max():.0f}" if not df.empty else "—")

    st.caption(
        f"คำนวณ ณ {opts['when'].strftime('%d/%m/%Y %H:%M')} น. · {describe_day(opts['when'].date())} · "
        f"ฝน {opts['weather']['rain_mm']:.1f} มม. · "
        f"ทัศนวิสัย {opts['weather']['visibility_m']/1000:.1f} กม. · "
        f"{opts['weather']['temperature_c']:.0f}°C"
    )

    tab_map, tab_table, tab_model = st.tabs(["แผนที่", "ตารางจุดเสี่ยง", "คุณภาพโมเดล"])

    # ---------- แท็บแผนที่ ----------
    with tab_map:
        left, right = st.columns([3, 2])

        with left:
            zoom = 6 if opts["province"] is None else 9
            fmap = build_map(
                df,
                show_heatmap=opts["show_heatmap"],
                show_markers=opts["show_markers"],
                zoom=zoom,
            )
            clicked = st_folium(fmap, height=620, width=None, returned_objects=["last_object_clicked"])

        with right:
            st.subheader("เหตุผลของจุดที่เลือก")
            picked = None
            if clicked and clicked.get("last_object_clicked"):
                pos = clicked["last_object_clicked"]
                picked = nearest_point(df, pos["lat"], pos["lng"])

            if picked is None:
                st.info("คลิกจุดบนแผนที่เพื่อดูว่าทำไมจุดนั้นถึงเสี่ยง")
                if not df.empty:
                    st.markdown("**5 จุดที่เสี่ยงที่สุดตอนนี้**")
                    top = df.head(5)[["road_name", "province", "score", "level_label"]]
                    top.columns = ["ถนน", "จังหวัด", "คะแนน", "ระดับ"]
                    st.dataframe(top, hide_index=True, use_container_width=True)
            else:
                with st.spinner("กำลังคำนวณ SHAP ..."):
                    try:
                        result = service.explain_point(
                            picked["point_id"], when=opts["when"], weather=opts["weather"]
                        )
                        render_explanation(result)
                    except Exception as exc:
                        st.error(f"อธิบายไม่สำเร็จ: {type(exc).__name__}: {exc}")

    # ---------- แท็บตาราง ----------
    with tab_table:
        if df.empty:
            st.info("ไม่มีจุดที่ตรงกับเงื่อนไข")
        else:
            table = df[["road_name", "province", "score", "level_label", "probability", "lat", "lon"]].copy()
            table.columns = ["ถนน", "จังหวัด", "คะแนน", "ระดับ", "โอกาสเกิด", "ละติจูด", "ลองจิจูด"]
            st.dataframe(table, hide_index=True, use_container_width=True, height=560)
            st.download_button(
                "ดาวน์โหลดเป็น CSV",
                data=table.to_csv(index=False).encode("utf-8-sig"),
                file_name="risk_points.csv",
                mime="text/csv",
            )

    # ---------- แท็บคุณภาพโมเดล ----------
    with tab_model:
        metrics = service.bundle.metrics
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("ROC-AUC", f"{metrics.get('roc_auc', 0):.3f}")
        m2.metric("PR-AUC", f"{metrics.get('pr_auc', 0):.3f}")
        m3.metric("Accuracy", f"{metrics.get('accuracy', 0):.3f}")
        m4.metric("อัลกอริทึม", service.bundle.algorithm)

        st.caption(
            f"เทรนเมื่อ {service.bundle.trained_at} · แบ่งชุดทดสอบตาม "
            f"{metrics.get('group_split_by', '-')} · ใช้ {metrics.get('n_features', 0)} ฟีเจอร์"
        )
        st.warning(
            "ข้อควรระวัง: มิติเวลาของข้อมูลฝึกสอนเป็นข้อมูลสังเคราะห์ "
            "(ข้อมูลเปิดที่หาได้บอกแค่ว่าจุดไหนเสี่ยง ไม่ได้บอกว่าเกิดตอนกี่โมง) "
            "ผลลัพธ์จึงใช้สาธิตแนวคิดได้ แต่ยังไม่ควรใช้ตัดสินใจเชิงนโยบายจริง"
        )

        render_global_plots(PATHS["plots"])


if __name__ == "__main__":
    main()
