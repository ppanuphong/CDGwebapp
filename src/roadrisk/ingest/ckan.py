"""ตัวช่วยคุยกับ data.go.th (ระบบ CKAN)

ข้อมูลเปิดของไทยมีความยุ่งเหยิงตามธรรมชาติ ไฟล์นี้จัดการปัญหาที่เจอจริงทั้งหมด

  1. **รหัสอักขระ** บางไฟล์เป็น UTF-8 บางไฟล์เป็น TIS-620/CP874 (มาตรฐานไทยเดิม)
     ถ้าเดาผิดจะได้ตัวอักษรขยะทั้งไฟล์ จึงต้องลองหลายแบบแล้วเลือกที่อ่านออก
  2. **403 Forbidden** เซิร์ฟเวอร์บางแห่งปฏิเสธถ้าไม่มี User-Agent แบบเบราว์เซอร์
  3. **โครงสร้างต่างกัน** แต่ละจังหวัดตั้งชื่อคอลัมน์ไม่เหมือนกัน บางชุดมีพิกัด
     บางชุดมีแค่ยอดรวมรายอำเภอ
  4. **ลิงก์ตาย** resource จำนวนไม่น้อยชี้ไปที่ Google Maps หรือหน้าเว็บ ไม่ใช่ไฟล์ข้อมูล

ทุกฟังก์ชันออกแบบให้ "ล้มแบบไม่พัง": ดึงไม่ได้ก็ข้ามไป ไม่หยุดทั้งกระบวนการ
"""
from __future__ import annotations

import csv
import io
from typing import Any, Dict, Iterable, List, Optional

import requests

# รหัสอักขระไทยแบบเดิม ใช้เมื่อถอดเป็น UTF-8 ไม่ผ่าน (ดู decode_bytes)
LEGACY_ENCODINGS = ["cp874", "tis-620", "iso-8859-11", "latin-1"]

# บางเซิร์ฟเวอร์ตอบ 403 ถ้าไม่ระบุ User-Agent เหมือนเบราว์เซอร์
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "*/*",
}

TIMEOUT = 45
MACHINE_FORMATS = {"CSV", "XLSX", "XLS", "JSON", "GEOJSON"}


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def search_datasets(base_url: str, query: str, rows: int = 20) -> List[Dict[str, Any]]:
    """ค้นหาชุดข้อมูลจาก CKAN ด้วยคำค้น"""
    try:
        res = _session().get(
            f"{base_url}/package_search",
            params={"q": query, "rows": rows},
            timeout=TIMEOUT,
        )
        res.raise_for_status()
        payload = res.json()
        return payload.get("result", {}).get("results", [])
    except Exception as exc:
        print(f"  ค้นหา '{query}' ไม่สำเร็จ: {type(exc).__name__}")
        return []


def machine_readable_resources(dataset: Dict[str, Any]) -> List[Dict[str, Any]]:
    """คัดเฉพาะไฟล์ที่เครื่องอ่านได้ ทิ้งลิงก์ที่ชี้ไปหน้าเว็บ"""
    out = []
    for res in dataset.get("resources", []):
        fmt = (res.get("format") or "").upper().strip()
        url = res.get("url") or ""
        if fmt in MACHINE_FORMATS and url.startswith("http"):
            # ลิงก์ Google Maps ถูกติดป้ายว่าเป็น CSV อยู่บ่อย ๆ แต่ไม่ใช่ข้อมูล
            if "google.com/maps" in url:
                continue
            out.append({"format": fmt, "url": url, "name": res.get("name", ""), "id": res.get("id")})
    return out


def decode_bytes(raw: bytes) -> str:
    """ถอดรหัสไฟล์ข้อความโดยเดารหัสอักขระให้ถูก

    ลำดับการตัดสินใจ

      1. **ลอง UTF-8 ก่อนเสมอ** UTF-8 ตรวจสอบความถูกต้องของตัวเองได้ในตัว
         ลำดับไบต์ของ TIS-620 แทบไม่มีทางประกอบกันเป็น UTF-8 ที่ถูกต้อง
         ดังนั้นถ้าถอดผ่านโดยไม่มี error ก็คือ UTF-8 แน่นอน

      2. ถ้าไม่ผ่านค่อยลองรหัสไทยแบบเดิม แล้วเลือกอันที่ได้อักษรไทยมากที่สุด

    ข้อ 1 สำคัญมาก: ถ้าเอาไบต์ UTF-8 ภาษาไทยไปถอดเป็น CP874 จะได้อักษรไทย
    ที่อ่านไม่รู้เรื่อง ("เธ\\x88เธฑ...") ซึ่ง *มีจำนวนตัวอักษรไทยมากกว่า* ต้นฉบับ
    ราวสามเท่า การนับจำนวนอักษรไทยอย่างเดียวจึงเลือกผิดเสมอ
    """
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass

    best_text = ""
    best_score = -1.0

    for enc in LEGACY_ENCODINGS:
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue

        # อักษรไทยอยู่ในช่วง U+0E00-U+0E7F
        thai = sum(1 for ch in text if "฀" <= ch <= "๿")
        broken = text.count("�")
        score = thai - broken * 10

        if score > best_score:
            best_score = score
            best_text = text

    # ถอดไม่ผ่านสักรหัส (ไม่ควรเกิดเพราะ latin-1 รับได้ทุกไบต์) — คืนแบบยอมให้เสีย
    return best_text or raw.decode("utf-8", errors="replace")


