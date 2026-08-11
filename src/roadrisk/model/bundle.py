"""อ่าน/เขียนไฟล์โมเดล

แยกออกมาเป็นไฟล์เล็ก ๆ ต่างหาก เพื่อให้ backend โหลดโมเดลได้โดยไม่ต้อง import
โมดูลฝั่งเทรนซึ่งลากไลบรารีหนัก ๆ อย่าง matplotlib และ shap ตามมาด้วย
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import joblib

from ..config import PATHS
from .score import RiskScorer

MODEL_PATH = PATHS["models"] / "risk_model.pkl"
METRICS_PATH = PATHS["models"] / "metrics.json"


class ModelBundle:
    """รวมทุกอย่างที่ต้องใช้ตอนทำนายไว้ในก้อนเดียว

    เก็บ scaler/calibrator/รายชื่อฟีเจอร์ไว้ด้วยกันแบบนี้ ทำให้มั่นใจว่า
    ตอนใช้งานจริงจะเรียงคอลัมน์เหมือนตอนเทรนเป๊ะ ๆ ซึ่งเป็นสาเหตุอันดับหนึ่ง
    ของบั๊กประเภท "ทำนายได้ผลประหลาด"
    """

    def __init__(
        self,
        model: Any,
        calibrator: Any,
        features: List[str],
        scorer: RiskScorer,
        algorithm: str,
        metrics: Dict[str, Any],
        trained_at: str | None = None,
    ):
        self.model = model
        self.calibrator = calibrator
        self.features = list(features)
        self.scorer = scorer
        self.algorithm = algorithm
        self.metrics = metrics
        self.trained_at = trained_at or datetime.now().isoformat(timespec="seconds")

    def predict_proba(self, X) -> Any:
        """ความน่าจะเป็นที่ผ่านการปรับเทียบแล้ว

        รับ DataFrame ที่มีคอลัมน์ครบตาม ``self.features`` (ลำดับไม่สำคัญ
        เพราะจะถูกจัดเรียงใหม่ให้ตรงกับตอนเทรน)
        """
        raw = self.model.predict_proba(X[self.features])[:, 1]
        if self.calibrator is not None:
            return self.calibrator.predict(raw)
        return raw

    def score(self, X) -> Any:
        """คะแนนความเสี่ยง 0-100"""
        return self.scorer.to_score(self.predict_proba(X))

    def save(self, path: Path | None = None) -> Path:
        path = Path(path) if path else MODEL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model": self.model,
                "calibrator": self.calibrator,
                "features": self.features,
                "scorer": self.scorer.to_dict(),
                "algorithm": self.algorithm,
                "metrics": self.metrics,
                "trained_at": self.trained_at,
            },
            path,
            compress=3,
        )
        return path

    @classmethod
    def load(cls, path: Path | None = None) -> "ModelBundle":
        path = Path(path) if path else MODEL_PATH
        if not path.exists():
            raise FileNotFoundError(
                f"ไม่พบไฟล์โมเดลที่ {path}\nให้รัน `make train` (หรือ python scripts/run_train.py) ก่อน"
            )
        data = joblib.load(path)
        return cls(
            model=data["model"],
            calibrator=data.get("calibrator"),
            features=data["features"],
            scorer=RiskScorer.from_dict(data["scorer"]),
            algorithm=data.get("algorithm", "unknown"),
            metrics=data.get("metrics", {}),
            trained_at=data.get("trained_at"),
        )


def model_exists(path: Path | None = None) -> bool:
    return (Path(path) if path else MODEL_PATH).exists()
