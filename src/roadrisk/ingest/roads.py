"""ดึงโครงข่ายถนนจาก OpenStreetMap แล้วแปลงเป็น "จุดเสี่ยง"

สองโหมด (เลือกที่ ``area.mode`` ใน settings.yaml)

  ``area``    ใช้ OSMnx ดึงสดจาก Overpass — ได้ถนนละเอียดทุกซอยของเมืองเดียว
              เหมาะกับการทดลอง เพราะรันจบในไม่กี่นาที

  ``country`` ดาวน์โหลดไฟล์ .osm.pbf ของทั้งประเทศ (~311 MB) ครั้งเดียว
              แล้วอ่านด้วย pyrosm — จำเป็นเพราะ Overpass ดึงทั้งประเทศไม่ไหว
              และคัดเฉพาะถนนสายหลักเพื่อไม่ให้ข้อมูลบานเป็นหลายล้านเส้น

ผลลัพธ์ของทั้งสองโหมดมีหน้าตาเหมือนกัน: ตารางช่วงถนนละ ~500 เมตร
พร้อมคุณลักษณะที่โมเดลต้องใช้ (ความโค้ง จำนวนเลน ความเร็วจำกัด ทางแยกใกล้เคียง)
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from ..config import PATHS, Settings, get_settings
from ..features.schema import DEFAULT_SPEED_BY_RANK, highway_rank
from ..utils.geo import curvature, midpoint, path_length_m, split_path

OUTPUT_PATH = PATHS["data_interim"] / "road_points.parquet"
EARTH_RADIUS_M = 6_371_000.0


# ---------------------------------------------------------------
# แปลงค่าจาก OSM ที่มักเป็นข้อความปนตัวเลข
# ---------------------------------------------------------------

def parse_int(value: Any, default: int) -> int:
    """OSM เก็บค่าเป็นข้อความ และบางครั้งเป็นลิสต์ เช่น ['2','3']"""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return default
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    match = re.search(r"\d+", str(value))
    return int(match.group()) if match else default


def parse_speed(value: Any, rank: int) -> int:
    """แปลงค่า maxspeed เป็น กม./ชม. ไม่มีค่าก็เดาจากระดับถนน"""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return DEFAULT_SPEED_BY_RANK.get(rank, 60)
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None

    text = str(value).lower()
    match = re.search(r"\d+", text)
    if not match:
        return DEFAULT_SPEED_BY_RANK.get(rank, 60)

    speed = int(match.group())
    if "mph" in text:
        speed = int(speed * 1.609)
    return max(20, min(speed, 140))


def first_value(value: Any) -> Any:
    """แท็กของ OSM เป็นลิสต์ได้เมื่อเส้นถูกรวมมาจากหลายเส้น เอาค่าแรกพอ"""
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value


# ---------------------------------------------------------------
# หาทางแยก
# ---------------------------------------------------------------

def find_junctions(edge_coords: Sequence[Sequence[Tuple[float, float]]]) -> np.ndarray:
    """หาพิกัดทางแยกจากปลายเส้นถนนที่ถูกใช้ร่วมกันตั้งแต่ 3 เส้นขึ้นไป

    ปลายเส้นที่มีถนนมาบรรจบกัน 3 สายขึ้นไปคือทางแยก ส่วนจุดที่มีแค่ 2 สาย
    คือถนนเส้นเดียวกันที่ถูกตัดเป็นท่อน ไม่ใช่แยก
    """
    counter: Dict[Tuple[float, float], int] = {}
    for coords in edge_coords:
        if len(coords) < 2:
            continue
        for end in (coords[0], coords[-1]):
            key = (round(end[0], 5), round(end[1], 5))
            counter[key] = counter.get(key, 0) + 1

    junctions = [k for k, v in counter.items() if v >= 3]
    return np.array(junctions, dtype=float) if junctions else np.empty((0, 2))


def count_junctions_near(
    mid_points: np.ndarray, junctions: np.ndarray, radius_m: float
) -> np.ndarray:
    """นับจำนวนทางแยกในรัศมีที่กำหนดรอบจุดกึ่งกลางของแต่ละช่วงถนน

    ใช้ BallTree แบบ haversine ซึ่งเร็วกว่าการเทียบทุกคู่มหาศาล
    (จุดหลักแสน × แยกหลักหมื่น จะเป็นหลายพันล้านคู่ถ้าทำตรง ๆ)
    """
    if len(mid_points) == 0 or len(junctions) == 0:
        return np.zeros(len(mid_points), dtype=int)

    from sklearn.neighbors import BallTree

    # BallTree แบบ haversine ต้องการเรเดียนและลำดับ (lat, lon)
    tree = BallTree(np.radians(junctions), metric="haversine")
    counts = tree.query_radius(
        np.radians(mid_points), r=radius_m / EARTH_RADIUS_M, count_only=True
    )
    return counts.astype(int)


# ---------------------------------------------------------------
# แปลงเส้นถนนเป็นช่วง ๆ
# ---------------------------------------------------------------

def build_segments(
    edges: List[Dict[str, Any]],
    settings: Optional[Settings] = None,
) -> pd.DataFrame:
    """ตัดทุกเส้นถนนเป็นช่วงเท่า ๆ กัน แล้วคำนวณคุณลักษณะของแต่ละช่วง

    ``edges`` แต่ละรายการต้องมี ``coords`` (ลิสต์ของ (lat, lon)) และแท็กจาก OSM
    """
    settings = settings or get_settings()
    seg_len = float(settings.get("segmentation.length_m", 500))
    junction_radius = float(settings.get("segmentation.junction_radius_m", 200))

    print(f"กำลังตัดถนน {len(edges):,} เส้นเป็นช่วงละ {seg_len:.0f} เมตร ...")

    rows: List[Dict[str, Any]] = []
    all_coords = [e["coords"] for e in edges]

    for edge in edges:
        coords = edge["coords"]
        if len(coords) < 2:
            continue

        highway = str(first_value(edge.get("highway")) or "residential")
        rank = highway_rank(highway)

        for piece in split_path(coords, seg_len):
            if len(piece) < 2:
                continue
            mid = midpoint(piece)
            rows.append(
                {
                    "lat": mid[0],
                    "lon": mid[1],
                    "road_name": str(first_value(edge.get("name")) or f"ถนน{highway}"),
                    "province": edge.get("province", ""),
                    "highway_rank": rank,
                    "lanes": parse_int(first_value(edge.get("lanes")), max(1, rank - 1)),
                    "speed_limit": parse_speed(first_value(edge.get("maxspeed")), rank),
                    "curvature": round(curvature(piece), 3),
                    "is_oneway": int(bool(first_value(edge.get("oneway")))),
                    "length_m": round(path_length_m(piece), 1),
                }
            )

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    print(f"ได้ช่วงถนน {len(df):,} ช่วง — กำลังนับทางแยก")

    junctions = find_junctions(all_coords)
    df["junction_count"] = count_junctions_near(
        df[["lat", "lon"]].to_numpy(), junctions, junction_radius
    )
    df["is_intersection"] = (df["junction_count"] >= 2).astype(int)

    df.insert(0, "point_id", [f"SEG{i:07d}" for i in range(len(df))])
    print(f"พบทางแยก {len(junctions):,} จุด")
    return df


# ---------------------------------------------------------------
# โหมด area — OSMnx
# ---------------------------------------------------------------

def from_osmnx(settings: Optional[Settings] = None) -> pd.DataFrame:
    """ดึงถนนของพื้นที่เดียวด้วย OSMnx"""
    import osmnx as ox

    settings = settings or get_settings()
    place = settings.get("area.place")
    center = settings.get("area.center")
    radius = int(settings.get("area.radius_m", 8000))

    print(f"กำลังดึงถนนจาก OpenStreetMap รอบ ๆ {place or center} รัศมี {radius} ม.")
    print("(ขั้นนี้ใช้เวลาสักครู่ ขึ้นกับความเร็วของเซิร์ฟเวอร์ Overpass)")

    if center:
        graph = ox.graph_from_point(tuple(center), dist=radius, network_type="drive", simplify=True)
    else:
        graph = ox.graph_from_place(place, network_type="drive", simplify=True)

    _, edges = ox.graph_to_gdfs(graph)
    print(f"ได้ถนน {len(edges):,} เส้น")

    records: List[Dict[str, Any]] = []
    for _, row in edges.iterrows():
        geometry = row.get("geometry")
        if geometry is None:
            continue
        # shapely เก็บเป็น (x=lon, y=lat) แต่ระบบเราใช้ (lat, lon)
        coords = [(y, x) for x, y in geometry.coords]
        records.append(
            {
                "coords": coords,
                "highway": row.get("highway"),
                "name": row.get("name"),
                "lanes": row.get("lanes"),
                "maxspeed": row.get("maxspeed"),
                "oneway": row.get("oneway"),
                "province": str(place or ""),
            }
        )

    return build_segments(records, settings)


# ---------------------------------------------------------------
# โหมด country — pyrosm + ไฟล์ PBF
# ---------------------------------------------------------------

def download_pbf(url: str, dest: Optional[Path] = None) -> Path:
    """ดาวน์โหลดไฟล์ OSM ของทั้งประเทศ (ข้ามถ้ามีอยู่แล้ว)"""
    import requests

    dest = Path(dest) if dest else PATHS["data_raw"] / "thailand-latest.osm.pbf"
    dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.exists() and dest.stat().st_size > 1_000_000:
        size_mb = dest.stat().st_size / 1048576
        print(f"ใช้ไฟล์ที่ดาวน์โหลดไว้แล้ว: {dest} ({size_mb:.0f} MB)")
        return dest

    print(f"กำลังดาวน์โหลด {url}")
    print("ไฟล์ขนาดราว 311 MB — ทำครั้งเดียว ครั้งต่อไปจะใช้ไฟล์เดิม")

    with requests.get(url, stream=True, timeout=600) as res:
        res.raise_for_status()
        total = int(res.headers.get("content-length", 0))
        done = 0
        step = max(total // 20, 1)
        next_mark = step

        with open(dest, "wb") as fh:
            for chunk in res.iter_content(chunk_size=1 << 20):
                fh.write(chunk)
                done += len(chunk)
                if total and done >= next_mark:
                    print(f"  {done / total * 100:.0f}%  ({done / 1048576:.0f} MB)")
                    next_mark += step

    print(f"ดาวน์โหลดเสร็จ: {dest}")
    return dest


def from_pyrosm(settings: Optional[Settings] = None) -> pd.DataFrame:
    """อ่านถนนสายหลักทั้งประเทศจากไฟล์ PBF"""
    from pyrosm import OSM

    settings = settings or get_settings()
    url = settings.get("area.pbf_url")
    classes = list(settings.get("area.highway_classes", ["motorway", "trunk", "primary"]))

    path = download_pbf(url)

    print("กำลังอ่านโครงข่ายถนนจากไฟล์ PBF (ใช้เวลาและหน่วยความจำพอสมควร) ...")
    osm = OSM(str(path))
    network = osm.get_network(network_type="driving")

    if network is None or network.empty:
        print("อ่านถนนไม่ได้จากไฟล์ PBF")
        return pd.DataFrame()

    print(f"ได้ถนนทั้งหมด {len(network):,} เส้น — คัดเฉพาะ {', '.join(classes)}")
    network = network[network["highway"].isin(classes)]
    print(f"เหลือ {len(network):,} เส้นหลังคัดกรอง")

    records: List[Dict[str, Any]] = []
    for row in network.itertuples():
        geometry = getattr(row, "geometry", None)
        if geometry is None:
            continue

        # ถนนบางเส้นเป็น MultiLineString ต้องแยกเป็นเส้นย่อยก่อน
        parts = geometry.geoms if geometry.geom_type == "MultiLineString" else [geometry]
        for part in parts:
            coords = [(y, x) for x, y in part.coords]
            if len(coords) < 2:
                continue
            records.append(
                {
                    "coords": coords,
                    "highway": getattr(row, "highway", None),
                    "name": getattr(row, "name", None),
                    "lanes": getattr(row, "lanes", None),
                    "maxspeed": getattr(row, "maxspeed", None),
                    "oneway": getattr(row, "oneway", None),
                    "province": "",
                }
            )

    return build_segments(records, settings)


# ---------------------------------------------------------------
# ตัวจัดการหลัก
# ---------------------------------------------------------------

def fetch(settings: Optional[Settings] = None) -> pd.DataFrame:
    """ดึงถนนตามโหมดที่ตั้งไว้ ถ้าล้มเหลวจะถอยไปใช้จุดถนนจำลอง"""
    settings = settings or get_settings()
    mode = settings.area_mode

    try:
        if mode == "country":
            return from_pyrosm(settings)
        return from_osmnx(settings)
    except ImportError as exc:
        print(f"ไม่ได้ติดตั้งไลบรารีที่ต้องใช้: {exc}")
    except Exception as exc:
        print(f"ดึงถนนไม่สำเร็จ: {type(exc).__name__}: {exc}")

    print("ถอยไปใช้จุดถนนจำลองแทน เพื่อให้ระบบยังรันต่อได้")
    from ..features.mock import make_road_points

    return make_road_points(settings)


def save(df: pd.DataFrame, path: Optional[Path] = None) -> Path:
    path = Path(path) if path else OUTPUT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path
