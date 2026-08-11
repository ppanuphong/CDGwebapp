"""อธิบายว่าทำไมจุดหนึ่งถึงเสี่ยง ด้วย SHAP

SHAP คืออะไร (อธิบายแบบสั้นที่สุด): มันแจกแจงว่าคำทำนายของโมเดลถูก "ดัน"
ขึ้นหรือลงด้วยปัจจัยไหนบ้าง และมากแค่ไหน ผลรวมของทุกปัจจัยบวกค่าฐาน
จะเท่ากับคำทำนายจริงพอดี จึงตรวจสอบย้อนกลับได้เสมอ

ไฟล์นี้ทำสองอย่าง
  1. กราฟภาพรวม — ปัจจัยไหนสำคัญที่สุดสำหรับทั้งประเทศ
  2. คำอธิบายรายจุด — "จุดนี้ได้ 78 คะแนนเพราะฝนตก + เป็นทางโค้ง + เป็นช่วงกลางคืน"
     พร้อมบอกว่าถ้าไม่มีปัจจัยนั้นคะแนนจะลดเหลือเท่าไร
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from ..config import PATHS
from ..features.schema import FEATURE_LABELS_EN, FEATURE_LABELS_TH, FEATURE_UNITS_TH
from .bundle import ModelBundle


def build_explainer(bundle: ModelBundle):
    """สร้างตัวคำนวณ SHAP สำหรับโมเดลต้นไม้ (เร็วกว่าแบบทั่วไปมาก)"""
    import shap

    return shap.TreeExplainer(bundle.model)


def _shap_matrix(explainer, X: pd.DataFrame) -> np.ndarray:
    """ดึงค่า SHAP ออกมาเป็นเมทริกซ์ (แถว × ฟีเจอร์)

    รูปแบบผลลัพธ์ของ shap ต่างกันไปตามเวอร์ชันและชนิดโมเดล
    ฟังก์ชันนี้จัดให้เป็นรูปแบบเดียวกันเสมอ
    """
    values = explainer.shap_values(X)
    if isinstance(values, list):
        # โมเดลจำแนกสองกลุ่มบางเวอร์ชันคืนลิสต์ [กลุ่ม0, กลุ่ม1] เราสนใจกลุ่ม 1
        values = values[1] if len(values) > 1 else values[0]
    values = np.asarray(values)
    if values.ndim == 3:
        values = values[:, :, -1]
    return values


def _expected_value(explainer) -> float:
    ev = explainer.expected_value
    if isinstance(ev, (list, np.ndarray)):
        ev = np.asarray(ev).ravel()
        return float(ev[-1])
    return float(ev)


# ---------------------------------------------------------------
# กราฟภาพรวม
# ---------------------------------------------------------------

def save_global_plots(
    bundle: ModelBundle,
    X: pd.DataFrame,
    out_dir: Path | None = None,
    max_samples: int = 4000,
) -> List[Path]:
    """สร้างและบันทึกกราฟ SHAP ภาพรวม

    ``max_samples`` จำกัดจำนวนแถวที่ใช้วาด เพราะ SHAP ช้าเมื่อข้อมูลเป็นแสนแถว
    และการสุ่มมาไม่กี่พันแถวก็ให้ภาพรวมที่เหมือนกัน
    """
    import matplotlib
    matplotlib.use("Agg")  # วาดลงไฟล์อย่างเดียว ไม่ต้องเปิดหน้าต่าง
    import matplotlib.pyplot as plt
    import shap

    out_dir = Path(out_dir) if out_dir else PATHS["plots"]
    out_dir.mkdir(parents=True, exist_ok=True)

    sample = X[bundle.features]
    if len(sample) > max_samples:
        sample = sample.sample(max_samples, random_state=42)

    # ใช้ชื่ออังกฤษในกราฟ เพราะ matplotlib วางสระ/วรรณยุกต์ไทยผิดตำแหน่ง
    # (ดูคำอธิบายเหตุผลเต็มที่ FEATURE_LABELS_EN ใน features/schema.py)
    display = sample.rename(columns=FEATURE_LABELS_EN)

    explainer = build_explainer(bundle)
    values = _shap_matrix(explainer, sample)

    saved: List[Path] = []

    # กราฟที่ 1: beeswarm — เห็นทั้งความสำคัญและทิศทางของแต่ละปัจจัย
    plt.figure(figsize=(10, 8))
    shap.summary_plot(values, display, show=False, max_display=18)
    plt.title("Feature impact on accident risk")
    plt.tight_layout()
    p1 = out_dir / "shap_beeswarm.png"
    plt.savefig(p1, dpi=140, bbox_inches="tight")
    plt.close()
    saved.append(p1)

    # กราฟที่ 2: bar — จัดอันดับความสำคัญเฉลี่ย อ่านง่ายที่สุด
    plt.figure(figsize=(9, 7))
    shap.summary_plot(values, display, plot_type="bar", show=False, max_display=18)
    plt.title("Mean feature importance")
    plt.tight_layout()
    p2 = out_dir / "shap_importance.png"
    plt.savefig(p2, dpi=140, bbox_inches="tight")
    plt.close()
    saved.append(p2)

    return saved


def save_metric_plots(metrics: Dict[str, Any], out_dir: Path | None = None) -> List[Path]:
    """วาดกราฟเส้นปรับเทียบ เพื่อดูว่าความน่าจะเป็นที่ทำนายตรงความจริงแค่ไหน"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir = Path(out_dir) if out_dir else PATHS["plots"]
    out_dir.mkdir(parents=True, exist_ok=True)

    calib = metrics.get("calibration", {})
    if not calib.get("predicted"):
        return []

    plt.figure(figsize=(6, 6))
    plt.plot([0, 1], [0, 1], "--", color="#8e8e93", label="Perfectly calibrated")
    plt.plot(calib["predicted"], calib["actual"], "o-", color="#0a84ff", label="This model")
    plt.xlabel("Predicted probability")
    plt.ylabel("Observed frequency")
    plt.title("Calibration curve")
    plt.legend()
    plt.grid(alpha=0.25)
    plt.tight_layout()
    path = out_dir / "calibration.png"
    plt.savefig(path, dpi=140)
    plt.close()
    return [path]


