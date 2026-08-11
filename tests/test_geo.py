"""ทดสอบการคำนวณเชิงภูมิศาสตร์

เทียบกับค่าที่รู้คำตอบอยู่แล้ว เพราะถ้าฟังก์ชันพวกนี้ผิด ระบบทั้งหมดจะผิดตาม
โดยที่ไม่มีอะไรฟ้อง — ระยะทางที่คลาดเคลื่อนแค่ 10% ก็ทำให้เตือนผิดจังหวะได้
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from roadrisk.utils import geo

# พิกัดอ้างอิงจริง
BANGKOK = (13.7563, 100.5018)
CHIANG_MAI = (18.7883, 98.9853)
PHUKET = (7.8804, 98.3923)


def test_haversine_bangkok_chiangmai():
    """กรุงเทพฯ ถึงเชียงใหม่ ระยะเส้นตรงราว 580 กม."""
    d = geo.haversine(*BANGKOK, *CHIANG_MAI)
    assert 570_000 < d < 590_000


def test_haversine_same_point_is_zero():
    assert geo.haversine(*BANGKOK, *BANGKOK) == pytest.approx(0.0, abs=1e-6)


def test_haversine_symmetric():
    a = geo.haversine(*BANGKOK, *PHUKET)
    b = geo.haversine(*PHUKET, *BANGKOK)
    assert a == pytest.approx(b, rel=1e-9)


def test_haversine_vec_matches_scalar():
    """เวอร์ชันเวกเตอร์ต้องให้ผลเท่ากับเวอร์ชันทีละจุด"""
    lats = np.array([CHIANG_MAI[0], PHUKET[0]])
    lons = np.array([CHIANG_MAI[1], PHUKET[1]])
    vec = geo.haversine_vec(BANGKOK[0], BANGKOK[1], lats, lons)

    assert vec[0] == pytest.approx(geo.haversine(*BANGKOK, *CHIANG_MAI), rel=1e-9)
    assert vec[1] == pytest.approx(geo.haversine(*BANGKOK, *PHUKET), rel=1e-9)


def test_bearing_cardinal_directions():
    """ทิศไปทางเหนือต้องได้ ~0 องศา ไปทางตะวันออกต้องได้ ~90"""
    north = geo.bearing(13.0, 100.0, 14.0, 100.0)
    east = geo.bearing(13.0, 100.0, 13.0, 101.0)
    south = geo.bearing(13.0, 100.0, 12.0, 100.0)

    assert north == pytest.approx(0.0, abs=0.5)
    assert east == pytest.approx(90.0, abs=0.5)
    assert south == pytest.approx(180.0, abs=0.5)


def test_bearing_bangkok_to_chiangmai_is_northwest():
    """เชียงใหม่อยู่ทางทิศตะวันตกเฉียงเหนือของกรุงเทพฯ"""
    b = geo.bearing(*BANGKOK, *CHIANG_MAI)
    assert 320 < b < 360


def test_angle_diff_wraps_around_zero():
    """ผลต่างของ 350 กับ 10 องศาคือ 20 ไม่ใช่ 340"""
    assert geo.angle_diff(350, 10) == pytest.approx(20.0)
    assert geo.angle_diff(10, 350) == pytest.approx(20.0)
    assert geo.angle_diff(0, 180) == pytest.approx(180.0)


def test_destination_round_trip():
    """เดินไป 1000 เมตรแล้ววัดกลับ ต้องได้ 1000 เมตร"""
    start = BANGKOK
    end = geo.destination(start[0], start[1], 45.0, 1000.0)

    assert geo.haversine(start[0], start[1], end[0], end[1]) == pytest.approx(1000.0, rel=1e-3)
    assert geo.bearing(start[0], start[1], end[0], end[1]) == pytest.approx(45.0, abs=0.5)


def test_split_path_produces_expected_segment_count():
    """เส้นยาว 1000 เมตร ตัดทีละ 250 เมตร ต้องได้ 4 ช่วง"""
    start = (13.75, 100.50)
    end = geo.destination(start[0], start[1], 90.0, 1000.0)

    segments = geo.split_path([start, end], 250.0)
    assert len(segments) == 4

    for seg in segments:
        assert geo.path_length_m(seg) == pytest.approx(250.0, rel=0.02)


def test_split_path_ignores_tiny_remainder():
    """เศษที่สั้นกว่าครึ่งช่วงต้องถูกตัดทิ้ง ไม่กลายเป็นช่วงจิ๋ว"""
    start = (13.75, 100.50)
    end = geo.destination(start[0], start[1], 0.0, 520.0)

    segments = geo.split_path([start, end], 500.0)
    assert len(segments) == 1


def test_midpoint_is_halfway_by_distance():
    start = (13.75, 100.50)
    end = geo.destination(start[0], start[1], 0.0, 800.0)

    mid = geo.midpoint([start, end])
    to_start = geo.haversine(mid[0], mid[1], start[0], start[1])
    to_end = geo.haversine(mid[0], mid[1], end[0], end[1])

    assert to_start == pytest.approx(to_end, rel=1e-3)
    assert to_start == pytest.approx(400.0, rel=1e-2)


def test_curvature_straight_line_is_zero():
    """ถนนตรงต้องได้ความโค้ง 0"""
    coords = [(13.75, 100.50)]
    for i in range(1, 5):
        coords.append(geo.destination(13.75, 100.50, 90.0, i * 200.0))

    assert geo.curvature(coords) == pytest.approx(0.0, abs=0.1)


def test_curvature_turn_is_positive():
    """เส้นที่หักเลี้ยวต้องได้ค่ามากกว่าเส้นตรงชัดเจน"""
    a = (13.75, 100.50)
    b = geo.destination(a[0], a[1], 0.0, 200.0)
    c = geo.destination(b[0], b[1], 90.0, 200.0)

    assert geo.curvature([a, b, c]) > 5.0


def test_points_ahead_filters_by_direction():
    """จุดที่อยู่ข้างหลังต้องไม่ถูกนับว่าอยู่ข้างหน้า"""
    origin = (13.75, 100.50)
    north = geo.destination(origin[0], origin[1], 0.0, 500.0)
    south = geo.destination(origin[0], origin[1], 180.0, 500.0)

    lats = np.array([north[0], south[0]])
    lons = np.array([north[1], south[1]])

    # มุ่งหน้าไปทางเหนือ ควรเห็นเฉพาะจุดทางเหนือ
    idx, dist = geo.points_ahead(origin[0], origin[1], 0.0, lats, lons, 2000.0)
    assert list(idx) == [0]
    assert dist[0] == pytest.approx(500.0, rel=0.01)

    # ไม่ระบุทิศ ต้องเห็นทั้งสองจุด
    idx_all, _ = geo.points_ahead(origin[0], origin[1], None, lats, lons, 2000.0)
    assert len(idx_all) == 2


def test_points_ahead_excludes_perpendicular_points():
    """จุดที่อยู่เกือบตั้งฉากกับทิศทางรถต้องไม่ถูกนับว่า "ข้างหน้า"

    เคยเป็นบั๊กจริง: กรวยกว้าง 100 องศา ทำให้จุดที่เบี่ยงไป 98 องศา
    (แทบจะอยู่ข้าง ๆ รถ) ถูกรายงานว่าอยู่ข้างหน้า
    """
    origin = (13.75, 100.50)
    side = geo.destination(origin[0], origin[1], 0.0, 800.0)  # อยู่ทางเหนือ

    # รถมุ่งหน้าไปทางตะวันออก จุดทางเหนือเบี่ยง 90 องศา = อยู่ข้าง ๆ ไม่ใช่ข้างหน้า
    idx, _ = geo.points_ahead(
        origin[0], origin[1], 90.0, np.array([side[0]]), np.array([side[1]]), 3000.0
    )
    assert len(idx) == 0

    # แต่ถ้าเบี่ยงแค่ 45 องศา ยังถือว่าอยู่ข้างหน้า (เผื่อถนนกำลังโค้ง)
    diagonal = geo.destination(origin[0], origin[1], 45.0, 800.0)
    idx2, _ = geo.points_ahead(
        origin[0], origin[1], 90.0, np.array([diagonal[0]]), np.array([diagonal[1]]), 3000.0
    )
    assert len(idx2) == 1


def test_points_ahead_sorted_by_distance():
    origin = (13.75, 100.50)
    far = geo.destination(origin[0], origin[1], 10.0, 1500.0)
    near = geo.destination(origin[0], origin[1], 10.0, 300.0)

    lats = np.array([far[0], near[0]])
    lons = np.array([far[1], near[1]])

    idx, dist = geo.points_ahead(origin[0], origin[1], 10.0, lats, lons, 3000.0)
    assert list(idx) == [1, 0]  # จุดใกล้มาก่อน
    assert dist[0] < dist[1]


def test_points_ahead_respects_radius():
    origin = (13.75, 100.50)
    far = geo.destination(origin[0], origin[1], 0.0, 5000.0)

    idx, _ = geo.points_ahead(
        origin[0], origin[1], 0.0, np.array([far[0]]), np.array([far[1]]), 1000.0
    )
    assert len(idx) == 0


def test_snap_to_grid():
    lat, lon = geo.snap_to_grid(13.7563, 100.5018, 0.25)
    assert lat == pytest.approx(13.75)
    assert lon == pytest.approx(100.50)


def test_in_bbox():
    thailand = [97.3, 5.6, 105.7, 20.5]
    assert geo.in_bbox(*BANGKOK, thailand) is True
    assert geo.in_bbox(35.6, 139.7, thailand) is False  # โตเกียว
