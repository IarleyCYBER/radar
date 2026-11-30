"""Centro de inteligência criativa: extração de ganchos, promessas, provas sociais, CTAs e estruturas de copy,
e agrupamento de anúncios semelhantes por similaridade textual (TF-IDF + cosseno).

Não copia nem armazena mídias protegidas: guarda apenas o texto público retornado pela fonte e o link para o anúncio original.
Agrupamento visual depende de acesso às mídias, que a API oficial não fornece — ver docs/INTEGRACOES.md.
"""
from __future__ import annotations

import re
from collections import Counter

from .. import db

PROMISE_PATTERNS = [
    (r"\bem (\d+|poucos|apenas \d+) (dias?|semanas?|minutos?|horas?)\b", "Prazo para resultado"),
    (r"\bgaranti(a|do|mos)\b|\b(\d+) dias de garantia\b|money.?back|guarantee", "Garantia"),
    (r"\bgr[aá]tis\b|\bgratuit[oa]\b|\bfree\b", "Gratuidade"),
    (r"\b\d{1,3}\s?%\s?(off|de desconto)|\bdesconto\b|\bpromo[cç][aã]o\b|\bcupom\b", "Desconto"),
    (r"\bsem (sair de casa|experi[eê]ncia|dieta|academia|esfor[cç]o)\b", "Facilidade"),
    (r"\bresultado(s)? (garantido|r[aá]pido|comprovado)s?\b|\bcomprovad[oa]\b", "Resultado comprovado"),
    (r"\bganh(e|ar) (at[eé] )?r\$\s?\d|\brenda extra\b|\bmake money\b", "Ganho financeiro"),
    (r"\b[uú]ltimas (vagas|unidades)\b|\bs[oó] hoje\b|\bacaba (hoje|em)\b|\blimited\b|\bpor tempo limitado\b", "Escassez/urgência"),
    (r"\bfrete gr[aá]tis\b|\bfree shipping\b", "Frete grátis"),
]
SOCIAL_PROOF = [
    (r"\bmais de [\d\.]+ (clientes|alunos|pessoas|mulheres|homens|vendidos)\b|\b[\d\.]+ (alunos|clientes) satisfeitos\b", "Volume de clientes"),
    (r"\bdepoimento|\bavalia[cç][oõ]es\b|\b(5|4[,\.]\d) estrelas\b|\breviews?\b|★", "Avaliações/depoimentos"),
    (r"\brecomendad[oa] por\b|\bespecialistas?\b|\bdermatologistas?\b|\bm[eé]dicos?\b", "Autoridade"),
    (r"\bvisto (na|no) (tv|globo|record)|\bcomo visto em\b|\bas seen on\b", "Mídia"),
]
CTA_PATTERNS = [
    (r"\bcompr(e|ar) (agora|j[aá])\b|\bshop now\b|\bbuy now\b", "Comprar agora"),
    (r"\bsaiba mais\b|\blearn more\b|\bconhe[cç]a\b", "Saiba mais"),
    (r"\bclique (no link|aqui|abaixo)\b|\bacesse\b|\bclick\b", "Clique/acesse"),
    (r"\binscreva-se\b|\bcadastre-se\b|\bsign up\b|\bgaranta (sua|seu|j[aá])\b", "Inscrição/garantir vaga"),
    (r"\bbaixe\b|\bdownload\b|\binstale\b", "Baixar"),
    (r"\bfale conosco\b|\bwhatsapp\b|\bchame\b", "Contato/WhatsApp"),
]


def _matches(text: str, patterns) -> list[str]:
    t = (text or "").lower()
    return sorted({label for pat, label in patterns if re.search(pat, t)})


def hook(text: str) -> str | None:
    if not text:
        return None
    first = re.split(r"(?<=[\.\!\?])\s|\n", text.strip(), maxsplit=1)[0]
    return first[:160]


