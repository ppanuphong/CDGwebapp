"""เทรนโมเดลและสร้างกราฟอธิบายผล

วิธีใช้
    python scripts/run_train.py                  เทรนด้วยค่าใน settings.yaml
    python scripts/run_train.py --algo xgboost   บังคับใช้ XGBoost
    python scripts/run_train.py --no-plots       ข้ามการวาดกราฟ (เร็วขึ้นมาก)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# ให้ Python หาแพ็กเกจใน src/ เจอ โดยไม่ต้องติดตั้งโปรเจกต์
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from roadrisk.config import ensure_dirs, get_settings  # noqa: E402
from roadrisk.features.schema import FEATURE_COLUMNS  # noqa: E402
from roadrisk.model.train import load_dataset, train  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="เทรนโมเดลทำนายความเสี่ยงอุบัติเหตุ")
    parser.add_argument("--algo", choices=["lightgbm", "xgboost"], help="เลือกอัลกอริทึม")
    parser.add_argument("--no-plots", action="store_true", help="ไม่ต้องวาดกราฟ SHAP")
    args = parser.parse_args()

    ensure_dirs()
    settings = get_settings()
    if args.algo:
        settings.raw["model"]["algorithm"] = args.algo

    bundle = train(settings)

    if args.no_plots:
        print("ข้ามการวาดกราฟตามที่สั่ง")
        return 0

    print("กำลังคำนวณ SHAP และวาดกราฟ (ขั้นนี้ใช้เวลาสักครู่) ...")
    try:
        from roadrisk.model.explain import save_global_plots, save_metric_plots

        df = load_dataset(settings=settings)
        paths = save_global_plots(bundle, df[FEATURE_COLUMNS])
        paths += save_metric_plots(bundle.metrics)
        for p in paths:
            print(f"  บันทึกกราฟ: {p}")
    except Exception as exc:  # การวาดกราฟล้มเหลวไม่ควรทำให้โมเดลที่เทรนเสร็จแล้วเสียไป
        print(f"วาดกราฟไม่สำเร็จ: {type(exc).__name__}: {exc}")
        print("โมเดลถูกบันทึกเรียบร้อยแล้ว ใช้งานต่อได้ตามปกติ")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
