"""Minhas campanhas (Performance Center), conexões, rastreamento, checkouts, custos, relatórios e importação."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

from .. import db
from ..config import get_settings
from ..http import ApiError, Ctx, api, audit
from ..integrations import checkouts as ck
from ..integrations import meta_marketing as mm
from ..security import decrypt, encrypt, rate_limiter
from ..services import attribution, finance, importer, intelligence, monitoring, reports


def _period(q: dict) -> tuple[date, date]:
    try:
        until = date.fromisoformat(q["until"]) if q.get("until") else db.today()
        since = date.fromisoformat(q["since"]) if q.get("since") else until - timedelta(days=int(q.get("days", 30)) - 1)
    except ValueError:
        raise ApiError(422, "invalid_date", "Data inválida.", "Use o formato AAAA-MM-DD.")
    if since > until:
        raise ApiError(422, "invalid_period", "A data inicial é posterior à final.")
    if (until - since).days > 400:
        raise ApiError(422, "period_too_long", "Período máximo de 400 dias.")
    return since, until


@api("/api/performance")
def performance(ctx: Ctx):
    since, until = _period(ctx.query)
    level = ctx.query.get("level", "campaign")
    if level not in finance.LEVELS:
        raise ApiError(422, "invalid_level", "Nível inválido.")
    model = ctx.query.get("model")
    if model and model not in attribution.MODELS:
        raise ApiError(422, "invalid_model", "Modelo de atribuição inválido.")
    res = finance.compute(ctx.org_id, int(ctx.show_demo), since, until, level, ctx.query.get("account_id"), ctx.query.get("campaign_id"), ctx.query.get("adset_id"), model)
    for r in res["rows"]:
        r["performance_score"] = intelligence.performance_score(r)
    res["totals"]["performance_score"] = intelligence.performance_score(res["totals"])
    res["formulas"] = {"CPA": "investimento em mídia ÷ conversões", "ROAS": "receita atribuída ÷ investimento em mídia", "ROI": "lucro líquido ÷ investimento total",
                       "Ticket médio": "receita bruta ÷ pedidos", "Margem líquida": "lucro líquido ÷ receita líquida",
                       "Receita líquida": "bruta − reembolsos − chargebacks − taxas − impostos", "Lucro líquido": "receita líquida − mídia − comissões − custos cadastrados"}
    res["accounts"] = db.rows("SELECT id, name, source_code, status, currency, last_sync_at, is_demo FROM ad_accounts WHERE org_id = ? AND is_demo = ?", (ctx.org_id, int(ctx.show_demo)))
    res["campaigns"] = db.rows("SELECT id, name, ad_account_id FROM campaigns WHERE org_id = ? AND is_demo = ? ORDER BY name", (ctx.org_id, int(ctx.show_demo)))
    res["models"] = attribution.MODELS
    return res


@api("/api/performance/reconciliation")
def reconciliation(ctx: Ctx):
    since, until = _period(ctx.query)
    return attribution.reconciliation(ctx.org_id, int(ctx.show_demo), str(since), str(until))


class AttributionIn(BaseModel):
    model: str
    window_days: int = Field(ge=1, le=90)


@api("/api/performance/attribution", ["PUT"], body=AttributionIn)
def set_attribution(ctx: Ctx):
    if ctx.body.model not in attribution.MODELS:
        raise ApiError(422, "invalid_model", "Modelo inválido.")
    db.execute("UPDATE organizations SET attribution_model = ?, attribution_window_days = ? WHERE id = ?", (ctx.body.model, ctx.body.window_days, ctx.org_id))
    audit(ctx, "attribution.update", meta=ctx.body.model_dump())
    return {"ok": True}


class CostIn(BaseModel):
    kind: str = Field(pattern="^(product|fee|commission|tax|operational|other|media_other)$")
    description: str = Field(min_length=2, max_length=200)
    amount_cents: int = Field(gt=0, le=10**11)
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    campaign_id: str | None = None
    recurring: str = Field(default="none", pattern="^(none|monthly)$")


@api("/api/costs")
def costs(ctx: Ctx):
    return {"items": db.rows("SELECT c.*, cp.name AS campaign_name FROM costs c LEFT JOIN campaigns cp ON cp.id = c.campaign_id WHERE c.org_id = ? AND c.is_demo = ? ORDER BY c.day DESC",
                             (ctx.org_id, int(ctx.show_demo)))}


@api("/api/costs", ["POST"], body=CostIn)
def add_cost(ctx: Ctx):
    b: CostIn = ctx.body
    if b.campaign_id and not db.one("SELECT id FROM campaigns WHERE id = ? AND org_id = ?", (b.campaign_id, ctx.org_id)):
        raise ApiError(404, "campaign_not_found", "Campanha não encontrada.")
    db.insert("costs", {"id": db.new_id("cst_"), "org_id": ctx.org_id, **b.model_dump(), "is_demo": 0, "created_at": db.now_iso()})
    return costs(ctx)


@api("/api/costs/{id}", ["DELETE"])
def del_cost(ctx: Ctx):
    db.execute("DELETE FROM costs WHERE id = ? AND org_id = ?", (ctx.path["id"], ctx.org_id))
    return costs(ctx)


# ---------------- Conexões: Meta Marketing API ----------------

def _signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().jwt_secret, salt="meta-oauth")


@api("/api/connections")
def connections(ctx: Ctx):
    creds = {c["source_code"]: c for c in db.rows("SELECT id, source_code, expires_at, updated_at, last_event_at, last_error_kind, last_error_at, events_ok, events_duplicate, events_invalid FROM connector_credentials WHERE org_id = ?", (ctx.org_id,))}
    base = get_settings().public_base_url
    srcs = {s["code"]: s for s in monitoring.source_health()}
    meta = {"configured_on_server": mm.configured(), "connected": "meta_marketing" in creds, "expires_at": creds.get("meta_marketing", {}).get("expires_at"),
            "accounts": db.rows("SELECT id, external_id, name, currency, status, last_sync_at FROM ad_accounts WHERE org_id = ? AND source_code = 'meta_marketing'", (ctx.org_id,)),
            "requirements": None if mm.configured() else "O servidor precisa de META_APP_ID e META_APP_SECRET de um App da Meta com permissão ads_read aprovada."}
    checkouts_ = []
    for code in ck.NORMALIZERS:
        cred = creds.get(f"checkout:{code}")
        checkouts_.append({"platform": code, "name": srcs.get(code, {}).get("name", code), "connected": bool(cred),
                           "webhook_url": f"{base}/api/webhooks/checkout/{code}/{cred['id']}" if cred else None,
                           "last_received_at": cred.get("last_event_at") if cred else None, **connection_state(cred),
                           "counters": {k: cred[k] for k in ("events_ok", "events_duplicate", "events_invalid")} if cred else None,
                           "status_note": srcs.get(code, {}).get("notes")})
    return {"meta": meta, "checkouts": checkouts_, "tracking": tracking_info(ctx.org_id), "sources": list(srcs.values())}


@api("/api/connect/meta/start")
def meta_start(ctx: Ctx):
    if not mm.configured():
        raise ApiError(503, "meta_not_configured", "A conexão com a Meta ainda não está disponível neste servidor.",
                       "O administrador precisa configurar META_APP_ID e META_APP_SECRET (App da Meta com ads_read aprovado).")
    state = _signer().dumps({"org": ctx.org_id, "user": ctx.user["id"], "n": secrets.token_hex(8)})
    return {"url": mm.oauth_url(state)}


@api("/api/connect/meta/callback", auth=None)
def meta_callback(ctx: Ctx):
    base = get_settings().public_base_url
    if ctx.query.get("error"):
        return RedirectResponse(f"{base}/#/campanhas?meta=negado")
    try:
        st = _signer().loads(ctx.query.get("state", ""), max_age=900)
    except (BadSignature, SignatureExpired):
        return RedirectResponse(f"{base}/#/campanhas?meta=expirado")
    try:
        tok = mm.exchange_code(ctx.query.get("code", ""))
        accounts = mm.list_ad_accounts(tok["access_token"])
    except mm.MarketingApiError as e:
        db.insert("app_errors", {"id": db.new_id(), "path": "meta_callback", "error": str(e), "created_at": db.now_iso()})
        return RedirectResponse(f"{base}/#/campanhas?meta=erro")
    org = st["org"]
    blob = encrypt(json.dumps(tok))
    with db.tx():
        db.execute("""INSERT INTO connector_credentials (id, org_id, source_code, encrypted_blob, expires_at, created_at, updated_at) VALUES (?, ?, 'meta_marketing', ?, ?, ?, ?)
                      ON CONFLICT (org_id, source_code) DO UPDATE SET encrypted_blob = excluded.encrypted_blob, expires_at = excluded.expires_at, updated_at = excluded.updated_at""",
                   (db.new_id("crd_"), org, blob, tok["expires_at"], db.now_iso(), db.now_iso()))
        for a in accounts:
            db.insert_ignore("ad_accounts", {"id": db.new_id("acc_"), "org_id": org, "source_code": "meta_marketing", "external_id": a["id"], "name": a.get("name") or a["id"],
                                             "currency": a.get("currency", "BRL"), "status": "available", "connected_at": db.now_iso()})
        audit(None, "connect.meta", org, org_id=org, user_id=st["user"])
    return RedirectResponse(f"{base}/#/campanhas?meta=ok")


class AccountsIn(BaseModel):
    account_ids: list[str]


@api("/api/connect/meta/accounts", ["POST"], body=AccountsIn)
def meta_accounts(ctx: Ctx):
    with db.tx():
        db.execute("UPDATE ad_accounts SET status = 'available' WHERE org_id = ? AND source_code = 'meta_marketing' AND status = 'active'", (ctx.org_id,))
        for aid in ctx.body.account_ids:
            db.execute("UPDATE ad_accounts SET status = 'active' WHERE id = ? AND org_id = ? AND source_code = 'meta_marketing'", (aid, ctx.org_id))
    return {"sync": monitoring.sync_meta_accounts(ctx.org_id)}


@api("/api/connect/meta/sync", ["POST"])
def meta_sync(ctx: Ctx):
    if not db.one("SELECT id FROM connector_credentials WHERE org_id = ? AND source_code = 'meta_marketing'", (ctx.org_id,)):
        raise ApiError(409, "not_connected", "Conta da Meta não conectada.", "Clique em 'Conectar Meta Ads'.")
    return {"sync": monitoring.sync_meta_accounts(ctx.org_id)}


@api("/api/connect/meta", ["DELETE"])
def meta_disconnect(ctx: Ctx):
    with db.tx():
        db.execute("DELETE FROM connector_credentials WHERE org_id = ? AND source_code = 'meta_marketing'", (ctx.org_id,))
        db.execute("UPDATE ad_accounts SET status = 'disconnected' WHERE org_id = ? AND source_code = 'meta_marketing'", (ctx.org_id,))
    audit(ctx, "disconnect.meta")
    return {"ok": True}


# ---------------- Checkouts ----------------

class CheckoutConnIn(BaseModel):
    secret: str = Field(min_length=6, max_length=500)


@api("/api/connect/checkouts/{platform}", ["POST"], body=CheckoutConnIn)
def checkout_connect(ctx: Ctx):
    p = ctx.path["platform"]
    if p not in ck.NORMALIZERS:
        raise ApiError(404, "unknown_platform", "Plataforma não suportada.")
    src = f"checkout:{p}"
    blob = encrypt(json.dumps({"secret": ctx.body.secret}))
    ex = db.one("SELECT id FROM connector_credentials WHERE org_id = ? AND source_code = ?", (ctx.org_id, src))
    if ex:
        db.update("connector_credentials", {"id": ex["id"]}, {"encrypted_blob": blob, "updated_at": db.now_iso()})
    else:
        db.insert("connector_credentials", {"id": db.new_id("crd_") + secrets.token_hex(6), "org_id": ctx.org_id, "source_code": src, "encrypted_blob": blob,
                                            "created_at": db.now_iso(), "updated_at": db.now_iso()})
    audit(ctx, "connect.checkout", p)
    return connections(ctx)


@api("/api/connect/checkouts/{platform}", ["DELETE"])
def checkout_disconnect(ctx: Ctx):
    db.execute("DELETE FROM connector_credentials WHERE org_id = ? AND source_code = ?", (ctx.org_id, f"checkout:{ctx.path['platform']}"))
    return connections(ctx)


def connection_state(cred: dict | None) -> dict:
    """Estado verdadeiro da conexão. Cadastrar a chave não significa estar conectado."""
    if not cred:
        return {"state": "nao_configurada", "label": "Não configurada"}
    last_ok, last_err = cred.get("last_event_at"), cred.get("last_error_at")
    if last_err and (not last_ok or last_err > last_ok):
        if cred.get("last_error_kind") == "auth":
            return {"state": "erro_autenticacao", "label": "Erro de autenticação", "hint": "A plataforma enviou um evento com assinatura/segredo inválido. Confira o segredo cadastrado."}
        return {"state": "erro_processamento", "label": "Erro de processamento", "hint": "Um evento válido não pôde ser processado. Veja o registro de eventos."}
    if not last_ok:
        return {"state": "aguardando_primeiro_evento", "label": "Aguardando primeiro evento", "hint": "Cadastre a URL na plataforma e faça uma venda/teste."}
    if db.parse_dt(last_ok) > datetime.now(timezone.utc) - timedelta(days=7):
        return {"state": "recebendo_eventos", "label": "Recebendo eventos"}
    return {"state": "conectada", "label": "Conectada (sem eventos há mais de 7 dias)"}


@api("/api/connect/checkouts/{platform}/rotate", ["POST"])
def checkout_rotate(ctx: Ctx):
    """Gera nova URL de webhook e invalida a anterior (use se a URL/segredo vazou)."""
    p = ctx.path["platform"]
    old = db.one("SELECT * FROM connector_credentials WHERE org_id = ? AND source_code = ?", (ctx.org_id, f"checkout:{p}"))
    if not old:
        raise ApiError(404, "not_connected", "Plataforma não conectada.")
    body = json.loads(ctx.raw_body or b"{}") if ctx.raw_body else {}
    blob = encrypt(json.dumps({"secret": body["secret"]})) if body.get("secret") else old["encrypted_blob"]
    with db.tx():
        db.execute("DELETE FROM connector_credentials WHERE id = ?", (old["id"],))
        db.insert("connector_credentials", {"id": db.new_id("crd_") + secrets.token_hex(6), "org_id": ctx.org_id, "source_code": f"checkout:{p}", "encrypted_blob": blob,
                                            "created_at": db.now_iso(), "updated_at": db.now_iso()})
    audit(ctx, "connect.checkout.rotate", p)
    return connections(ctx)


@api("/api/connect/checkouts/{platform}/events")
def checkout_events(ctx: Ctx):
    return {"items": db.rows("SELECT platform, event_type, status, error, order_external_id, received_at FROM checkout_events WHERE org_id = ? AND platform = ? ORDER BY received_at DESC LIMIT 100",
                             (ctx.org_id, ctx.path["platform"]))}


def _log_event(cred: dict, platform: str, key: str, etype: str, status: str, error: str | None = None, order_ext: str | None = None) -> bool:
    return db.insert_ignore("checkout_events", {"id": db.new_id("cev_"), "org_id": cred["org_id"], "platform": platform, "credential_id": cred["id"],
                                                "idempotency_key": key[:300], "event_type": etype[:80], "status": status, "error": (error or "")[:500] or None,
                                                "order_external_id": order_ext, "received_at": db.now_iso()})


@api("/api/webhooks/checkout/{platform}/{cred}", ["POST"], auth=None)
def checkout_webhook(ctx: Ctx):
    p, cred_id = ctx.path["platform"], ctx.path["cred"]
    cred = db.one("SELECT * FROM connector_credentials WHERE id = ? AND source_code = ?", (cred_id, f"checkout:{p}"))
    if not cred or p not in ck.NORMALIZERS:
        raise ApiError(404, "unknown_webhook", "Webhook desconhecido.")
    secret = json.loads(decrypt(cred["encrypted_blob"]) or "{}").get("secret", "")
    headers = {k.lower(): v for k, v in ctx.request.headers.items()}
    if p in ck.FORM_ENCODED and "json" not in headers.get("content-type", ""):
        flat = {k: v[0] for k, v in parse_qs(ctx.raw_body.decode()).items()}
        payload: dict = {"chave_unica": flat.get("chave_unica"), "venda": {}, "produto": {}, "comprador": {}}
        for k, v in flat.items():
            m = re.match(r"(venda|produto|comprador)\[(\w+)\]", k)
            if m:
                payload[m.group(1)][m.group(2)] = v
    else:
        try:
            payload = json.loads(ctx.raw_body or b"{}")
        except json.JSONDecodeError:
            raise ApiError(400, "invalid_json", "Payload inválido.")
    etype = ck.event_type(p, payload, headers)
    fn = ck.NORMALIZERS[p]
    now = db.now_iso()
    try:
        order = fn(payload, headers, secret, ctx.query, ctx.raw_body) if p in ck.NEEDS_RAW else fn(payload, headers, secret, ctx.query)
    except ck.SignatureError as e:
        db.execute("UPDATE connector_credentials SET events_invalid = events_invalid + 1, last_error_kind = 'auth', last_error_at = ? WHERE id = ?", (now, cred_id))
        _log_event(cred, p, "invalid:" + db.new_id(), etype, "invalid_signature", str(e))
        audit(None, "webhook.checkout.invalid_signature", p, org_id=cred["org_id"])
        raise ApiError(401, "invalid_signature", str(e))
    key = (order.event_id if order and order.event_id else None) or hashlib.sha256(ctx.raw_body).hexdigest()
    if not _log_event(cred, p, key, etype, "received", order_ext=order.external_id if order else None):
        db.execute("UPDATE connector_credentials SET events_duplicate = events_duplicate + 1, last_event_at = ? WHERE id = ?", (now, cred_id))
        return {"ok": True, "duplicate": True}
    try:
        if not order:
            sub_ev = ck.SUBSCRIPTION_EVENTS.get(p, {}).get(etype)
            db.execute("UPDATE checkout_events SET status = ? WHERE credential_id = ? AND idempotency_key = ?", (sub_ev or "ignored", cred_id, key[:300]))
            res = {"ok": True, "ignored": not sub_ev, "subscription_event": sub_ev}
        else:
            r = attribution.upsert_order(cred["org_id"], p, order)
            db.execute("UPDATE checkout_events SET status = ? WHERE credential_id = ? AND idempotency_key = ?", ("processed" if r["result"] != "duplicate" else "duplicate", cred_id, key[:300]))
            res = {"ok": True, **r}
    except Exception as e:
        db.execute("UPDATE checkout_events SET status = 'error', error = ? WHERE credential_id = ? AND idempotency_key = ?", (str(e)[:500], cred_id, key[:300]))
        db.execute("UPDATE connector_credentials SET last_error_kind = 'processing', last_error_at = ? WHERE id = ?", (now, cred_id))
        # remove a chave para permitir reprocessamento no reenvio da plataforma
        db.execute("DELETE FROM checkout_events WHERE credential_id = ? AND idempotency_key = ? AND status = 'error'", (cred_id, key[:300]))
        _log_event(cred, p, "error:" + db.new_id(), etype, "error", str(e), order.external_id if order else None)
        raise
    db.execute("UPDATE connector_credentials SET events_ok = events_ok + 1, last_event_at = ? WHERE id = ?", (now, cred_id))
    return res


# ---------------- Rastreamento ----------------

def tracking_info(org_id: str) -> dict:
    key = attribution.tracking_key(org_id)
    base = get_settings().public_base_url
    domains = db.jload(db.scalar("SELECT value FROM app_settings WHERE key = ?", (f"trk_domains:{org_id}",)), [])
    return {"key": key, "domains": domains, "redirect_pattern": f"{base}/t/{key}?url=https://SEU-SITE.com/pagina&utm_source=facebook&utm_campaign={{{{campaign.id}}}}&utm_content={{{{ad.id}}}}",
            "snippet": f'<script async src="{base}/t.js" data-key="{key}"></script>',
            "event_endpoint": f"{base}/api/track/event",
            "instructions": ["Cadastre os domínios dos seus sites (proteção contra redirecionamento aberto).",
                             "Use o link rastreado como URL do anúncio na Meta; os parâmetros {{campaign.id}} e {{ad.id}} são preenchidos pela Meta.",
                             "O ZEUS RADAR acrescenta adr_click e sck ao destino. Hotmart, Kiwify e outros devolvem esse valor no webhook, permitindo conciliar a venda."]}


class DomainsIn(BaseModel):
    domains: list[str] = Field(max_length=30)


@api("/api/tracking/domains", ["PUT"], body=DomainsIn)
def set_domains(ctx: Ctx):
    clean = []
    for d in ctx.body.domains:
        d = d.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0].removeprefix("www.")
        if not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", d):
            raise ApiError(422, "invalid_domain", f"Domínio inválido: {d}")
        clean.append(d)
    db.execute("INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (f"trk_domains:{ctx.org_id}", json.dumps(sorted(set(clean)))))
    return tracking_info(ctx.org_id)


@api("/t/{key}", auth=None)
def track_redirect(ctx: Ctx):
    org = attribution.org_by_tracking_key(ctx.path["key"])
    url = ctx.query.get("url", "")
    pu = urlparse(url)
    if not org or pu.scheme not in ("http", "https") or not pu.hostname:
        return PlainTextResponse("Link de rastreamento inválido.", status_code=400)
    allowed = db.jload(db.scalar("SELECT value FROM app_settings WHERE key = ?", (f"trk_domains:{org}",)), [])
    host = pu.hostname.lower().removeprefix("www.")
    if not any(host == d or host.endswith("." + d) for d in allowed):
        return PlainTextResponse("Domínio de destino não autorizado para este link.", status_code=400)
    if not rate_limiter.allow(f"trk:{ctx.ip_hash()}", 120, 60):
        return RedirectResponse(url, status_code=302)
    p = {k: ctx.query.get(k) for k in ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid", "gclid", "campaign_id", "adset_id", "ad_id")}
    p["url"] = url
    p["visitor_id"] = ctx.request.cookies.get("adr_vid")
    ip = ctx.request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (ctx.request.client.host if ctx.request.client else None)
    c = attribution.record_click(org, p, ip, ctx.request.headers.get("user-agent"))
    q = parse_qs(pu.query)
    q["adr_click"] = [c["click_id"]]
    q.setdefault("sck", [c["click_id"]])
    dest = urlunparse(pu._replace(query=urlencode(q, doseq=True)))
    resp = RedirectResponse(dest, status_code=302)
    resp.set_cookie("adr_vid", c["visitor_id"], max_age=60 * 60 * 24 * 90, httponly=True, samesite="lax", secure=get_settings().is_production)
    return resp


class EventIn(BaseModel):
    key: str
    event_id: str = Field(min_length=4, max_length=200)
    name: str = Field(pattern="^[a-z_]{2,40}$")
    click_id: str | None = Field(default=None, max_length=80)
    value_cents: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)


@api("/api/track/event", ["POST"], auth=None, body=EventIn)
def track_event(ctx: Ctx):
    org = attribution.org_by_tracking_key(ctx.body.key)
    if not org:
        raise ApiError(404, "unknown_key", "Chave de rastreamento desconhecida.")
    if not rate_limiter.allow(f"evt:{ctx.ip_hash()}", 300, 60):
        raise ApiError(429, "rate_limited", "Muitos eventos.")
    created = attribution.record_event(org, ctx.body.model_dump())
    return JSONResponse({"ok": True, "deduplicated": not created}, headers={"Access-Control-Allow-Origin": "*"})


@api("/t.js", auth=None)
def tracking_js(ctx: Ctx):
    base = get_settings().public_base_url
    js = """(function(){var s=document.currentScript,k=s&&s.getAttribute('data-key');if(!k)return;
var p=new URLSearchParams(location.search),c=p.get('adr_click');try{if(c)localStorage.setItem('adr_click',c);c=c||localStorage.getItem('adr_click');}catch(e){}
window.adradar={click:c,track:function(n,v,id){fetch('%s/api/track/event',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({key:k,name:n,event_id:id||(n+'-'+Date.now()+'-'+Math.random().toString(36).slice(2)),click_id:c,value_cents:v||null})}).catch(function(){});}};
if(c){document.querySelectorAll('a[href]').forEach(function(a){try{var u=new URL(a.href);if(/hotmart|kiwify|eduzz|monetizze|pay\\./.test(u.hostname)){u.searchParams.set('sck',c);u.searchParams.set('src',c);a.href=u.toString();}}catch(e){}});}
window.adradar.track('page_view');})();""" % base
    return Response(js, media_type="application/javascript", headers={"Cache-Control": "public, max-age=3600"})


# ---------------- Relatórios e importação ----------------

class ReportIn(BaseModel):
    kind: str
    format: str = Field(pattern="^(pdf|csv)$")
    params: dict = Field(default_factory=dict)


@api("/api/reports", ["POST"], body=ReportIn)
def make_report(ctx: Ctx):
    b: ReportIn = ctx.body
    if b.kind not in reports.KINDS:
        raise ApiError(422, "unknown_report", "Tipo de relatório desconhecido.")
    rep = reports.build(b.kind, ctx.org_id, int(ctx.show_demo), b.params)
    data = reports.to_pdf(rep) if b.format == "pdf" else reports.to_csv(rep)
    db.insert("reports", {"id": db.new_id("rep_"), "org_id": ctx.org_id, "user_id": ctx.user["id"], "kind": b.kind, "file_format": b.format,
                          "params_json": json.dumps(b.params), "created_at": db.now_iso()})
    fname = f"adradar-{b.kind}-{db.today()}{'-DEMO' if ctx.show_demo else ''}.{b.format}"
    return Response(data, media_type="application/pdf" if b.format == "pdf" else "text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@api("/api/reports")
def report_list(ctx: Ctx):
    return {"kinds": reports.KINDS, "history": db.rows("SELECT kind, file_format, created_at FROM reports WHERE org_id = ? ORDER BY created_at DESC LIMIT 50", (ctx.org_id,))}


@api("/api/import/{kind}", ["POST"])
def do_import(ctx: Ctx):
    from .admin import limit
    if len(ctx.raw_body) > 25 * 1024 * 1024:
        raise ApiError(413, "too_large", "Arquivo maior que 25 MB.", "Divida o arquivo em partes menores.")
    if not ctx.raw_body:
        raise ApiError(400, "empty_file", "Nenhum arquivo recebido.")
    fname = ctx.query.get("filename", "arquivo.csv")
    res = importer.run(ctx.org_id, ctx.user["id"], ctx.path["kind"], fname, ctx.raw_body, limit("max_import_rows"))
    audit(ctx, "import", ctx.path["kind"], meta={"file": fname, "ok": res["rows_ok"]})
    return res


@api("/api/import/template/{kind}")
def import_template(ctx: Ctx):
    k = ctx.path["kind"]
    if k not in importer.SPECS:
        raise ApiError(404, "unknown_kind", "Modelo inexistente.")
    return Response(importer.template(k).encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="modelo-{k}.csv"'})


@api("/api/imports")
def imports(ctx: Ctx):
    return {"items": db.rows("SELECT id, filename, kind, rows_total, rows_ok, rows_rejected, rows_duplicated, errors_json, created_at FROM imports WHERE org_id = ? ORDER BY created_at DESC LIMIT 50",
                             (ctx.org_id,)), "specs": importer.SPECS}
