"""เทรนโมเดลทำนายความเสี่ยงอุบัติเหตุ

ขั้นตอนทั้งหมด อธิบายแบบเข้าใจง่าย
  1. โหลดตารางข้อมูล: หนึ่งแถว = ช่วงถนนหนึ่งช่วง ณ ชั่วโมงหนึ่ง
  2. แบ่งข้อมูลเป็นชุดฝึก/ชุดปรับเทียบ/ชุดทดสอบ โดย "แบ่งตามจังหวัด"
     เพื่อไม่ให้โมเดลแอบจำจุดเดิมได้ — วัดผลกับพื้นที่ที่ไม่เคยเห็นเลย
  3. เทรน LightGBM (หรือ XGBoost) ให้ทำนายว่าเกิดอุบัติเหตุหรือไม่
  4. ปรับเทียบความน่าจะเป็นให้ตรงความจริงด้วย isotonic regression
  5. วัดผลด้วย AUC / PR-AUC / accuracy แล้วบันทึกโมเดลลงไฟล์

หมายเหตุเรื่องการวัดผล: ข้อมูลชนิดนี้ไม่สมดุลอย่างมาก (อุบัติเหตุเกิดไม่ถึง 5%
ของแถวทั้งหมด) การดูแค่ accuracy จะหลอกตา เพราะทายว่า "ไม่เกิด" ทุกแถว
ก็ได้ความแม่นเกิน 95% แล้ว จึงต้องดู AUC และ PR-AUC ควบคู่เสมอ
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit

from ..config import PATHS, Settings, get_settings
from ..features.schema import FEATURE_COLUMNS, TARGET_COLUMN
from .bundle import METRICS_PATH, ModelBundle
from .score import RiskScorer

DATASET_PATH = PATHS["data_processed"] / "features.parquet"


# ---------------------------------------------------------------
# โหลดข้อมูล
# ---------------------------------------------------------------

def load_dataset(path: Path | None = None, settings: Settings | None = None) -> pd.DataFrame:
    """อ่านตารางฝึกสอน ถ้ายังไม่มีไฟล์ให้สร้างข้อมูลจำลองให้อัตโนมัติ

    ออกแบบให้ `make train` รันผ่านได้ทันทีตั้งแต่ครั้งแรก โดยไม่ต้องรอ ingest
    """
    settings = settings or get_settings()
    path = Path(path) if path else DATASET_PATH

    if path.exists():
        df = pd.read_parquet(path)
        print(f"โหลดข้อมูลจาก {path} — {len(df):,} แถว")
        return df

    print(f"ไม่พบ {path} — สร้างข้อมูลจำลองแทน (รัน `make ingest-real` ถ้าต้องการข้อมูลจริง)")
    from ..features.mock import make_dataset

    df = make_dataset(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    print(f"บันทึกข้อมูลจำลองไว้ที่ {path} — {len(df):,} แถว")
    return df


# ---------------------------------------------------------------
# แบ่งข้อมูล
# ---------------------------------------------------------------

def split_by_group(
    df: pd.DataFrame, group_col: str, test_size: float, seed: int
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """แบ่งข้อมูลโดยไม่ให้กลุ่มเดียวกันอยู่ทั้งสองฝั่ง

    ถ้าแบ่งแบบสุ่มธรรมดา ช่วงถนนเดียวกันจะโผล่ทั้งในชุดฝึกและชุดทดสอบ
    (ต่างกันแค่ชั่วโมง) โมเดลก็แค่จำว่าจุดนี้เคยเกิดอุบัติเหตุ ทำให้คะแนนดูดีเกินจริง
    """
    if group_col not in df.columns or df[group_col].nunique() < 3:
        # กลุ่มน้อยเกินไปจนแบ่งไม่ได้ ให้ถอยไปแบ่งตามจุดถนนแทน
        group_col = "point_id" if "point_id" in df.columns else None

    if group_col is None:
        idx = np.arange(len(df))
        rng = np.random.default_rng(seed)
        rng.shuffle(idx)
        cut = int(len(df) * (1 - test_size))
        return df.iloc[idx[:cut]].copy(), df.iloc[idx[cut:]].copy()

    splitter = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    train_idx, test_idx = next(splitter.split(df, groups=df[group_col]))
    return df.iloc[train_idx].copy(), df.iloc[test_idx].copy()


# ---------------------------------------------------------------
# สร้างโมเดล
# ---------------------------------------------------------------

def build_estimator(settings: Settings, pos_weight: float):
    """สร้างโมเดลตามที่เลือกไว้ใน settings.yaml

    ``pos_weight`` คือการถ่วงน้ำหนักให้กรณี "เกิดอุบัติเหตุ" ซึ่งมีน้อยมาก
    ไม่ถูกโมเดลมองข้าม

    **เรื่องสำคัญสำหรับผู้ใช้ macOS**: ทั้ง LightGBM และ XGBoost ต้องการไลบรารี
    OpenMP (libomp.dylib) ซึ่งไม่ได้ติดมากับ macOS ปกติติดตั้งด้วย ``brew install libomp``
    ถ้าเครื่องไม่มี ไลบรารีทั้งสองจะ import ไม่ผ่าน ระบบจึงถอยไปใช้
    HistGradientBoostingClassifier ของ scikit-learn ให้อัตโนมัติ
    ซึ่งเป็น gradient boosting ตระกูลเดียวกัน (ออกแบบตาม LightGBM) ให้ผลใกล้เคียงกัน
    และไม่ต้องพึ่ง OpenMP ระบบจึงรันได้ทุกเครื่องโดยไม่ต้องตั้งค่าเพิ่ม
    """
    algo = str(settings.get("model.algorithm", "lightgbm")).lower()
    n_estimators = int(settings.get("model.n_estimators", 200))
    learning_rate = float(settings.get("model.learning_rate", 0.06))
    max_depth = int(settings.get("model.max_depth", 3))
    l2 = float(settings.get("model.l2_regularization", 10.0))
    min_leaf = int(settings.get("model.min_samples_leaf", 1000))
    seed = int(settings.get("model.random_state", 42))

    if algo == "lightgbm":
        try:
            from lightgbm import LGBMClassifier

            return LGBMClassifier(
                n_estimators=n_estimators,
                learning_rate=learning_rate,
                max_depth=max_depth,
                random_state=seed,
                num_leaves=2 ** max_depth,
                min_child_samples=min_leaf,
                reg_lambda=l2,
                subsample=0.85,
                subsample_freq=1,
                colsample_bytree=0.85,
                scale_pos_weight=pos_weight,
                n_jobs=-1,
                verbose=-1,
            ), "lightgbm"
        except Exception as exc:
            print(f"ใช้ LightGBM ไม่ได้ ({type(exc).__name__}) — ลอง XGBoost ต่อ")
            algo = "xgboost"

    if algo == "xgboost":
        try:
            from xgboost import XGBClassifier

            return XGBClassifier(
                n_estimators=n_estimators,
                learning_rate=learning_rate,
                max_depth=max_depth,
                random_state=seed,
                min_child_weight=min_leaf / 100.0,
                reg_lambda=l2,
                subsample=0.85,
                colsample_bytree=0.85,
                scale_pos_weight=pos_weight,
                eval_metric="logloss",
                tree_method="hist",
                n_jobs=-1,
            ), "xgboost"
        except Exception as exc:
            print(f"ใช้ XGBoost ไม่ได้ ({type(exc).__name__}) — ถอยไปใช้ scikit-learn")

    # ทางถอยที่ใช้ได้ทุกเครื่อง เพราะ scikit-learn ไม่ต้องพึ่ง OpenMP
    from sklearn.ensemble import HistGradientBoostingClassifier

    print(
        "หมายเหตุ: กำลังใช้ HistGradientBoosting ของ scikit-learn แทน\n"
        "          ถ้าต้องการ LightGBM/XGBoost บน macOS ให้ติดตั้ง OpenMP ก่อน: brew install libomp"
    )
    return HistGradientBoostingClassifier(
        max_iter=n_estimators,
        learning_rate=learning_rate,
        max_depth=max_depth,
        random_state=seed,
        l2_regularization=l2,
        min_samples_leaf=min_leaf,
        class_weight="balanced",  # ทำหน้าที่แทน scale_pos_weight
        early_stopping=False,
    ), "sklearn-histgb"


# ---------------------------------------------------------------
# วัดผล
# ---------------------------------------------------------------

def evaluate(y_true: np.ndarray, prob: np.ndarray, threshold: Optional[float] = None) -> Dict[str, Any]:
    """คำนวณตัวชี้วัดทุกตัวที่ต้องรายงาน

    **เรื่องเกณฑ์ตัดสิน**: อุบัติเหตุเกิดราว 2% ของแถว ความน่าจะเป็นที่ทำนายจึง
    แทบไม่มีทางเกิน 0.5 ถ้าใช้เกณฑ์ 0.5 ตามค่ามาตรฐาน โมเดลจะทายว่า "ไม่เกิด"
    ทุกแถว แล้ว precision/recall/F1 จะเป็น 0 ทั้งหมด — ตัวเลขที่ไม่บอกอะไรเลย

    ระบบจึงตั้งเกณฑ์ที่ "จุดใช้งานจริง" แทน: สมมติเราจะเตือนเฉพาะกรณีที่เสี่ยงที่สุด
    เท่ากับสัดส่วนที่เกิดจริง (2%) แล้ววัดว่าในกลุ่มที่เตือนนั้นถูกกี่เปอร์เซ็นต์
    ซึ่งตรงกับวิธีใช้งานของระบบเตือนภัยจริงที่เตือนได้จำกัดจำนวน
    """
    positive_rate = float(y_true.mean())
    if threshold is None:
        # เลือกเกณฑ์ให้จำนวนที่เตือนเท่ากับจำนวนที่เกิดจริง
        threshold = float(np.quantile(prob, 1.0 - positive_rate)) if positive_rate > 0 else 0.5

    pred = (prob >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, pred, labels=[0, 1]).ravel()

    # เส้นปรับเทียบ: ถ้าโมเดลบอก 10% แล้วเกิดจริง 10% กราฟจะทาบเส้นทแยงมุมพอดี
    try:
        frac_pos, mean_pred = calibration_curve(y_true, prob, n_bins=10, strategy="quantile")
        calib = {"predicted": mean_pred.tolist(), "actual": frac_pos.tolist()}
    except Exception:
        calib = {"predicted": [], "actual": []}

    precision = float(precision_score(y_true, pred, zero_division=0))

    return {
        "accuracy": float(accuracy_score(y_true, pred)),
        "roc_auc": float(roc_auc_score(y_true, prob)),
        "pr_auc": float(average_precision_score(y_true, prob)),
        "precision": precision,
        "recall": float(recall_score(y_true, pred, zero_division=0)),
        "f1": float(f1_score(y_true, pred, zero_division=0)),
        # เตือนแม่นกว่าการสุ่มเลือกกี่เท่า — ตัวเลขที่สื่อสารกับคนทั่วไปได้ดีที่สุด
        "lift": round(precision / positive_rate, 2) if positive_rate > 0 else 0.0,
        "threshold": threshold,
        "brier": float(brier_score_loss(y_true, prob)),
        "positive_rate": positive_rate,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "calibration": calib,
        "n_samples": int(len(y_true)),
    }


def print_report(metrics: Dict[str, Any], algorithm: str) -> None:
    """พิมพ์รายงานผลภาษาไทยให้อ่านเข้าใจโดยไม่ต้องเปิดไฟล์"""
    cm = metrics["confusion_matrix"]
    print("\n" + "=" * 62)
    print(f"  ผลการเทรนโมเดล ({algorithm})")
    print("=" * 62)
    print(f"  จำนวนตัวอย่างชุดทดสอบ     : {metrics['n_samples']:,} แถว")
    print(f"  สัดส่วนที่เกิดอุบัติเหตุจริง : {metrics['positive_rate']*100:.2f}%")
    print("-" * 62)
    print(f"  ROC-AUC   : {metrics['roc_auc']:.4f}   <- แยกแยะเสี่ยง/ไม่เสี่ยงได้ดีแค่ไหน (0.5 = เดาสุ่ม)")
    print(f"  PR-AUC    : {metrics['pr_auc']:.4f}   <- ตัวชี้วัดที่เชื่อถือได้กว่าเมื่อข้อมูลไม่สมดุล")
    print(f"  Brier     : {metrics['brier']:.4f}   <- ยิ่งต่ำยิ่งดี บอกว่าความน่าจะเป็นตรงความจริงแค่ไหน")
    print("-" * 62)
    print(f"  ที่จุดใช้งานจริง (เตือนเฉพาะ {metrics['positive_rate']*100:.1f}% ที่เสี่ยงที่สุด)")
    print(f"    Precision : {metrics['precision']:.4f}   <- ในกลุ่มที่เตือน เกิดจริงกี่ %")
    print(f"    Recall    : {metrics['recall']:.4f}   <- ของที่เกิดจริงทั้งหมด จับได้กี่ %")
    print(f"    Lift      : {metrics['lift']:.2f} เท่า   <- แม่นกว่าการสุ่มเตือนกี่เท่า")
    print(f"    Accuracy  : {metrics['accuracy']:.4f}   <- อย่าดูตัวเดียว เพราะข้อมูลไม่สมดุล")
    print("-" * 62)
    print("  ตารางความสับสน (confusion matrix)")
    print(f"    ทายถูกว่าไม่เกิด : {cm['tn']:>8,}    ทายผิดว่าเกิด  : {cm['fp']:>8,}")
    print(f"    พลาดของจริง     : {cm['fn']:>8,}    จับของจริงได้ : {cm['tp']:>8,}")
    print("=" * 62 + "\n")


# ---------------------------------------------------------------
# ขั้นตอนหลัก
# ---------------------------------------------------------------

def train(settings: Settings | None = None, dataset_path: Path | None = None) -> ModelBundle:
    settings = settings or get_settings()
    seed = int(settings.get("model.random_state", 42))
    test_size = float(settings.get("model.test_size", 0.25))
    group_col = str(settings.get("model.group_split_by", "province"))

    df = load_dataset(dataset_path, settings)

    missing = [c for c in FEATURE_COLUMNS + [TARGET_COLUMN] if c not in df.columns]
    if missing:
        raise ValueError(f"ข้อมูลขาดคอลัมน์: {missing}")

    # แบ่งสามส่วน: ฝึก / ปรับเทียบ / ทดสอบ
    # ต้องมีชุดปรับเทียบแยกต่างหาก ไม่งั้นการปรับเทียบจะ "แอบดู" คำตอบของชุดทดสอบ
    train_all, test_df = split_by_group(df, group_col, test_size, seed)
    train_df, calib_df = split_by_group(train_all, group_col, 0.2, seed + 1)

    print(
        f"แบ่งข้อมูล — ฝึก {len(train_df):,} / ปรับเทียบ {len(calib_df):,} / ทดสอบ {len(test_df):,} แถว"
        f" (แบ่งตาม '{group_col}')"
    )

    X_train = train_df[FEATURE_COLUMNS]
    y_train = train_df[TARGET_COLUMN].to_numpy()

    n_pos = max(int(y_train.sum()), 1)
    pos_weight = float((len(y_train) - n_pos) / n_pos)

    estimator, algorithm = build_estimator(settings, pos_weight)
    print(f"กำลังเทรน {algorithm} ...")
    estimator.fit(X_train, y_train)

    # --- ปรับเทียบความน่าจะเป็น ---
    raw_calib = estimator.predict_proba(calib_df[FEATURE_COLUMNS])[:, 1]
    calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    calibrator.fit(raw_calib, calib_df[TARGET_COLUMN].to_numpy())

    # --- วัดผลบนชุดทดสอบ (พื้นที่ที่โมเดลไม่เคยเห็น) ---
    raw_test = estimator.predict_proba(test_df[FEATURE_COLUMNS])[:, 1]
    prob_test = calibrator.predict(raw_test)
    metrics = evaluate(test_df[TARGET_COLUMN].to_numpy(), prob_test)
    metrics["algorithm"] = algorithm
    metrics["group_split_by"] = group_col
    metrics["n_features"] = len(FEATURE_COLUMNS)

    # ถ้าข้อมูลแนบความน่าจะเป็นจริงมาด้วย (ชุดจำลองหรือชุดที่สังเคราะห์ target)
    # เราตรวจสอบได้ว่า "เพดาน" ของข้อมูลชุดนี้อยู่ที่เท่าไร
    #
    # เพดานคือ AUC ที่ได้ถ้ารู้ความน่าจะเป็นจริงทุกแถว — ไม่มีโมเดลใดทำได้ดีกว่านี้
    # เพราะผลลัพธ์ถูกสุ่มจากความน่าจะเป็นนั้นอีกที การเทียบกับเพดานบอกได้ว่า
    # AUC ที่ต่ำเป็นเพราะโมเดลไม่ดี หรือเพราะข้อมูลมีความสุ่มในตัวสูง
    if "_true_prob" in test_df.columns:
        true_prob = test_df["_true_prob"].to_numpy()
        corr = float(np.corrcoef(prob_test, true_prob)[0, 1])
        ceiling = float(roc_auc_score(test_df[TARGET_COLUMN].to_numpy(), true_prob))
        metrics["corr_with_true_prob"] = corr
        metrics["auc_ceiling"] = ceiling
        metrics["auc_gap_to_ceiling"] = round(ceiling - metrics["roc_auc"], 4)
        print(f"สหสัมพันธ์กับความเสี่ยงที่แท้จริง: {corr:.3f}")
        print(
            f"เพดานทางทฤษฎีของข้อมูลชุดนี้: AUC {ceiling:.4f} "
            f"(โมเดลได้ {metrics['roc_auc']:.4f} ห่างจากเพดาน {ceiling - metrics['roc_auc']:.4f})"
        )

    print_report(metrics, algorithm)

    # --- สร้างการกระจายอ้างอิงสำหรับแปลงเป็นคะแนน 0-100 ---
    # ใช้ชุดฝึกเท่านั้น เพื่อไม่ให้คะแนนขึ้นกับข้อมูลทดสอบ
    ref_probs = calibrator.predict(estimator.predict_proba(X_train)[:, 1])
    scorer = RiskScorer(ref_probs, settings.get("scoring.levels"))

    bundle = ModelBundle(
        model=estimator,
        calibrator=calibrator,
        features=FEATURE_COLUMNS,
        scorer=scorer,
        algorithm=algorithm,
        metrics=metrics,
    )
    saved = bundle.save()
    print(f"บันทึกโมเดลไว้ที่ {saved}")

    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(METRICS_PATH, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    print(f"บันทึกผลการวัดไว้ที่ {METRICS_PATH}")

    # แสดงตัวอย่างการแปลงคะแนน ให้เห็นภาพว่าเลข 0-100 มาจากไหน
    sample = np.percentile(ref_probs, [10, 50, 90, 99])
    print("\nตัวอย่างการแปลงความน่าจะเป็นเป็นคะแนน")
    for p in sample:
        s = float(scorer.to_score([p])[0])
        print(f"  โอกาสเกิด {p*100:5.2f}%  ->  {s:5.1f} คะแนน ({scorer.level_of(s)['label']})")

    return bundle


if __name__ == "__main__":
    train()
