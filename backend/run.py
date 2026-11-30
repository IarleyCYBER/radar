"""Inicia o servidor ZEUS RADAR. Uso: python backend/run.py [--host 0.0.0.0] [--port 8765] (ou variável PORT)"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 8765))  # PORT: definido por Railway/Render
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    uvicorn.run("adradar.app:app", host=a.host, port=a.port, workers=a.workers, proxy_headers=False, log_level="info")
    # proxy_headers=False: o IP real é decidido só em adradar/http.py:client_ip (proxy assinado ou
    # ZEUS_TRUST_PROXY=1). Com forwarded_allow_ips="*" qualquer um falsificaria o IP via X-Forwarded-For.
