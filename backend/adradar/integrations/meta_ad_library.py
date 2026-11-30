"""Conector da Biblioteca de Anúncios da Meta — API oficial Graph `/ads_archive`.

Limitações reais (exibidas ao usuário):
- Anúncios comerciais só são retornados quando foram veiculados na UE ou no Reino Unido (transparência DSA/OSA).
  Fora disso, a API retorna apenas anúncios sobre temas sociais, eleições ou política. Não há acesso programático
  aos anúncios comerciais veiculados só no Brasil ou nos EUA por esta API (o site público da Biblioteca mostra,
  a API não).
- Requer token de usuário que confirmou a identidade na Meta (facebook.com/ID). Sem META_AD_LIBRARY_TOKEN, usa o
  token do login Meta do proprietário (conectado em "Minhas campanhas"), renovado a cada nova conexão.
- Não há métricas de vendas, gasto ou lucro de anúncios comerciais; métricas de alcance só existem para a UE.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Iterator
from urllib.parse import urlparse

import requests

from ..config import get_settings

EU_COUNTRIES = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}
# Países cujos anúncios comerciais a API devolve (UE + Reino Unido, este para anúncios veiculados desde 01/07/2025)
COMMERCIAL_COUNTRIES = EU_COUNTRIES | {"GB"}

FIELDS = ",".join([
    "id", "ad_creation_time", "ad_delivery_start_time", "ad_delivery_stop_time", "ad_creative_bodies", "ad_creative_link_titles",
    "ad_creative_link_descriptions", "ad_creative_link_captions", "ad_snapshot_url", "page_id", "page_name", "publisher_platforms",
    "languages", "target_locations", "eu_total_reach",
])


class AdLibraryError(Exception):
    def __init__(self, message: str, code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.code, self.retryable = code, retryable


@dataclass
class Query:
    terms: str
    countries: list[str]
    active_status: str = "ALL"
    ad_type: str = "ALL"
    limit: int = 200
    since: str | None = None


def coverage_note(countries: list[str]) -> str | None:
    outside = [c for c in countries if c not in COMMERCIAL_COUNTRIES]
    if not outside:
        return None
    return (f"Para {', '.join(outside)}, a API oficial da Meta retorna apenas anúncios sobre temas sociais, eleições ou política. "
            "Anúncios comerciais desses países só aparecem se também foram veiculados na União Europeia ou no Reino Unido "
            "(ex.: inclua PT para ofertas brasileiras que também anunciam em Portugal).")


def resolve_token() -> tuple[str | None, str]:
    """Token para a Ad Library: variável do servidor ou, na falta dela, o login Meta de um proprietário (não expirado)."""
    s = get_settings()
    if s.meta_ad_library_token:
        return s.meta_ad_library_token, "servidor"
    if not s.owner_emails:
        return None, "nenhum"
    import json
    from datetime import datetime, timezone
    from .. import db
    from ..security import decrypt
    now = datetime.now(timezone.utc)
    rows = db.rows("SELECT c.encrypted_blob, c.expires_at, u.email FROM connector_credentials c JOIN users u ON u.org_id = c.org_id "
                   "WHERE c.source_code = 'meta_marketing' ORDER BY c.updated_at DESC")
    for r in rows:
        if (r["email"] or "").lower() not in s.owner_emails:
            continue
        if r["expires_at"] and db.parse_dt(r["expires_at"]) <= now:
            continue
        token = json.loads(decrypt(r["encrypted_blob"]) or "{}").get("access_token")
        if token:
            return token, "login do proprietário"
    return None, "nenhum"


def _friendly(e: dict) -> str:
    code, sub, msg = e.get("code"), e.get("error_subcode"), e.get("message", "Erro na Ad Library API")
    if code == 190:
        return f"Token da Meta expirado ou revogado: reconecte a Meta em Minhas campanhas. (Meta: {msg})"
    if code in (10, 200) or sub in (2332002, 2332004) or "identity" in msg.lower() or "ads_archive" in msg.lower():
        return ("A Meta recusou o acesso à Ad Library API. Confirme sua identidade em facebook.com/ID e aceite os termos "
                f"em facebook.com/ads/library/api; depois tente de novo. (Meta: {msg})")
    return msg


def fetch(q: Query, token: str | None = None, session: requests.Session | None = None) -> Iterator[dict]:
    s = get_settings()
    token = token or resolve_token()[0]
    if not token:
        raise AdLibraryError("Sem token da Ad Library: conecte a Meta com o e-mail do proprietário em Minhas campanhas "
                             "ou defina META_AD_LIBRARY_TOKEN no servidor.")
    http = session or requests.Session()
    url = f"https://graph.facebook.com/{s.meta_graph_version}/ads_archive"
    params = {
        "access_token": token, "search_terms": q.terms, "ad_reached_countries": "[" + ",".join(f'"{c}"' for c in q.countries) + "]",
        "ad_active_status": q.active_status, "ad_type": q.ad_type, "fields": FIELDS, "limit": min(q.limit, 100),
    }
    if q.since:
        params["ad_delivery_date_min"] = q.since
    got = 0
    while url and got < q.limit:
        r = http.get(url, params=params, timeout=30)
        body = r.json()
        if "error" in body:
            e = body["error"]
            code = e.get("code")
            raise AdLibraryError(_friendly(e), code, retryable=code in (4, 17, 32, 613, 80004) or r.status_code >= 500)
        for item in body.get("data", []):
            yield item
            got += 1
            if got >= q.limit:
                break
        url = body.get("paging", {}).get("next")
        params = None  # o link "next" já contém os parâmetros


def _first(v):
    if isinstance(v, list):
        return v[0] if v else None
    return v


def _domain(caption: str | None) -> str | None:
    if not caption:
        return None
    c = caption.strip().lower()
    if "://" not in c:
        c = "http://" + c
    host = urlparse(c).hostname or ""
    host = re.sub(r"^www\.", "", host)
    return host or None


def normalize(item: dict, countries: list[str]) -> dict:
    body = _first(item.get("ad_creative_bodies"))
    title = _first(item.get("ad_creative_link_titles"))
    desc = _first(item.get("ad_creative_link_descriptions"))
    caption = _first(item.get("ad_creative_link_captions"))
    content = "|".join(x or "" for x in (body, title, desc, caption))
    stop = item.get("ad_delivery_stop_time")
    return {
        "source_code": "meta_ad_library",
        "external_id": str(item["id"]),
        "advertiser_external_id": str(item.get("page_id") or "desconhecido"),
        "advertiser_name": item.get("page_name") or "Página sem nome",
        "advertiser_url": f"https://www.facebook.com/{item['page_id']}" if item.get("page_id") else None,
        "body_text": body, "title": title, "description": desc, "cta": None,
        "media_type": None,  # a API não informa o formato do criativo
        "snapshot_url": item.get("ad_snapshot_url"),
        "landing_url": None, "landing_domain": _domain(caption),
        "languages": item.get("languages") or [],
        "countries": countries,
        "platforms": item.get("publisher_platforms") or [],
        "start_date": (item.get("ad_delivery_start_time") or item.get("ad_creation_time") or "")[:10] or None,
        "end_date": stop[:10] if stop else None,
        "is_active": 0 if stop else 1,
        "content_hash": hashlib.sha256(content.encode()).hexdigest(),
        "library_url": f"https://www.facebook.com/ads/library/?id={item['id']}",
    }
