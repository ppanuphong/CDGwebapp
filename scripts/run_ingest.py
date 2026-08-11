"""เตรียมข้อมูลทั้งหมดให้พร้อมเทรน

วิธีใช้
    python scripts/run_ingest.py --mock    ใช้ข้อมูลจำลอง (เร็ว ไม่ต้องต่อเน็ต)
    python scripts/run_ingest.py --real    ดึงข้อมูลจริงทั้งหมด
    python scripts/run_ingest.py --real --skip-roads   ใช้ถนนที่ดึงไว้แล้ว

โหมด --real จะทำสามอย่างตามลำดับ
    1. ดึงโครงข่ายถนนจาก OpenStreetMap แล้วตัดเป็นช่วงละ 500 เมตร
    2. ดึงจุดเสี่ยง/สถิติอุบัติเหตุจาก data.go.th
    3. ดึงสภาพอากาศรายชั่วโมงจาก Open-Meteo
จากนั้นประกอบทุกอย่างเป็นตารางเดียวใน data/processed/features.parquet

หมายเหตุ: โหมดทั้งประเทศจะดาวน์โหลดไฟล์แผนที่ราว 311 MB ในครั้งแรก
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from roadrisk.config import ensure_dirs, get_settings  # noqa: E402


def run_mock() -> int:
    """สร้างชุดข้อมูลจำลองทั้งหมด"""
    from roadrisk.features.build import OUTPUT_PATH, save
    from roadrisk.features.mock import make_dataset, make_road_points
    from roadrisk.ingest.roads import OUTPUT_PATH as POINTS_PATH
    from roadrisk.ingest.roads import save as save_points

    settings = get_settings()

    print("=== สร้างข้อมูลจำลอง ===")
    points = make_road_points(settings)
    save_points(points)
    print(f"จุดถนนจำลอง {len(points):,} จุด -> {POINTS_PATH}")

    dataset = make_dataset(settings)
    save(dataset)
    print(f"ตารางฝึกสอน {len(dataset):,} แถว -> {OUTPUT_PATH}")
    print("\nขั้นต่อไป: make train")
    return 0


def run_real(skip_roads: bool = False) -> int:
    """ดึงข้อมูลจริงจากทุกแหล่งแล้วประกอบเป็นตารางฝึกสอน"""
    import pandas as pd

    from roadrisk.features.build import build
    from roadrisk.features.build import save as save_features
    from roadrisk.ingest import accidents as accidents_mod
    from roadrisk.ingest import roads as roads_mod
    from roadrisk.ingest import weather as weather_mod

    settings = get_settings()
    started = time.time()

    # ---------- 1. ถนน ----------
    print("\n=== 1/3 โครงข่ายถนน ===")
    if skip_roads and roads_mod.OUTPUT_PATH.exists():
        points = pd.read_parquet(roads_mod.OUTPUT_PATH)
        print(f"ใช้ไฟล์เดิม {roads_mod.OUTPUT_PATH} — {len(points):,} ช่วงถนน")
    else:
        points = roads_mod.fetch(settings)
        if points.empty:
            print("ไม่ได้ข้อมูลถนนเลย — หยุด")
            return 1
        roads_mod.save(points)
        print(f"บันทึก {len(points):,} ช่วงถนน -> {roads_mod.OUTPUT_PATH}")

    # ---------- 2. ประวัติอุบัติเหตุ ----------
    print("\n=== 2/3 ประวัติอุบัติเหตุ ===")
    accidents = accidents_mod.fetch(settings)
    if not accidents.empty:
        accidents_mod.save(accidents)
        print(f"บันทึก {len(accidents):,} จุด -> {accidents_mod.OUTPUT_PATH}")
        by_source = accidents["source"].value_counts().head(8)
        print("แหล่งที่มา:")
        for name, count in by_source.items():
            print(f"  {name}: {count:,} จุด")
    else:
        print("ไม่มีข้อมูลอุบัติเหตุ — จะเทรนโดยไม่มีประวัติเชิงพื้นที่")

    # ---------- 3. สภาพอากาศ ----------
    print("\n=== 3/3 สภาพอากาศ ===")
    grid_deg = float(settings.get("weather.grid_deg", 0.25))
    cells = weather_mod.unique_cells(points["lat"], points["lon"], grid_deg)
    weather = weather_mod.fetch_grid(cells, settings)

    if weather.empty:
        print("ดึงสภาพอากาศไม่สำเร็จ — หยุด (ตรวจการเชื่อมต่ออินเทอร์เน็ต)")
        return 1
    weather_mod.save(weather)
    print(f"บันทึกข้อมูลอากาศ {len(weather):,} แถว -> {weather_mod.OUTPUT_PATH}")

    # ---------- ประกอบ ----------
    dataset = build(points, weather, accidents, settings)
    save_features(dataset)

    elapsed = time.time() - started
    print(f"\nเสร็จทั้งหมดใน {elapsed/60:.1f} นาที")
    print("ขั้นต่อไป: make train")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="เตรียมข้อมูลสำหรับเทรนโมเดล")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--mock", action="store_true", help="ใช้ข้อมูลจำลอง (ค่าเริ่มต้น)")
    group.add_argument("--real", action="store_true", help="ดึงข้อมูลจริงจากอินเทอร์เน็ต")
    parser.add_argument("--skip-roads", action="store_true", help="ใช้ไฟล์ถนนที่ดึงไว้แล้ว")
    args = parser.parse_args()

    ensure_dirs()

    settings = get_settings()
    if settings.force_mock and args.real:
        print("ROADRISK_FORCE_MOCK=1 ถูกตั้งไว้ — บังคับใช้ข้อมูลจำลองแทน")
        return run_mock()

    if args.real:
        return run_real(skip_roads=args.skip_roads)
    return run_mock()


if __name__ == "__main__":
    raise SystemExit(main())
