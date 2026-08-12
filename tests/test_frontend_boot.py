"""รันหน้าเว็บจริงใน jsdom เพื่อยืนยันว่าปุ่มใช้งานได้

เทสต์นี้ต้องมี Node.js และ jsdom ถ้าไม่มีจะข้ามไป (ไม่ทำให้ชุดทดสอบล้ม)
ติดตั้งด้วย:  npm install jsdom

ทำไมต้องถึงขั้นรันจริง: การตรวจ syntax และตรวจว่า id ตรงกัน ผ่านหมดทั้งที่
หน้าเว็บกดอะไรไม่ได้เลย เพราะปัญหาอยู่ที่ลำดับการทำงานตอนรัน — ขั้นตอนหนึ่ง
ของการเริ่มระบบพัง แล้วขั้นที่เหลือรวมถึงการผูก event ให้ปุ่มไม่ได้ทำงานต่อ
มีแต่การรันจริงเท่านั้นที่จับได้
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tools" / "check_boot.js"


def _node_with_jsdom() -> str | None:
    """คืน path ของ node ถ้าใช้งานได้และมี jsdom ติดตั้งอยู่"""
    node = shutil.which("node")
    if not node:
        return None
    probe = subprocess.run(
        [node, "-e", "require('jsdom')"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return node if probe.returncode == 0 else None


def test_page_boots_and_buttons_work():
    """ปุ่มต้องกดได้ทั้งกรณีปกติและกรณีที่แผนที่โหลดไม่สำเร็จ"""
    node = _node_with_jsdom()
    if node is None:
        pytest.skip("ต้องมี Node.js และ jsdom (npm install jsdom) จึงจะรันเทสต์นี้ได้")

    result = subprocess.run(
        [node, str(CHECKER)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 0, (
        "หน้าเว็บเริ่มระบบไม่ผ่าน:\n" + result.stdout + result.stderr
    )
