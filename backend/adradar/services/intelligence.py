"""INTELLIGENCE ENGINE — três indicadores independentes e explicáveis.

TREND SCORE (0-100): sinais OBSERVADOS de crescimento de atividade publicitária. Não é probabilidade de lucro.
DATA CONFIDENCE (0-100): confiabilidade da análise (fonte, volume, cobertura, atualidade, consistência, integridade).
PERFORMANCE SCORE (0-100): calculado exclusivamente com dados financeiros das operações próprias do usuário.

Os pesos são parâmetros iniciais (WEIGHTS) e devem ser recalibrados com histórico (ver docs/TECNICO.md).
"""
from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timedelta, timezone

from .. import db

INSUFFICIENT = "AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL."
MIN_ADS_TREND = 5
MIN_DAYS_PERF = 7
MIN_CONV_PERF = 10

TREND_WEIGHTS = {"growth": 0.25, "persistence": 0.20, "advertiser_diversity": 0.20, "recency": 0.15, "offer_repetition": 0.10, "creative_variation": 0.10}
CONF_WEIGHTS = {"source_quality": 0.25, "observations": 0.20, "geo_coverage": 0.15, "freshness": 0.15, "consistency": 0.15, "integrity": 0.10}
PERF_WEIGHTS = {"cpa": 0.10, "roas": 0.20, "roi": 0.15, "margin": 0.15, "profit": 0.10, "conversion": 0.10, "refunds": 0.10, "stability": 0.10}

SOURCE_COUNTRY_COVERAGE = {"meta_ad_library": "EU"}  # cobertura comercial conhecida


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _logscale(n: float, full_at: float) -> float:
    return _clamp(math.log1p(max(n, 0)) / math.log1p(full_at))


def _growth_score(cur: int, prev: int) -> float:
    g = (cur - prev) / max(prev, 1)
    return _clamp((g + 1) / 3)  # -100% → 0 ; estável → 33 ; +200% ou mais → 100


def obs_date(ad: dict) -> date:
    s = ad.get("start_date") or (ad.get("first_seen_at") or "")[:10]
    return date.fromisoformat(s[:10])


def _today(now: datetime | None) -> date:
    return now.astimezone(db.business_tz()).date() if now else db.today()


def trend_score(ads: list[dict], now: datetime | None = None, window_days: int = 14) -> dict:
    today = _today(now)
    w = timedelta(days=window_days)
    cur = [a for a in ads if today - w < obs_date(a) <= today]
    prev = [a for a in ads if today - 2 * w < obs_date(a) <= today - w]
    both = cur + prev
    counts = {"window_days": window_days, "ads_current_window": len(cur), "ads_previous_window": len(prev),
              "current_window": [str(today - w + timedelta(days=1)), str(today)], "previous_window": [str(today - 2 * w + timedelta(days=1)), str(today - w)]}
    if len(both) < MIN_ADS_TREND:
        return {"score": None, "insufficient": True, "message": INSUFFICIENT, "counts": counts, "components": [],
                "disclaimer": "O Trend Score mede sinais observados de atividade e não representa probabilidade de lucro ou vendas."}

    def dur(a):
        end = a.get("end_date") or (a.get("last_seen_at") or "")[:10] or str(today)
        return max(0, (date.fromisoformat(end[:10]) - obs_date(a)).days + 1)

    durations = [dur(a) for a in both]
    med = statistics.median(durations)
    advs = {a["advertiser_id"] for a in cur if a.get("advertiser_id")}
    last7 = sum(1 for a in both if obs_date(a) > today - timedelta(days=7))
    domains: dict[str, int] = {}
    for a in cur:
        if a.get("landing_domain"):
            domains[a["landing_domain"]] = domains.get(a["landing_domain"], 0) + 1
    avg_per_offer = (sum(domains.values()) / len(domains)) if domains else 0
    var_cur = len({a.get("content_hash") for a in cur})
    var_prev = len({a.get("content_hash") for a in prev})

    comps = [
        ("growth", "Crescimento de anúncios observados", f"{len(prev)} → {len(cur)} anúncios", _growth_score(len(cur), len(prev)),
         "Compara anúncios iniciados na janela atual com a janela anterior de mesmo tamanho."),
        ("persistence", "Persistência", f"mediana de {med:.0f} dias em veiculação", _clamp(med / 21),
         "Tempo mediano em que os anúncios permaneceram ativos (21+ dias = nota máxima). Persistência não comprova lucro."),
        ("advertiser_diversity", "Diversidade de anunciantes", f"{len(advs)} anunciantes distintos", _logscale(len(advs), 15),
         "Quantos anunciantes diferentes exibem anúncios na janela atual."),
        ("recency", "Recência", f"{last7} de {len(both)} anúncios nos últimos 7 dias", last7 / len(both),
         "Proporção dos anúncios observados que começou nos últimos 7 dias."),
        ("offer_repetition", "Repetição de ofertas", f"{avg_per_offer:.1f} anúncios por destino", _logscale(avg_per_offer, 20),
         "Média de anúncios apontando para o mesmo domínio de destino."),
        ("creative_variation", "Crescimento de variações criativas", f"{var_prev} → {var_cur} variações", _growth_score(var_cur, var_prev),
         "Variações distintas de texto/criativo na janela atual vs. anterior."),
    ]
    components = [{"key": k, "label": lab, "weight": TREND_WEIGHTS[k], "observed": raw, "score": round(sc * 100, 1), "explanation": ex} for k, lab, raw, sc, ex in comps]
    score = round(sum(c["score"] * c["weight"] for c in components), 1)
    return {"score": score, "insufficient": False, "counts": counts, "components": components,
            "disclaimer": "O Trend Score mede sinais observados de atividade e não representa probabilidade de lucro ou vendas."}


