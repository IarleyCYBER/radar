"""Teste da imagem de produção: sobe o container como a hospedagem faz e verifica o essencial.

Uso: python deployment/smoke_container.py <imagem>   (requer docker e PyJWT)

Verifica: modo produção com segredos reais, porta via PORT, bloqueio de acesso direto (só proxy
assinado), API sem cache, interface com CSP, cadastro/login, processo sem root, dono do volume,
persistência após reinício e o worker de agentes em processo separado.
"""
import base64
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

import jwt

IMG = sys.argv[1]
NAME, WORKER, VOL, PORT = "zeus-smoke", "zeus-smoke-worker", "zeus-smoke-data", 9100
PROXY_SECRET = "ci-" + secrets.token_hex(24)
ENV = {
    "ZEUS_ENV": "production", "ZEUS_PUBLIC_URL": "https://zeus-ci.example.com",
    "ZEUS_JWT_SECRET": secrets.token_urlsafe(48), "ZEUS_HASH_SALT": secrets.token_hex(16),
    "ZEUS_ENCRYPTION_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
    "ZEUS_PROXY_SECRET": PROXY_SECRET, "PORT": str(PORT),
    "ZEUS_OWNER_EMAILS": "dono@zeus.test", "ZEUS_ADMIN_EMAILS": "dono@zeus.test",
}
BASE = f"http://127.0.0.1:{PORT}"
failures = []


def sh(*args, check=True):
    r = subprocess.run(args, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args)}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def env_args():
    return [x for k, v in ENV.items() for x in ("-e", f"{k}={v}")]


def sign():
    return jwt.encode({"iss": "netlify", "exp": int(time.time()) + 60, "deploy_context": "production",
                       "site_url": "https://zeus-ci.example.com", "netlify_id": "ci"}, PROXY_SECRET, algorithm="HS256")


def req(method, path, body=None, signed=True, ip="200.10.10.10", token=None):
    headers = {"content-type": "application/json"}
    if signed:
        headers.update({"x-nf-sign": sign(), "x-nf-client-connection-ip": ip})
    if token:
        headers["authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, headers=headers, method=method), timeout=15) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def check(cond, msg):
    print(("OK   " if cond else "FALHA") + " " + msg)
    if not cond:
        failures.append(msg)


def wait_health(timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        try:
            s, _, b = req("GET", "/api/health", signed=False)
            if s == 200:
                return json.loads(b)
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError("servidor não ficou saudável a tempo")


def jget(b):
    return json.loads(b or b"{}")


def main():
    sh("docker", "run", "-d", "--name", NAME, "-p", f"{PORT}:{PORT}", "-v", f"{VOL}:/data", *env_args(), IMG)
    h = wait_health()
    check(h.get("env") == "production", "saúde OK em modo produção (porta via PORT)")

    s, _, _ = req("GET", "/api/config", signed=False)
    check(s == 403, "acesso direto à API sem assinatura da Netlify é bloqueado (403)")
    s, _, _ = req("GET", "/", signed=False)
    check(s == 403, "acesso direto à interface sem assinatura é bloqueado (403)")

    s, hd, _ = req("GET", "/api/config")
    check(s == 200 and hd.get("cache-control") == "no-store", "API pelo proxy assinado responde e nunca fica em cache")
    s, hd, body = req("GET", "/")
    check(s == 200 and b"<html" in body.lower() and "script-src 'self' blob:" in (hd.get("content-security-policy") or ""),
          "interface servida com CSP")

    cred = {"email": "cliente@zeus.test", "password": "senhaForte123"}
    s, _, b = req("POST", "/api/auth/signup", {"name": "Cliente", **cred, "accept_terms": True, "accept_privacy": True})
    check(s == 200 and jget(b).get("token"), f"cadastro funciona (status {s})")
    tok = jget(b).get("token")
    s, _, b = req("GET", "/api/me", token=tok)
    check(s == 200 and jget(b).get("user", jget(b)).get("email", cred["email"]) == cred["email"], "sessão do cliente válida")

    s, _, b = req("GET", "/api/owner/console/app.js", token=tok)
    check(s == 404, "cliente comum não enxerga a central privada (404)")
    s, _, b = req("POST", "/api/auth/signup", {"name": "Dono", "email": "dono@zeus.test", "password": "senhaForte123",
                                               "accept_terms": True, "accept_privacy": True}, ip="200.10.10.11")
    otok = jget(b).get("token")
    s, hd, b = req("GET", "/api/owner/console/app.js", token=otok)
    check(s == 200 and b"mount" in b and "javascript" in (hd.get("content-type") or ""),
          f"proprietário recebe a central privada (status {s})")
    s, _, b = req("GET", "/api/owner/zeus/state", token=otok)
    check(s == 200 and len(jget(b).get("agents", [])) == 18, "central lista os 18 agentes")
    s, _, body = req("GET", "/app.js")
    check(s == 200 and b"zeus_master" not in body and b"auto_fixer" not in body, "pacote público não contém a central dos agentes")

    top = sh("docker", "top", NAME, "-eo", "pid,uid,args")  # docker top exige a coluna pid
    procs = [ln for ln in top.splitlines() if "run.py" in ln]
    check(bool(procs) and all(ln.split()[1] == "10001" for ln in procs), f"serviço roda sem root (uid 10001): {procs}")
    owner = sh("docker", "exec", "-u", "10001", NAME, "stat", "-c", "%u", "/data/adradar.db")
    check(owner == "10001", "banco no volume pertence ao usuário do serviço")

    sh("docker", "restart", NAME)
    wait_health()
    s, _, b = req("POST", "/api/auth/login", cred)
    check(s == 200 and jget(b).get("token"), "dados persistem no volume após reinício (login OK)")

    sh("docker", "run", "-d", "--name", WORKER, "-v", f"{VOL}:/data", *env_args(), IMG,
       "python", "backend/worker.py", "--concurrency", "1")
    time.sleep(25)
    running = sh("docker", "inspect", "-f", "{{.State.Running}}", WORKER) == "true"
    wlogs = subprocess.run(["docker", "logs", WORKER], capture_output=True, text=True)
    check(running and "Traceback" not in (wlogs.stdout + wlogs.stderr), "worker de agentes roda em processo separado sem erro")
    beats = sh("docker", "exec", "-u", "10001", NAME, "python", "-c",
               "import sqlite3;print(sqlite3.connect('/data/adradar.db').execute('select count(*) from worker_heartbeats').fetchone()[0])")
    check(int(beats or 0) >= 1, f"agentes ativos registram batimento ({beats} worker(s))")

    logs = subprocess.run(["docker", "logs", NAME], capture_output=True, text=True)
    check("Traceback" not in (logs.stdout + logs.stderr), "nenhum erro não tratado nos logs do servidor")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        failures.append(str(e))
        print("ERRO:", e)
    finally:
        if failures:
            for n in (NAME, WORKER):
                r = subprocess.run(["docker", "logs", "--tail", "80", n], capture_output=True, text=True)
                print(f"----- logs {n} -----\n{r.stdout}{r.stderr}")
        for n in (NAME, WORKER):
            subprocess.run(["docker", "rm", "-f", n], capture_output=True)
        subprocess.run(["docker", "volume", "rm", "-f", VOL], capture_output=True)
    print(f"\n{'APROVADO' if not failures else 'REPROVADO'}: {len(failures)} falha(s)")
    sys.exit(1 if failures else 0)
