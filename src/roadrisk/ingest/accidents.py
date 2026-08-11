"""ดึงข้อมูลประวัติอุบัติเหตุ / จุดเสี่ยง

หมายเหตุสำคัญเรื่องแหล่งข้อมูล
--------------------------------
โจทย์ตั้งต้นระบุ ThaiRSC (thairsc.com) แต่ตรวจสอบแล้วพบว่า **ไม่มี public API**
endpoint ที่ดูเหมือน API จะคืนหน้าเว็บ (HTML) กลับมา ไม่ใช่ JSON
ระบบนี้จึงออกแบบเป็น adapter ที่สลับแหล่งได้ และใช้ data.go.th เป็นแหล่งจริง

ลำดับที่ระบบจะลอง (กำหนดใน settings.yaml)
  1. ``local``   — ไฟล์ที่ผู้ใช้วางไว้เองใน data/external/ (เช่น export จาก ThaiRSC)
  2. ``data_go`` — ค้นและดึงจาก data.go.th อัตโนมัติ
  3. ``mock``    — สร้างข้อมูลจำลอง ใช้เมื่อสองแบบบนไม่ได้อะไรเลย

ข้อจำกัดของข้อมูลจริงที่ต้องรู้: ชุดข้อมูลเปิดที่หาได้เป็น "จุดเสี่ยงรายปี"
พร้อมยอดผู้บาดเจ็บ/เสียชีวิต ไม่ใช่บันทึกรายเหตุการณ์ที่มีวันเวลา
จึงบอกได้ว่า *ที่ไหน* เสี่ยง แต่บอกไม่ได้ว่า *เมื่อไหร่* เกิด
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from ..config import PATHS, Settings, get_settings
from ..features.schema import ACCIDENT_COLUMNS, COLUMN_ALIASES

OUTPUT_PATH = PATHS["data_interim"] / "accidents.parquet"

# ขอบเขตพิกัดของประเทศไทย ใช้คัดแถวที่พิกัดเพี้ยนออก
THAI_LAT = (5.0, 21.0)
THAI_LON = (97.0, 106.0)


# ---------------------------------------------------------------
# ทำให้ชื่อคอลัมน์เป็นมาตรฐานเดียวกัน
# ---------------------------------------------------------------

def _clean_name(name: Any) -> str:
    """ล้างชื่อคอลัมน์ให้เทียบกันได้: ตัดช่องว่าง เครื่องหมาย และแปลงเป็นตัวพิมพ์เล็ก"""
    text = unicodedata.normalize("NFC", str(name)).strip().lower()
    return re.sub(r"[\s_\-\.\(\)\[\]]+", "", text)


# สร้างตารางค้นหาย้อนกลับครั้งเดียว: ชื่อที่ล้างแล้ว -> ชื่อกลางของเรา
_ALIAS_LOOKUP: Dict[str, str] = {}
for canonical, aliases in COLUMN_ALIASES.items():
    for alias in aliases:
        _ALIAS_LOOKUP[_clean_name(alias)] = canonical


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """เปลี่ยนชื่อคอลัมน์ของไฟล์ใด ๆ ให้เป็นชื่อกลางของระบบ

    เทียบสองชั้น: ตรงตัวก่อน ถ้าไม่เจอค่อยดูว่าชื่อนั้น "มีคำ" ที่รู้จักอยู่ข้างในไหม
    (เช่น 'จำนวนผู้บาดเจ็บรวม' ควรจับคู่กับ injured)
    """
    mapping: Dict[str, str] = {}
    used: set = set()

    for col in df.columns:
        key = _clean_name(col)

        canonical = _ALIAS_LOOKUP.get(key)
        if canonical is None:
            for alias_key, target in _ALIAS_LOOKUP.items():
                if len(alias_key) >= 3 and alias_key in key:
                    canonical = target
                    break

        # คอลัมน์แรกที่จับคู่ได้เป็นผู้ชนะ กันกรณีไฟล์มีหลายคอลัมน์คล้ายกัน
        if canonical and canonical not in used:
            mapping[col] = canonical
            used.add(canonical)

    return df.rename(columns=mapping)


def _to_number(series: pd.Series) -> pd.Series:
    """แปลงเป็นตัวเลข ทนต่อค่าที่มีจุลภาค ช่องว่าง หรือข้อความปน"""
    if series.dtype.kind in "if":
        return series
    cleaned = (
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace(r"[^\d\.\-]", "", regex=True)
        .replace("", np.nan)
    )
    return pd.to_numeric(cleaned, errors="coerce")


def normalize_table(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """แปลงตารางดิบหนึ่งตารางให้เป็น schema กลาง

    คืน DataFrame ว่างถ้าตารางนั้นไม่มีพิกัดที่ใช้ได้เลย
    """
    df = normalize_columns(df)

    if "lat" not in df.columns or "lon" not in df.columns:
        return pd.DataFrame(columns=ACCIDENT_COLUMNS)

    out = pd.DataFrame()
    out["lat"] = _to_number(df["lat"])
    out["lon"] = _to_number(df["lon"])

    # บางไฟล์สลับคอลัมน์ละติจูด/ลองจิจูดกัน ตรวจจับจากช่วงค่าแล้วสลับกลับ
    swapped = (
        out["lat"].between(*THAI_LON) & out["lon"].between(*THAI_LAT)
        & ~out["lat"].between(*THAI_LAT)
    )
    if swapped.any():
        out.loc[swapped, ["lat", "lon"]] = out.loc[swapped, ["lon", "lat"]].to_numpy()

    for col in ("year", "injured", "killed"):
        out[col] = _to_number(df[col]) if col in df.columns else np.nan

    for col in ("province", "district", "road_name"):
        out[col] = df[col].astype(str).str.strip() if col in df.columns else ""

    out["source"] = source

    # คัดเฉพาะแถวที่พิกัดอยู่ในประเทศไทยจริง
    valid = out["lat"].between(*THAI_LAT) & out["lon"].between(*THAI_LON)
    out = out.loc[valid].copy()

    out["injured"] = out["injured"].fillna(0).clip(lower=0)
    out["killed"] = out["killed"].fillna(0).clip(lower=0)

    # ปี พ.ศ. -> ค.ศ. (ข้อมูลไทยใช้ พ.ศ. เป็นหลัก)
    is_be = out["year"] > 2400
    out.loc[is_be, "year"] = out.loc[is_be, "year"] - 543

    return out[ACCIDENT_COLUMNS]


# ---------------------------------------------------------------
# แหล่งข้อมูล
# ---------------------------------------------------------------

def from_local(folder: Optional[Path] = None) -> pd.DataFrame:
    """อ่านไฟล์ที่ผู้ใช้วางไว้เองใน data/external/

    รองรับ .csv .xlsx .xls  — วางไฟล์ export จาก ThaiRSC ตรงนี้ได้เลย
    """
    folder = Path(folder) if folder else PATHS["data_external"]
    frames: List[pd.DataFrame] = []

    files = [p for p in folder.glob("*") if p.suffix.lower() in (".csv", ".xlsx", ".xls")]
    if not files:
        return pd.DataFrame(columns=ACCIDENT_COLUMNS)

    print(f"พบไฟล์ในเครื่อง {len(files)} ไฟล์ที่ {folder}")
    for path in files:
        try:
            if path.suffix.lower() == ".csv":
                from .ckan import decode_bytes, sniff_delimiter
                import io

                text = decode_bytes(path.read_bytes())
                raw = pd.read_csv(io.StringIO(text), sep=sniff_delimiter(text[:2000]))
            else:
                raw = pd.read_excel(path)
        except Exception as exc:
            print(f"  อ่าน {path.name} ไม่ได้: {type(exc).__name__}")
            continue

        table = normalize_table(raw, source=f"local:{path.name}")
        if not table.empty:
            print(f"  {path.name}: ใช้ได้ {len(table)} แถว")
            frames.append(table)
        else:
            print(f"  {path.name}: ไม่พบคอลัมน์พิกัด — ข้าม")

    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=ACCIDENT_COLUMNS)


def from_data_go_th(settings: Optional[Settings] = None) -> pd.DataFrame:
    """ค้นและดึงชุดข้อมูลจุดเสี่ยงจาก data.go.th

    ชุดข้อมูลส่วนใหญ่เผยแพร่โดยสำนักงานจังหวัด แต่ละแห่งใช้โครงสร้างต่างกัน
    ระบบจะลองทุกไฟล์แล้วเก็บเฉพาะไฟล์ที่มีพิกัดใช้ได้
    """
    from . import ckan

    settings = settings or get_settings()
    base = settings.get("accidents.ckan_base", "https://data.go.th/api/3/action")
    queries = settings.get("accidents.search_terms", ["จุดเสี่ยง อุบัติเหตุ"])
    max_datasets = int(settings.get("accidents.max_datasets", 40))

    print("กำลังค้นหาชุดข้อมูลจาก data.go.th ...")
    resources = ckan.harvest(base, queries, max_datasets)
    print(f"พบไฟล์ที่เครื่องอ่านได้ {len(resources)} ไฟล์ — กำลังไล่ดาวน์โหลด")

    session = ckan._session()
    frames: List[pd.DataFrame] = []
    ok = 0

    for res in resources:
        raw = ckan.read_table(res["url"], res["format"], session)
        if raw is None or raw.empty:
            continue

        table = normalize_table(raw, source=f"data.go.th:{res['organization'][:30]}")
        if table.empty:
            continue

        ok += 1
        frames.append(table)
        print(f"  ✓ {res['dataset_title'][:45]} — {len(table)} จุด")

    print(f"ดึงสำเร็จ {ok} ไฟล์ จากทั้งหมด {len(resources)} ไฟล์")
    if not frames:
        return pd.DataFrame(columns=ACCIDENT_COLUMNS)

    return pd.concat(frames, ignore_index=True)


def from_mock(settings: Optional[Settings] = None) -> pd.DataFrame:
    """สร้างจุดเสี่ยงจำลอง โดยอิงจากจุดถนนจำลองที่มีสถิติในตัวอยู่แล้ว"""
    from ..features.mock import make_road_points

    settings = settings or get_settings()
    points = make_road_points(settings)

    return pd.DataFrame(
        {
            "lat": points["lat"],
            "lon": points["lon"],
            "year": 2024,
            "injured": points["hist_injured"],
            "killed": points["hist_killed"],
            "province": points["province"],
            "district": "",
            "road_name": points["road_name"],
            "source": "mock",
        }
    )[ACCIDENT_COLUMNS]


# ---------------------------------------------------------------
# ตัวจัดการหลัก
# ---------------------------------------------------------------

def deduplicate(df: pd.DataFrame, precision: int = 4) -> pd.DataFrame:
    """รวมจุดที่อยู่ตำแหน่งเดียวกัน (ปัดพิกัดทศนิยม 4 ตำแหน่ง ≈ 11 เมตร)

    จำเป็นเพราะชุดข้อมูลจากหลายหน่วยงานมักบันทึกจุดเดียวกันซ้ำกัน
    """
    if df.empty:
        return df

    keyed = df.assign(
        _lat=df["lat"].round(precision),
        _lon=df["lon"].round(precision),
    )
    agg = (
        keyed.groupby(["_lat", "_lon"], as_index=False)
        .agg(
            lat=("lat", "mean"),
            lon=("lon", "mean"),
            year=("year", "max"),
            injured=("injured", "sum"),
            killed=("killed", "sum"),
            province=("province", "first"),
            district=("district", "first"),
            road_name=("road_name", "first"),
            source=("source", "first"),
        )
        .drop(columns=["_lat", "_lon"])
    )
    return agg[ACCIDENT_COLUMNS]


def fetch(settings: Optional[Settings] = None, sources: Optional[List[str]] = None) -> pd.DataFrame:
    """ดึงข้อมูลอุบัติเหตุตามลำดับแหล่งที่ตั้งไว้

    ไล่ลองทีละแหล่ง ได้ข้อมูลจากแหล่งไหนก็หยุด ยกเว้น mock ที่เป็นตัวสำรองสุดท้าย
    """
    settings = settings or get_settings()
    sources = sources or settings.get("accidents.sources", ["local", "data_go", "mock"])

    handlers = {
        "local": lambda: from_local(),
        "data_go": lambda: from_data_go_th(settings),
        "mock": lambda: from_mock(settings),
    }

    for name in sources:
        handler = handlers.get(name)
        if handler is None:
            print(f"ไม่รู้จักแหล่งข้อมูล '{name}' — ข้าม")
            continue

        print(f"\n--- ลองแหล่งข้อมูล: {name} ---")
        try:
            df = handler()
        except Exception as exc:
            print(f"แหล่ง '{name}' ล้มเหลว: {type(exc).__name__}: {exc}")
            continue

        if not df.empty:
            df = deduplicate(df)
            print(f"ใช้ข้อมูลจาก '{name}' — {len(df):,} จุด หลังรวมจุดซ้ำ")
            return df

        print(f"แหล่ง '{name}' ไม่มีข้อมูลที่ใช้ได้")

    print("ไม่ได้ข้อมูลจากแหล่งใดเลย")
    return pd.DataFrame(columns=ACCIDENT_COLUMNS)


def save(df: pd.DataFrame, path: Optional[Path] = None) -> Path:
    path = Path(path) if path else OUTPUT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path
