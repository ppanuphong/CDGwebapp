"""แปลงผลทำนายของโมเดลเป็น "Dynamic Risk Score" 0-100

ทำไมต้องแปลง? เพราะความน่าจะเป็นดิบที่โมเดลให้มามักเป็นเลขเล็กมาก
(อุบัติเหตุเป็นเหตุการณ์ที่เกิดยาก ค่าราว 0.01-0.08) ถ้าเอาไปคูณ 100 ตรง ๆ
ทุกจุดจะได้คะแนน 1-8 หมด แยกไม่ออกว่าจุดไหนอันตรายกว่ากัน

วิธีที่ใช้คือสองขั้น
  1. Calibration — ปรับความน่าจะเป็นให้ตรงความจริง (ทำนาย 0.05 แล้วต้องเกิดจริง ~5%)
  2. Percentile mapping — เทียบกับ "การกระจายอ้างอิง" ที่บันทึกไว้ตอนเทรน
     ว่าค่านี้สูงกว่ากี่เปอร์เซ็นต์ของสถานการณ์ทั้งหมดที่เคยเห็น

ข้อสำคัญ: การกระจายอ้างอิงถูกตรึงไว้ตั้งแต่ตอนเทรน ไม่ได้คำนวณใหม่ทุกครั้ง
จึงทำให้คะแนน "ขยับตามสถานการณ์" ได้จริง — ฝนตกทั้งประเทศแล้วคะแนนทุกจุดสูงขึ้นพร้อมกัน
ถ้าคำนวณใหม่ทุกครั้งจะมีจุดครึ่งหนึ่งได้คะแนนเกิน 50 เสมอ ซึ่งไม่มีประโยชน์
"""
from __future__ import annotations

from typing import Any, Dict, Sequence

import numpy as np


class RiskScorer:
    """แปลงความน่าจะเป็น -> คะแนน 0-100 และบอกระดับความเสี่ยง"""

    def __init__(self, reference_probs: Sequence[float], levels: Sequence[Dict[str, Any]] | None = None):
        ref = np.asarray(reference_probs, dtype=float)
        ref = ref[np.isfinite(ref)]
        if ref.size == 0:
            raise ValueError("reference_probs ว่าง — ต้องมีค่าจากตอนเทรนอย่างน้อยหนึ่งค่า")
        # เก็บแบบเรียงลำดับไว้ เพื่อใช้ searchsorted ซึ่งเร็วมากแม้มีเป็นล้านค่า
        self.reference = np.sort(ref)
        self.levels = list(levels) if levels else _DEFAULT_LEVELS

    def to_score(self, probs) -> np.ndarray:
        """แปลงความน่าจะเป็นเป็นคะแนน 0-100

        ค่าที่ได้เรียงลำดับตรงกับความน่าจะเป็นเสมอ (โอกาสสูงกว่า = คะแนนสูงกว่า)
        """
        p = np.asarray(probs, dtype=float).ravel()
        # หาว่าค่านี้แทรกอยู่ตำแหน่งที่เท่าไรของการกระจายอ้างอิง
        rank = np.searchsorted(self.reference, p, side="right")
        percentile = rank / len(self.reference)
        return np.clip(np.round(percentile * 100.0), 0.0, 100.0)

    def level_of(self, score: float) -> Dict[str, Any]:
        """แปลงคะแนนเป็นระดับ (ปลอดภัย / เฝ้าระวัง / เสี่ยง / อันตราย)"""
        for lv in self.levels:
            if lv["min"] <= score <= lv["max"]:
                return lv
        return self.levels[-1]

    def annotate(self, probs) -> list:
        """คืนรายการ dict ที่มีทั้งคะแนน ระดับ และสี พร้อมใช้แสดงผลทันที"""
        scores = self.to_score(probs)
        out = []
        for s in scores:
            lv = self.level_of(float(s))
            out.append(
                {
                    "score": float(s),
                    "level": lv["key"],
                    "level_label": lv["label"],
                    "color": lv["color"],
                }
            )
        return out

    def to_dict(self) -> Dict[str, Any]:
        """ย่อให้เก็บลงไฟล์โมเดลได้

        สุ่มเก็บแค่ 20,000 ค่าก็พอ — เปอร์เซ็นไทล์ที่ได้ต่างจากการเก็บทั้งหมด
        ไม่ถึง 0.5 คะแนน แต่ไฟล์เล็กลงมาก
        """
        ref = self.reference
        if ref.size > 20000:
            idx = np.linspace(0, ref.size - 1, 20000).astype(int)
            ref = ref[idx]
        return {"reference_probs": ref.tolist(), "levels": self.levels}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RiskScorer":
        return cls(data["reference_probs"], data.get("levels"))


# ระดับความเสี่ยงเริ่มต้น (ตรงกับที่กำหนดใน config/settings.yaml)
_DEFAULT_LEVELS = [
    {"min": 0, "max": 24, "key": "safe", "label": "ปลอดภัย", "color": "#30d158"},
    {"min": 25, "max": 49, "key": "watch", "label": "เฝ้าระวัง", "color": "#ffd60a"},
    {"min": 50, "max": 74, "key": "risky", "label": "เสี่ยง", "color": "#ff9f0a"},
    {"min": 75, "max": 100, "key": "danger", "label": "อันตราย", "color": "#ff3b30"},
]
