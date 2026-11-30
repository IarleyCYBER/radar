"""Backup consistente do SQLite (API de backup online) com retenção. Uso: python backup.py <db> <pasta> <dias_retencao>"""
import sqlite3
import sys
import time
from pathlib import Path

db, folder, keep = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 30
folder.mkdir(parents=True, exist_ok=True)
dest = folder / f"adradar-{time.strftime('%Y%m%d-%H%M%S')}.db"
src = sqlite3.connect(db)
out = sqlite3.connect(dest)
src.backup(out)
out.close()
src.close()
ok = sqlite3.connect(dest).execute("PRAGMA integrity_check").fetchone()[0]
print(f"backup {dest} integrity={ok}")
for f in sorted(folder.glob("adradar-*.db"))[:-keep]:
    f.unlink()
if ok != "ok":
    sys.exit(1)