def data_confidence(ads: list[dict], requested_countries: list[str] | None = None, now: datetime | None = None) -> dict:
    from ..integrations.meta_ad_library import COMMERCIAL_COUNTRIES
    now = now or datetime.now(timezone.utc)
    n = len(ads)
    if n == 0:
        return {"score": 0, "level": "sem dados", "components": [], "message": "Nenhum registro encontrado para esta análise."}
    srcs = {r["code"]: r for r in db.rows("SELECT code, quality_weight FROM data_sources")}
    quality = sum(srcs.get(a["source_code"], {}).get("quality_weight", 0.5) for a in ads) / n
    ids = [a["id"] for a in ads]
    snap_stats = {}
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for r in db.rows(f"SELECT ad_id, COUNT(*) c, MAX(collected_at) last FROM ad_snapshots WHERE ad_id IN ({','.join('?' * len(chunk))}) GROUP BY ad_id", chunk):
            snap_stats[r["ad_id"]] = r
    last = max((snap_stats[i]["last"] for i in snap_stats), default=None) or max(a["last_seen_at"] for a in ads)
    hours = (now - db.parse_dt(last)).total_seconds() / 3600
    freshness = 1.0 if hours <= 24 else _clamp(1 - (hours - 24) / (13 * 24))
    multi = sum(1 for i in ids if snap_stats.get(i, {}).get("c", 0) >= 2) / n
    complete = sum(1 for a in ads if a.get("body_text") and a.get("advertiser_id") and a.get("start_date") and a.get("landing_domain")) / n
    req = [c.upper() for c in (requested_countries or [])]
    sources_used = {a["source_code"] for a in ads}
    if req:
        covered = 0
        for c in req:
            ok = any(SOURCE_COUNTRY_COVERAGE.get(s) != "EU" or c in COMMERCIAL_COUNTRIES for s in sources_used)
            covered += ok
        geo = covered / len(req)
        geo_raw = f"{covered} de {len(req)} países com cobertura comercial nas fontes usadas"
    else:
        geo, geo_raw = 1.0, "sem filtro de país"
    comps = [
        ("source_quality", "Qualidade da fonte", f"{', '.join(sorted(sources_used))}", quality, "Peso de qualidade atribuído a cada fonte (dados fictícios = 0)."),
        ("observations", "Quantidade de observações", f"{n} anúncios", _logscale(n, 200), "200 ou mais anúncios = nota máxima."),
        ("geo_coverage", "Cobertura geográfica", geo_raw, geo, "Se as fontes cobrem anúncios comerciais nos países pesquisados."),
        ("freshness", "Atualidade", f"última coleta há {hours:.0f} h", freshness, "Até 24 h = nota máxima; zera após 14 dias."),
        ("consistency", "Consistência", f"{multi * 100:.0f}% observados em 2+ coletas", multi, "Anúncios confirmados em mais de uma coleta."),
        ("integrity", "Integridade dos dados", f"{complete * 100:.0f}% com campos essenciais", complete, "Texto, anunciante, data de início e destino presentes."),
    ]
    components = [{"key": k, "label": lab, "weight": CONF_WEIGHTS[k], "observed": raw, "score": round(sc * 100, 1), "explanation": ex} for k, lab, raw, sc, ex in comps]
    score = round(sum(c["score"] * c["weight"] for c in components), 1)
    level = "alta" if score >= 70 else "média" if score >= 45 else "baixa"
    return {"score": score, "level": level, "components": components, "last_collected_at": last}


