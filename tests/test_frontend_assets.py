"""ตรวจความถูกต้องของไฟล์หน้าเว็บโดยไม่ต้องเปิดเบราว์เซอร์

ทำไมต้องมีไฟล์นี้: บั๊กที่ร้ายแรงที่สุดของหน้าเว็บที่ผ่านมาไม่ใช่ syntax error
แต่เป็นเรื่องที่คอมไพเลอร์ไม่มีทางจับได้ — CSS ที่ทำให้แผงโปร่งใสคลุมทั้งจอ
จนกดอะไรไม่ได้เลย และ JS ที่อ้างถึง id ที่ไม่มีอยู่จริง

เทสต์ชุดนี้จับสองอย่างนั้นได้ด้วยการอ่านไฟล์ตรง ๆ
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
HTML_PATH = FRONTEND / "index.html"
CSS_PATH = FRONTEND / "css" / "style.css"


@pytest.fixture(scope="module")
def html() -> str:
    return HTML_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def css() -> str:
    """CSS ที่ตัดคอมเมนต์ออกแล้ว กันการจับคำที่อยู่ในคำอธิบาย"""
    return re.sub(r"/\*.*?\*/", "", CSS_PATH.read_text(encoding="utf-8"), flags=re.S)


@pytest.fixture(scope="module")
def html_ids(html: str) -> set:
    return set(re.findall(r'id="([^"]+)"', html))


def _rules(css: str):
    return re.findall(r"([^{}]+)\{([^{}]*)\}", css)


# ---------------------------------------------------------------
# บั๊กที่เคยทำให้ทั้งหน้าคลิกไม่ได้
# ---------------------------------------------------------------

def test_hidden_attribute_is_enforced(css: str):
    """ต้องมีกฎบังคับให้ attribute hidden ชนะกฎ display ของคลาสเสมอ

    เบราว์เซอร์ตั้ง ``[hidden] { display: none }`` ไว้ใน user-agent stylesheet
    แต่กฎที่เราเขียนเอง (author) ชนะ user-agent เสมอไม่ว่า specificity จะต่ำแค่ไหน
    ดังนั้น ``.sheet-backdrop { display: grid }`` จะทำให้แผงฟอร์มที่มี hidden
    ยังถูกแสดงอยู่ — และเพราะมันเป็น position:fixed inset:0 z-index:60 opacity:0
    มันจึงคลุมทั้งจอแบบมองไม่เห็นและดูดคลิกทุกครั้ง กดอะไรไม่ได้เลยทั้งหน้า
    """
    assert re.search(r"\[hidden\]\s*\{[^}]*display:\s*none\s*!important", css), (
        "ขาดกฎ [hidden] { display: none !important; } — "
        "แผงที่ตั้ง display ไว้จะไม่ถูกซ่อนจริงและอาจคลุมจนคลิกไม่ได้"
    )


def test_fullscreen_overlays_are_hidden_by_default(html: str, css: str):
    """overlay เต็มจอทุกตัวต้องเริ่มต้นด้วย attribute hidden

    ถ้าลืมใส่ hidden แผงจะคลุมจอตั้งแต่โหลดหน้าเสร็จ
    """
    # หาคลาสที่คลุมเต็มจอและยังรับคลิกอยู่
    blocking = set()
    for selector, body in _rules(css):
        flat = body.replace("\n", " ")
        if "inset: 0" in flat and "pointer-events: none" not in flat:
            for cls in re.findall(r"\.([a-zA-Z][\w-]*)", selector):
                blocking.add(cls)

    for cls in blocking:
        for match in re.finditer(r"<\w+[^>]*\bclass=\"([^\"]*)\"[^>]*>", html):
            tag = match.group(0)
            if cls not in match.group(1).split():
                continue
            # id="map" เป็นตัวแผนที่เอง ต้องรับคลิกอยู่แล้ว
            if 'id="map"' in tag:
                continue
            assert re.search(r"\bhidden\b", tag.replace("aria-hidden", "")), (
                f"element ที่ใช้คลาส .{cls} คลุมเต็มจอแต่ไม่ได้ตั้ง hidden ไว้: {tag[:90]}"
            )


# ---------------------------------------------------------------
# ความสอดคล้องระหว่าง HTML กับ JS
# ---------------------------------------------------------------

def test_every_js_element_reference_exists(html_ids: set):
    """ทุก id ที่ JS ไปหยิบต้องมีอยู่จริงใน HTML

    ถ้าไม่มี โค้ดจะพังตอน runtime เป็น "null is not an object" ซึ่งหยุดการทำงาน
    ของสคริปต์ทั้งก้อน ทำให้ปุ่มที่เหลือทั้งหน้าไม่ถูกผูก event เลย
    """
    missing = []
    for path in sorted((FRONTEND / "js").glob("*.js")):
        source = path.read_text(encoding="utf-8")
        refs = re.findall(r"\$\('#([A-Za-z0-9_-]+)'\)", source)
        refs += re.findall(r"getElementById\('([A-Za-z0-9_-]+)'\)", source)
        for ref in refs:
            if ref not in html_ids:
                missing.append(f"{path.name} -> #{ref}")

    assert not missing, "JS อ้างถึง id ที่ไม่มีใน HTML: " + ", ".join(missing)


def test_all_scripts_exist_and_load_in_order(html: str):
    """ไฟล์สคริปต์ต้องมีอยู่จริง และต้องโหลดตามลำดับที่พึ่งพากัน"""
    scripts = re.findall(r'<script src="(js/[^"]+)"', html)

    for src in scripts:
        assert (FRONTEND / src).exists(), f"index.html อ้างถึง {src} ที่ไม่มีอยู่"

    on_disk = {f"js/{p.name}" for p in (FRONTEND / "js").glob("*.js")}
    assert on_disk == set(scripts), (
        f"ไฟล์ JS ที่ไม่ได้ถูกโหลดใน index.html: {sorted(on_disk - set(scripts))}"
    )

    # app.js ประกอบทุกอย่างเข้าด้วยกัน จึงต้องโหลดหลังโมดูลที่มันเรียกใช้
    order = {name: i for i, name in enumerate(scripts)}
    for dependency in ("js/config.js", "js/utils.js", "js/store.js", "js/map.js",
                       "js/hud.js", "js/forecast.js", "js/modelinfo.js",
                       "js/riskapi.js", "js/vehicle.js"):
        assert order[dependency] < order["js/app.js"], (
            f"{dependency} ต้องโหลดก่อน js/app.js"
        )


def test_mode_switch_targets_existing_panels(html: str, html_ids: set):
    """ทุกปุ่มสลับโหมดต้องมีแผงรองรับจริง

    ตั้งชื่อ id เป็น panel + ชื่อโหมดแบบ PascalCase ถ้าเพิ่มโหมดใหม่แล้วลืมสร้างแผง
    หรือสะกดไม่ตรง เทสต์นี้จะฟ้องทันทีแทนที่จะไปเจอตอนกดแล้วจอว่าง
    """
    modes = re.findall(r'data-mode="(\w+)"', html)
    assert set(modes) == {"reports", "forecast", "model"}, f"โหมดที่พบ: {modes}"

    for mode in modes:
        panel_id = "panel" + mode[0].upper() + mode[1:]
        assert panel_id in html_ids, f"โหมด '{mode}' ไม่มีแผง #{panel_id}"
