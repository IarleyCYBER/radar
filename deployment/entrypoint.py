"""Entrada do container: deixa o volume de dados gravável e roda o serviço sem privilégios de root.

Hospedagens como o Railway montam o volume como root; o serviço (uid 10001) não conseguiria
gravar o banco. Aqui o container inicia como root só para ajustar o dono de /data e, em
seguida, troca definitivamente para o usuário sem privilégios antes de executar o comando.
"""
import os
import sys

UID = GID = 10001
DATA = os.environ.get("ZEUS_DATA_DIR", "/data")

if os.getuid() == 0:
    os.makedirs(DATA, exist_ok=True)
    for root, dirs, files in os.walk(DATA):
        for path in [root, *(os.path.join(root, n) for n in dirs + files)]:
            try:
                os.lchown(path, UID, GID)
            except OSError:
                pass
    os.setgroups([])
    os.setgid(GID)
    os.setuid(UID)
    if os.getuid() == 0:  # nunca seguir como root
        sys.exit("falha ao remover privilégios de root")

cmd = sys.argv[1:] or ["python", "backend/run.py", "--host", "0.0.0.0"]
os.execvp(cmd[0], cmd)
