"""Inicia o servidor ZEUS RADAR. Uso: python backend/run.py [--host 0.0.0.0] [--port 8765]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    uvicorn.run("adradar.app:app", host=a.host, port=a.port, workers=a.workers, proxy_headers=True, forwarded_allow_ips="*", log_level="info")
