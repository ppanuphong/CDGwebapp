"""เปิดเว็บแผนที่ 3 มิติด้วยเซิร์ฟเวอร์ไฟล์ธรรมดา

ต้องเสิร์ฟผ่าน http:// ไม่ใช่เปิดไฟล์ตรง ๆ เพราะเบราว์เซอร์ไม่อนุญาตให้ใช้
Geolocation บนโปรโตคอล file://  (localhost ถือว่าปลอดภัยแล้ว)

    python scripts/serve_frontend.py            เปิดที่พอร์ต 8123
    python scripts/serve_frontend.py --port 9000
"""
from __future__ import annotations

import argparse
import functools
import http.server
import socketserver
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def main() -> int:
    parser = argparse.ArgumentParser(description="เปิดเว็บแผนที่เตือนภัย")
    parser.add_argument("--port", type=int, default=8123)
    parser.add_argument("--no-open", action="store_true", help="ไม่ต้องเปิดเบราว์เซอร์ให้")
    args = parser.parse_args()

    if not FRONTEND.exists():
        print(f"ไม่พบโฟลเดอร์ {FRONTEND}")
        return 1

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FRONTEND))
    socketserver.TCPServer.allow_reuse_address = True

    with socketserver.TCPServer(("127.0.0.1", args.port), handler) as httpd:
        url = f"http://127.0.0.1:{args.port}"
        print(f"เปิดเว็บที่ {url}  (กด Ctrl+C เพื่อหยุด)")
        if not args.no_open:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nปิดเซิร์ฟเวอร์แล้ว")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
