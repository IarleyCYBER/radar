"""Worker dos agentes ZEUS — processo independente para operação 24/7 na nuvem.

Uso: python backend/worker.py [--concurrency 4]
Roda o agendador (avisos de teste, retenção) e o runtime dos agentes, sem depender do servidor web,
do computador do proprietário ou do aplicativo desktop. Vários workers podem rodar em paralelo:
cada tarefa é reservada de forma atômica no banco.
"""
import argparse
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from adradar import db  # noqa: E402
from adradar.agents.runtime import Worker, ensure_agents  # noqa: E402
from adradar.services.monitoring import Scheduler  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--concurrency", type=int, default=4)
    a = ap.parse_args()
    db.migrate()
    ensure_agents()
    sched = Scheduler()
    sched.start()
    w = Worker(concurrency=a.concurrency, kind="cloud-worker")
    signal.signal(signal.SIGTERM, lambda *_: w.stop())
    print(f"ZEUS worker {w.id} iniciado (concorrência {a.concurrency})", flush=True)
    w.run_forever()