# ---------------------------------------------------------------
# คำอธิบายรายจุด
# ---------------------------------------------------------------

def _format_value(feature: str, value: float) -> str:
    """จัดรูปแบบค่าฟีเจอร์ให้อ่านเป็นภาษาคน"""
    unit = FEATURE_UNITS_TH.get(feature, "")
    if feature.startswith("is_") or feature == "low_visibility":
        return "ใช่" if value >= 0.5 else "ไม่ใช่"
    if feature in ("hour_sin", "hour_cos"):
        return ""
    if feature == "day_of_week":
        names = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]
        return names[int(value) % 7]
    if abs(value) >= 100:
        return f"{value:,.0f} {unit}".strip()
    return f"{value:,.1f} {unit}".strip()


def explain_rows(
    bundle: ModelBundle,
    X: pd.DataFrame,
    top_k: int = 3,
    explainer=None,
) -> List[List[Dict[str, Any]]]:
    """อธิบายเป็นรายแถวว่าปัจจัยไหนดันคะแนนขึ้นมากที่สุด

    วิธีคิด "คะแนนที่ปัจจัยนี้เพิ่มให้": เอาค่า SHAP ของปัจจัยนั้นออกจากผลรวม
    แล้วคำนวณคะแนนใหม่ ผลต่างคือส่วนที่ปัจจัยนั้นรับผิดชอบ ทำได้ตรงไปตรงมา
    เพราะ SHAP เป็นการแจกแจงแบบบวกกันได้พอดี

    คืนลิสต์ความยาวเท่าจำนวนแถว แต่ละแถวเป็นลิสต์ของปัจจัย top_k อันดับแรก
    """
    explainer = explainer or build_explainer(bundle)
    feats = bundle.features
    Xf = X[feats]

    values = _shap_matrix(explainer, Xf)
    base = _expected_value(explainer)

    logit_full = base + values.sum(axis=1)
    prob_full = _sigmoid(logit_full)
    if bundle.calibrator is not None:
        prob_full = bundle.calibrator.predict(prob_full)
    score_full = bundle.scorer.to_score(prob_full)

    results: List[List[Dict[str, Any]]] = []
    raw_values = Xf.to_numpy(dtype=float)

    for i in range(len(Xf)):
        row = values[i]
        # สนใจเฉพาะปัจจัยที่ "ดันขึ้น" เพราะเรากำลังอธิบายว่าทำไมถึงเสี่ยง
        order = np.argsort(row)[::-1][:top_k]

        items: List[Dict[str, Any]] = []
        for j in order:
            if row[j] <= 0:
                continue
            # คะแนนถ้าตัดปัจจัยนี้ออก
            logit_wo = logit_full[i] - row[j]
            prob_wo = _sigmoid(np.array([logit_wo]))
            if bundle.calibrator is not None:
                prob_wo = bundle.calibrator.predict(prob_wo)
            score_wo = float(bundle.scorer.to_score(prob_wo)[0])

            feature = feats[j]
            items.append(
                {
                    "feature": feature,
                    "label": FEATURE_LABELS_TH.get(feature, feature),
                    "value": float(raw_values[i, j]),
                    "value_text": _format_value(feature, float(raw_values[i, j])),
                    "shap": float(row[j]),
                    "score_impact": round(float(score_full[i]) - score_wo, 1),
                }
            )
        results.append(items)

    return results


def to_thai_sentences(items: List[Dict[str, Any]]) -> List[str]:
    """แปลงผลจาก ``explain_rows`` เป็นข้อความไทยพร้อมแสดง"""
    out = []
    for it in items:
        value = f" ({it['value_text']})" if it["value_text"] else ""
        impact = f" +{it['score_impact']:.0f} คะแนน" if it["score_impact"] > 0 else ""
        out.append(f"{it['label']}{value}{impact}")
    return out


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60, 60)))