def performance_score(m: dict) -> dict:
    """m: métricas de finance.compute para uma entidade própria (inclui daily)."""
    days = sum(1 for d in m.get("daily", []) if d["spend_cents"] > 0)
    conv = m.get("conversions", 0)
    if days < MIN_DAYS_PERF or conv < MIN_CONV_PERF:
        return {"score": None, "insufficient": True, "message": INSUFFICIENT,
                "requirement": f"Mínimo de {MIN_DAYS_PERF} dias com investimento e {MIN_CONV_PERF} vendas conciliadas (atual: {days} dias, {conv} vendas).", "components": []}
    spend = m["spend_cents"] or 1
    ticket = m.get("avg_ticket_cents") or 0
    cpa = m.get("cpa_cents") or 0
    daily_roas = [d["revenue_cents"] / d["spend_cents"] for d in m.get("daily", []) if d["spend_cents"] > 0]
    cv = (statistics.pstdev(daily_roas) / statistics.mean(daily_roas)) if len(daily_roas) > 1 and statistics.mean(daily_roas) > 0 else 1.0
    refund_rate = m.get("refund_rate") or 0
    cr = (m.get("conversions", 0) / m["clicks"]) if m.get("clicks") else 0
    profit = m.get("net_profit_cents", 0)
    comps = [
        ("cpa", "CPA em relação ao ticket", f"CPA {cpa / 100:.2f} / ticket {ticket / 100:.2f}", 1 - _clamp(cpa / ticket) if ticket else 0, "Quanto menor o CPA frente ao ticket médio, melhor."),
        ("roas", "ROAS", f"{m.get('roas') or 0:.2f}x", _clamp((m.get("roas") or 0) / 4), "4x ou mais = nota máxima."),
        ("roi", "ROI", f"{(m.get('roi') or 0) * 100:.1f}%", _clamp(((m.get("roi") or 0) + 1) / 2), "-100% = 0; +100% ou mais = nota máxima."),
        ("margin", "Margem líquida", f"{(m.get('net_margin') or 0) * 100:.1f}%", _clamp((m.get("net_margin") or 0) / 0.4), "40% ou mais = nota máxima."),
        ("profit", "Lucro líquido", f"R$ {profit / 100:.2f}", _clamp(0.5 + 0.5 * profit / spend, 0, 1), "Lucro positivo acima de 50; proporcional ao investimento em mídia."),
        ("conversion", "Taxa de conversão", f"{cr * 100:.2f}% dos cliques", _clamp(cr / 0.05), "5% ou mais = nota máxima."),
        ("refunds", "Reembolsos e chargebacks", f"{refund_rate * 100:.1f}% das vendas", 1 - _clamp(refund_rate / 0.2), "20% ou mais de reembolsos = 0."),
        ("stability", "Estabilidade dos resultados", f"variação diária do ROAS {cv * 100:.0f}%", 1 - _clamp(cv), "Menor variação entre dias = mais estável."),
    ]
    components = [{"key": k, "label": lab, "weight": PERF_WEIGHTS[k], "observed": raw, "score": round(sc * 100, 1), "explanation": ex} for k, lab, raw, sc, ex in comps]
    return {"score": round(sum(c["score"] * c["weight"] for c in components), 1), "insufficient": False, "components": components}
