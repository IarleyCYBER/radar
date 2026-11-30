"""Restaura um backup do SQLite com verificação. Uso: python restore.py <backup.db> <destino.db>
O banco atual (se existir) é preservado como <destino>.antes-da-restauracao-<data>.db. Pare web e worker antes."""
import shutil
import sqlite3
import sys
import time
from pathlib import Path

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
if sqlite3.connect(src).execute("PRAGMA integrity_check").fetchone()[0] != "ok":
    sys.exit("Backup corrompido: restauração cancelada.")
if dst.exists():
    keep = dst.with_name(f"{dst.stem}.antes-da-restauracao-{time.strftime('%Y%m%d-%H%M%S')}.db")
    shutil.copy2(dst, keep)
    print(f"Banco atual preservado em {keep}")
    for ext in ("-wal", "-shm"):
        Path(str(dst) + ext).unlink(missing_ok=True)
out = sqlite3.connect(dst)
sqlite3.connect(src).backup(out)
ok = out.execute("PRAGMA integrity_check").fetchone()[0]
migr = out.execute("SELECT GROUP_CONCAT(version) FROM schema_migrations").fetchone()[0]
print(f"Restaurado {src} -> {dst}: integridade={ok}; migrações={migr}")