def fetch_text(url: str, session: Optional[requests.Session] = None) -> Optional[str]:
    """ดาวน์โหลดไฟล์ข้อความพร้อมเดารหัสอักขระ คืน None เมื่อดึงไม่ได้"""
    session = session or _session()
    try:
        res = session.get(url, timeout=TIMEOUT)
        res.raise_for_status()
        return decode_bytes(res.content)
    except Exception as exc:
        print(f"  ดาวน์โหลดไม่สำเร็จ ({type(exc).__name__}): {url[:80]}")
        return None


def fetch_bytes(url: str, session: Optional[requests.Session] = None) -> Optional[bytes]:
    """ดาวน์โหลดไฟล์ไบนารี (ใช้กับ .xlsx)"""
    session = session or _session()
    try:
        res = session.get(url, timeout=TIMEOUT)
        res.raise_for_status()
        return res.content
    except Exception as exc:
        print(f"  ดาวน์โหลดไม่สำเร็จ ({type(exc).__name__}): {url[:80]}")
        return None


def sniff_delimiter(sample: str) -> str:
    """เดาว่าไฟล์คั่นด้วยอะไร — ไทยใช้ทั้งจุลภาคและ tab"""
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except Exception:
        # นับตัวคั่นในบรรทัดแรกแล้วเลือกตัวที่พบมากที่สุด
        first = sample.splitlines()[0] if sample else ""
        counts = {d: first.count(d) for d in [",", ";", "\t", "|"]}
        best = max(counts, key=counts.get)
        return best if counts[best] > 0 else ","


def read_table(url: str, fmt: str, session: Optional[requests.Session] = None):
    """อ่าน resource หนึ่งรายการเป็น DataFrame คืน None เมื่ออ่านไม่ได้"""
    import pandas as pd

    fmt = fmt.upper()

    if fmt in ("XLSX", "XLS"):
        raw = fetch_bytes(url, session)
        if raw is None:
            return None
        try:
            return pd.read_excel(io.BytesIO(raw))
        except Exception as exc:
            print(f"  อ่าน Excel ไม่ได้ ({type(exc).__name__}): {url[:80]}")
            return None

    if fmt in ("JSON", "GEOJSON"):
        raw = fetch_text(url, session)
        if raw is None:
            return None
        try:
            return pd.read_json(io.StringIO(raw))
        except Exception:
            return None

    # CSV และรูปแบบข้อความอื่น ๆ
    text = fetch_text(url, session)
    if not text or len(text.strip()) < 10:
        return None

    # ไฟล์ที่จริง ๆ เป็น HTML (หน้า error หรือหน้าเว็บ) จะขึ้นต้นด้วยแท็ก
    if text.lstrip()[:20].lower().startswith(("<!doctype", "<html")):
        return None

    try:
        return pd.read_csv(io.StringIO(text), sep=sniff_delimiter(text[:2000]))
    except Exception as exc:
        print(f"  อ่าน CSV ไม่ได้ ({type(exc).__name__}): {url[:80]}")
        return None


def harvest(base_url: str, queries: Iterable[str], max_datasets: int = 40) -> List[Dict[str, Any]]:
    """ค้นหาและรวบรวมรายการ resource ที่น่าจะใช้ได้จากทุกคำค้น

    คืนลิสต์ของ dict ที่มี url, format, ชื่อชุดข้อมูล และหน่วยงานเจ้าของ
    """
    seen_urls = set()
    found: List[Dict[str, Any]] = []

    for query in queries:
        datasets = search_datasets(base_url, query, rows=max_datasets)
        print(f"  คำค้น '{query}' พบ {len(datasets)} ชุดข้อมูล")

        for ds in datasets:
            org = (ds.get("organization") or {}).get("title", "")
            for res in machine_readable_resources(ds):
                if res["url"] in seen_urls:
                    continue
                seen_urls.add(res["url"])
                found.append(
                    {
                        **res,
                        "dataset_title": ds.get("title", ""),
                        "organization": org,
                    }
                )

    return found