def structure(text: str) -> dict:
    """Classificação heurística e explicável da estrutura de copy."""
    t = (text or "").lower().strip()
    reasons = []
    if not t:
        return {"label": "Sem texto", "reasons": []}
    starts_q = bool(re.match(r"^[^\.\!]{0,120}\?", t))
    pain = bool(re.search(r"\b(cansad[oa]|sofre|dor|problema|dificuldade|frustrad[oa]|n[aã]o aguenta|tired of|struggling)\b", t))
    story = bool(re.search(r"\b(eu (era|estava|tinha)|minha hist[oó]ria|h[aá] \d+ anos|quando eu)\b", t))
    listy = len(re.findall(r"(^|\n)\s*([✅✔•\-\*]|\d+[\.\)])", text or "")) >= 2
    offer = bool(_matches(t, PROMISE_PATTERNS))
    if pain and offer:
        reasons.append("menciona um problema e em seguida apresenta solução/promessa")
        label = "PAS (Problema–Agitação–Solução)"
    elif story:
        reasons.append("narrativa em primeira pessoa")
        label = "Storytelling"
    elif starts_q:
        reasons.append("abre com pergunta")
        label = "Pergunta de abertura"
    elif listy:
        reasons.append("lista de benefícios em tópicos")
        label = "Lista de benefícios"
    elif offer:
        reasons.append("foco direto na oferta/promessa")
        label = "Oferta direta"
    else:
        label = "Descritiva"
    return {"label": label, "reasons": reasons}


def analyze(ad: dict) -> dict:
    text = " ".join(x for x in (ad.get("body_text"), ad.get("title"), ad.get("description")) if x)
    return {"hook": hook(ad.get("body_text") or ad.get("title") or ""), "promises": _matches(text, PROMISE_PATTERNS),
            "social_proof": _matches(text, SOCIAL_PROOF), "cta_detected": ad.get("cta") or (_matches(text, CTA_PATTERNS) or [None])[0],
            "structure": structure(ad.get("body_text") or ""), "length_chars": len(text), "format": ad.get("media_type") or "não informado pela fonte",
            "has_emoji": bool(re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text))}


def cluster(ads: list[dict], threshold: float = 0.55) -> list[dict]:
    """Agrupa textos semelhantes (variações do mesmo anúncio/ângulo). Retorna grupos com tamanho >= 2."""
    texts = [" ".join(x for x in (a.get("body_text"), a.get("title")) if x) for a in ads]
    idx = [i for i, t in enumerate(texts) if len(t) >= 15]
    if len(idx) < 2:
        return []
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, strip_accents="unicode", lowercase=True)
    X = vec.fit_transform([texts[i] for i in idx])
    S = cosine_similarity(X)
    parent = list(range(len(idx)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    n = len(idx)
    for i in range(n):
        for j in range(i + 1, n):
            if S[i, j] >= threshold:
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    terms = vec.get_feature_names_out()
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        centroid = X[members].mean(axis=0).A1
        top = [terms[k] for k in centroid.argsort()[::-1][:4]]
        sub = [ads[idx[m]] for m in members]
        sims = [S[a, b] for ai, a in enumerate(members) for b in members[ai + 1:]]
        out.append({"label": " · ".join(top), "size": len(sub), "avg_similarity": round(float(sum(sims) / len(sims)), 3),
                    "advertisers": len({a.get("advertiser_id") for a in sub}), "ad_ids": [a["id"] for a in sub],
                    "method": f"TF-IDF (1-2 gramas) + similaridade de cosseno ≥ {threshold}"})
    return sorted(out, key=lambda g: g["size"], reverse=True)


def patterns(ads: list[dict]) -> dict:
    """Frequência de padrões entre os anúncios analisados (contagens observadas, não desempenho)."""
    n = len(ads)
    if n == 0:
        return {"n": 0, "message": "Nenhum anúncio para analisar."}
    prom, proof, cta, struct = Counter(), Counter(), Counter(), Counter()
    for a in ads:
        an = analyze(a)
        prom.update(an["promises"])
        proof.update(an["social_proof"])
        if an["cta_detected"]:
            cta[an["cta_detected"]] += 1
        struct[an["structure"]["label"]] += 1

    def fmt(c):
        return [{"label": k, "count": v, "share": round(v / n, 3)} for k, v in c.most_common()]

    return {"n": n, "promises": fmt(prom), "social_proof": fmt(proof), "ctas": fmt(cta), "structures": fmt(struct),
            "note": None if n >= 30 else "AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL.",
            "disclaimer": "Frequência de padrões não indica que um criativo é vencedor. Não há dados de desempenho de anúncios de terceiros."}


def persist_clusters(ads: list[dict]) -> int:
    groups = cluster(ads)
    with db.tx():
        for g in groups:
            cid = db.new_id("clu_")
            db.insert("creative_clusters", {"id": cid, "label": g["label"][:200], "method": g["method"], "size": g["size"], "created_at": db.now_iso()})
            for aid in g["ad_ids"]:
                db.execute("UPDATE ads SET cluster_id = ? WHERE id = ?", (cid, aid))
    return len(groups)
