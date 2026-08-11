"""ทดสอบการแปลงความน่าจะเป็นเป็นคะแนน 0-100 และฟีเจอร์ปฏิทิน"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from roadrisk.ingest.calendar_th import (
    calendar_features,
    is_dangerous_period,
    is_holiday,
)
from roadrisk.model.score import RiskScorer


@pytest.fixture
def scorer() -> RiskScorer:
    """ตัวให้คะแนนที่อ้างอิงกับการกระจายความน่าจะเป็นแบบสมจริง

    ค่าส่วนใหญ่ต่ำ (อุบัติเหตุเกิดยาก) มีหางยาวไปทางค่าสูง
    """
    rng = np.random.default_rng(0)
    reference = rng.beta(1.5, 40, size=5000)
    return RiskScorer(reference)


def test_score_within_range(scorer):
    scores = scorer.to_score([0.0, 0.001, 0.02, 0.5, 1.0])
    assert scores.min() >= 0
    assert scores.max() <= 100


def test_score_is_monotonic(scorer):
    """โอกาสเกิดสูงกว่าต้องได้คะแนนไม่น้อยกว่ากันเสมอ"""
    probs = np.linspace(0.0, 0.5, 60)
    scores = scorer.to_score(probs)
    assert np.all(np.diff(scores) >= 0)


def test_score_spreads_across_range(scorer):
    """คะแนนต้องกระจายเต็มช่วง ไม่กระจุกอยู่ค่าเดียว

    นี่คือเหตุผลที่ต้องแปลงเป็นเปอร์เซ็นไทล์ ถ้าเอาความน่าจะเป็นคูณ 100 ตรง ๆ
    ทุกจุดจะได้คะแนน 1-5 หมด จนแยกไม่ออกว่าจุดไหนอันตรายกว่า
    """
    rng = np.random.default_rng(1)
    probs = rng.beta(1.5, 40, size=2000)
    scores = scorer.to_score(probs)

    assert scores.min() < 10
    assert scores.max() > 90
    assert scores.std() > 20


def test_low_probability_scores_low(scorer):
    assert scorer.to_score([1e-6])[0] < 10


def test_high_probability_scores_high(scorer):
    assert scorer.to_score([0.9])[0] > 95


def test_level_boundaries(scorer):
    assert scorer.level_of(0)["key"] == "safe"
    assert scorer.level_of(24)["key"] == "safe"
    assert scorer.level_of(25)["key"] == "watch"
    assert scorer.level_of(50)["key"] == "risky"
    assert scorer.level_of(75)["key"] == "danger"
    assert scorer.level_of(100)["key"] == "danger"


def test_annotate_returns_display_fields(scorer):
    items = scorer.annotate([0.001, 0.4])
    assert len(items) == 2
    for item in items:
        assert {"score", "level", "level_label", "color"} <= set(item)
        assert item["color"].startswith("#")


def test_round_trip_through_dict(scorer):
    """บันทึกลงไฟล์แล้วโหลดกลับมา ต้องให้คะแนนเหมือนเดิม"""
    restored = RiskScorer.from_dict(scorer.to_dict())
    probs = [0.001, 0.01, 0.05, 0.3]

    original = scorer.to_score(probs)
    again = restored.to_score(probs)
    assert np.allclose(original, again, atol=1.0)


def test_empty_reference_rejected():
    with pytest.raises(ValueError):
        RiskScorer([])


# ---------------------------------------------------------------
# ฟีเจอร์ปฏิทินไทย
# ---------------------------------------------------------------

def test_songkran_is_dangerous_period():
    """13 เมษายน อยู่ในช่วง 7 วันอันตรายสงกรานต์"""
    assert is_dangerous_period(date(2026, 4, 13)) is True
    assert is_dangerous_period(date(2026, 4, 15)) is True


def test_new_year_window_crosses_year_boundary():
    """ช่วงปีใหม่คร่อมปี ต้องครอบคลุมทั้งปลายเดือนธันวาคมและต้นมกราคม"""
    assert is_dangerous_period(date(2025, 12, 30)) is True
    assert is_dangerous_period(date(2026, 1, 2)) is True


def test_ordinary_day_is_not_dangerous_period():
    assert is_dangerous_period(date(2026, 6, 15)) is False


def test_new_year_day_is_holiday():
    assert is_holiday(date(2026, 1, 1)) is True


def test_calendar_features_shape_and_values():
    """ต้องคืนอาร์เรย์ยาวเท่าจำนวนเวลาที่ส่งเข้าไป และเป็น 0/1 เท่านั้น"""
    times = pd.DatetimeIndex(
        ["2026-04-13 08:00", "2026-06-15 14:00", "2026-01-01 22:00"]
    )
    features = calendar_features(times)

    assert set(features) == {"is_holiday", "is_dangerous_days", "is_pre_holiday"}
    for name, values in features.items():
        assert len(values) == len(times), name
        assert set(np.unique(values)) <= {0, 1}, name

    # สงกรานต์ต้องถูกทำเครื่องหมายว่าเป็นช่วงอันตราย ส่วนวันธรรมดาไม่ใช่
    assert features["is_dangerous_days"][0] == 1
    assert features["is_dangerous_days"][1] == 0


def test_calendar_features_handles_repeated_dates():
    """วันเดียวกันหลายชั่วโมงต้องได้ค่าเท่ากันทุกแถว"""
    times = pd.date_range("2026-04-13", periods=24, freq="h")
    features = calendar_features(times)
    assert len(set(features["is_dangerous_days"].tolist())) == 1
