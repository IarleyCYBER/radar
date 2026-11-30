"""Meta Ads Marketing API — contas de anúncio do próprio usuário, mediante OAuth.

Fluxo: /api/connect/meta/start -> diálogo OAuth da Meta (escopo ads_read) -> /api/connect/meta/callback
-> troca do code por token -> token de longa duração (~60 dias) -> lista de contas -> sincronização diária de insights.
Tokens ficam criptografados (Fernet) no backend; nunca no app desktop.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import requests

from ..config import get_settings

SCOPES = "ads_read,business_management"
PURCHASE_ACTIONS = ("offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase")


class MarketingApiError(Exception):
    def __init__(self, message: str, code: int | None = None, token_expired: bool = False, retryable: bool = False):
        super().__init__(message)
        self.code, self.token_expired, self.retryable = code, token_expired, retryable


def configured() -> bool:
    s = get_settings()
    return bool(s.meta_app_id and s.meta_app_secret)


def graph(path: str) -> str:
    return f"https://graph.facebook.com/{get_settings().meta_graph_version}/{path.lstrip('/')}"


def oauth_url(state: str) -> str:
    s = get_settings()
    q = {"client_id": s.meta_app_id, "redirect_uri": f"{s.public_base_url}/api/connect/meta/callback", "state": state, "response_type": "code"}
    if s.meta_login_config_id:  # Login do Facebook para Empresas: as permissões vêm da configuração criada no app
        q["config_id"] = s.meta_login_config_id
    else:
        q["scope"] = SCOPES
    return f"https://www.facebook.com/{s.meta_graph_version}/dialog/oauth?{urlencode(q)}"


def _get(http: requests.Session, url: str, params: dict) -> dict:
    r = http.get(url, params=params, timeout=30)
    body = r.json()
    if "error" in body:
        e = body["error"]
        code = e.get("code")
        raise MarketingApiError(e.get("message", "Erro na Marketing API"), code, token_expired=code == 190, retryable=code in (4, 17, 32, 613, 80000, 80004))
    return body


def exchange_code(code: str, http: requests.Session | None = None) -> dict:
    s = get_settings()
    http = http or requests.Session()
    short = _get(http, graph("oauth/access_token"), {"client_id": s.meta_app_id, "client_secret": s.meta_app_secret,
                                                     "redirect_uri": f"{s.public_base_url}/api/connect/meta/callback", "code": code})
    long = _get(http, graph("oauth/access_token"), {"grant_type": "fb_exchange_token", "client_id": s.meta_app_id,
                                                    "client_secret": s.meta_app_secret, "fb_exchange_token": short["access_token"]})
    expires = datetime.now(timezone.utc) + timedelta(seconds=int(long.get("expires_in", 60 * 86400)))
    return {"access_token": long["access_token"], "expires_at": expires.isoformat().replace("+00:00", "Z")}


def list_ad_accounts(token: str, http: requests.Session | None = None) -> list[dict]:
    http = http or requests.Session()
    out, url, params = [], graph("me/adaccounts"), {"access_token": token, "fields": "id,account_id,name,currency,account_status", "limit": 100}
    while url:
        body = _get(http, url, params)
        out += body.get("data", [])
        url, params = body.get("paging", {}).get("next"), {}
    return out


def _sum_actions(actions: list | None, kinds=PURCHASE_ACTIONS) -> float:
    if not actions:
        return 0.0
    vals = {a.get("action_type"): float(a.get("value", 0)) for a in actions}
    for k in kinds:  # usa o primeiro tipo disponível para não contar a mesma compra duas vezes
        if k in vals:
            return vals[k]
    return 0.0


def fetch_insights(token: str, account_external_id: str, since: date, until: date, http: requests.Session | None = None) -> list[dict]:
    """Insights diários por anúncio (level=ad, time_increment=1)."""
    http = http or requests.Session()
    acct = account_external_id if account_external_id.startswith("act_") else f"act_{account_external_id}"
    params = {
        "access_token": token, "level": "ad", "time_increment": 1, "limit": 500,
        "time_range": json.dumps({"since": since.isoformat(), "until": until.isoformat()}),
        "fields": "date_start,campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,spend,impressions,reach,clicks,actions,action_values,objective",
    }
    rows, url = [], graph(f"{acct}/insights")
    while url:
        body = _get(http, url, params)
        rows += body.get("data", [])
        url, params = body.get("paging", {}).get("next"), {}
    return [normalize_insight(r) for r in rows]


def normalize_insight(r: dict) -> dict:
    return {
        "day": r["date_start"], "campaign_external_id": r["campaign_id"], "campaign_name": r.get("campaign_name") or r["campaign_id"],
        "objective": r.get("objective"), "adset_external_id": r["adset_id"], "adset_name": r.get("adset_name") or r["adset_id"],
        "ad_external_id": r["ad_id"], "ad_name": r.get("ad_name") or r["ad_id"],
        "spend_cents": int(round(float(r.get("spend", 0)) * 100)), "impressions": int(r.get("impressions", 0)),
        "reach": int(r.get("reach", 0)), "clicks": int(r.get("clicks", 0)),
        "platform_conversions": int(_sum_actions(r.get("actions"))),
        "platform_revenue_cents": int(round(_sum_actions(r.get("action_values")) * 100)),
    }
