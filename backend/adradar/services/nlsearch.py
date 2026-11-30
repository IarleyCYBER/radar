"""Pesquisa em linguagem natural → filtros estruturados.

O interpretador por regras sempre roda. Com ANTHROPIC_API_KEY, um modelo de IA pode refinar a interpretação,
mas a resposta da IA é limitada a FILTROS (JSON validado). A IA nunca gera métricas: os resultados vêm sempre do banco.
"""
from __future__ import annotations

import json
import re
import unicodedata

import requests

from .. import db
from ..config import get_settings

COUNTRY_WORDS = {
    "brasil": "BR", "brazil": "BR", "brasileir": "BR", "estados unidos": "US", "eua": "US", "usa": "US", "americano": "US", "united states": "US",
    "portugal": "PT", "espanha": "ES", "spain": "ES", "méxico": "MX", "mexico": "MX", "argentina": "AR", "colômbia": "CO", "colombia": "CO",
    "chile": "CL", "frança": "FR", "franca": "FR", "france": "FR", "alemanha": "DE", "germany": "DE", "itália": "IT", "italia": "IT", "italy": "IT",
    "reino unido": "GB", "inglaterra": "GB", "uk": "GB", "canadá": "CA", "canada": "CA", "irlanda": "IE", "holanda": "NL", "países baixos": "NL", "polônia": "PL",
    "europa": "EU", "europe": "EU", "união europeia": "EU", "america latina": "LATAM", "américa latina": "LATAM", "latam": "LATAM",
}
LANG_WORDS = {"em português": "pt", "em portugues": "pt", "em inglês": "en", "em ingles": "en", "em espanhol": "es"}


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def parse_rules(text: str) -> dict:
    t = " " + _norm(text) + " "
    f: dict = {}
    explain: list[str] = []
    intent, route, group = "trends", "/em-alta", "offer"
    if re.search(r"\b(minha|minhas|meu|meus)\b.*\b(campanha|campanhas|anuncio|anuncios)\b|\blucro\b|\bdando lucro\b|\broas\b|\bcpa\b", t):
        intent, route = "own_performance", "/campanhas"
        explain.append("Pergunta sobre suas campanhas: resultado calculado com seus dados conectados.")
    elif re.search(r"\bcriativ|\bcopy\b|\bcopies\b|\bganchos?\b|\bmerecem ser testad", t):
        intent, route = "creatives", "/criativos"
        explain.append("Pergunta sobre criativos e copies.")
    elif re.search(r"\banunciantes?\b|\bconcorrent", t):
        group = "advertiser"
        explain.append("Agrupando por anunciante.")
    elif re.search(r"\bnichos?\b", t):
        group = "niche"
        explain.append("Agrupando por nicho.")
    elif re.search(r"\bpais(es)?\b", t):
        group = "country"
    if re.search(r"\binvestigad|\boportunidade", t):
        intent, route = "opportunities", "/oportunidades"
        explain.append("Mostrando oportunidades de investigação com justificativa.")
    countries = []
    for w, c in sorted(COUNTRY_WORDS.items(), key=lambda kv: -len(kv[0])):
        if re.search(r"\b" + re.escape(_norm(w)), t) and c not in countries:
            countries.append(c)
            t = t.replace(_norm(w), " ")
    if countries:
        f["countries"] = countries
        explain.append(f"Países/regiões: {', '.join(countries)}.")
    for w, l in LANG_WORDS.items():
        if _norm(w) in t:
            f["language"] = l
            explain.append(f"Idioma: {l}.")
    if re.search(r"\bhoje\b", t):
        f["period_days"] = 1
    elif re.search(r"\b(esta|essa|nesta|ultima) semana\b|\b7 dias\b|\bsemana\b", t):
        f["period_days"] = 7
    elif re.search(r"\b(este|esse|ultimo) mes\b|\b30 dias\b|\bmes\b", t):
        f["period_days"] = 30
    if "period_days" in f:
        explain.append(f"Período: últimos {f['period_days']} dia(s) comparados ao período anterior.")
    if re.search(r"\b(produtos? digita|infoprodut|curso|ebook|e-book)", t):
        f["digital_only"] = True
        explain.append("Somente ofertas com checkout de produtos digitais (Hotmart, Kiwify, Eduzz etc.).")
    from .collector import classify_niche
    nid, hits = classify_niche(text)
    if nid:
        f["niche"] = nid
        explain.append(f"Nicho identificado pelas palavras: {', '.join(hits)}.")
    stop = set("quais qual quero que estao esta estão em alta no na nos nas de do da dos das os as o a e para pesquisar encontrar descobrir saber ofertas oferta "
               "produtos produto nichos nicho anunciantes anunciante ganhando espaco espaço crescimento aparecendo maior frequencia frequência com apresentam "
               "merecem ser investigadas investigar semana esta essa mes hoje digitais digital criativos testados campanha campanhas lucro dando minha minhas "
               "meu meus mais estao são sao tem".split())
    words = [w for w in re.findall(r"[a-z0-9]{3,}", _norm(text)) if w not in stop and _norm(w) not in {_norm(k) for k in COUNTRY_WORDS}]
    if words and not nid and intent == "trends":
        f["q"] = " ".join(words[:4])
        explain.append(f"Termos pesquisados: {f['q']}.")
    return {"intent": intent, "route": route, "group": group, "filters": f, "explanation": explain, "interpreter": "regras"}


def parse(text: str) -> dict:
    base = parse_rules(text)
    key = get_settings().anthropic_api_key
    if not key:
        return base
    try:
        niches = [n["id"] for n in db.rows("SELECT id FROM niches")]
        prompt = ("Converta a pergunta em filtros JSON para um radar de anúncios. Responda SOMENTE JSON com as chaves opcionais: "
                  "intent (trends|own_performance|creatives|opportunities), group (offer|advertiser|niche|country), countries (lista ISO-2 ou EU/LATAM), "
                  f"language (pt|en|es), period_days (1-90), niche (um de {niches}), q (até 4 palavras), digital_only (bool). Pergunta: {text}")
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=15, headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                          json={"model": "claude-haiku-5-5", "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]})
        txt = r.json()["content"][0]["text"]
        data = json.loads(txt[txt.index("{"): txt.rindex("}") + 1])
        f = {}
        if isinstance(data.get("countries"), list):
            f["countries"] = [str(c).upper()[:5] for c in data["countries"]][:10]
        if data.get("language") in ("pt", "en", "es"):
            f["language"] = data["language"]
        if isinstance(data.get("period_days"), int) and 1 <= data["period_days"] <= 90:
            f["period_days"] = data["period_days"]
        if data.get("niche") in niches:
            f["niche"] = data["niche"]
        if isinstance(data.get("q"), str):
            f["q"] = data["q"][:60]
        if data.get("digital_only") is True:
            f["digital_only"] = True
        intent = data.get("intent") if data.get("intent") in ("trends", "own_performance", "creatives", "opportunities") else base["intent"]
        route = {"trends": "/em-alta", "own_performance": "/campanhas", "creatives": "/criativos", "opportunities": "/oportunidades"}[intent]
        group = data.get("group") if data.get("group") in ("offer", "advertiser", "niche", "country") else base["group"]
        return {"intent": intent, "route": route, "group": group, "filters": f or base["filters"], "explanation": base["explanation"] + ["Interpretação refinada por IA (apenas filtros)."], "interpreter": "ia+regras"}
    except Exception:
        return base
