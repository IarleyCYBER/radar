"""Ingestão de anúncios de mercado com deduplicação, snapshots temporais e detecção de mudanças."""
from __future__ import annotations

import json
import re
import unicodedata

from .. import db

DIGITAL_DOMAINS = ("hotmart", "kiwify", "eduzz", "monetizze", "braip", "perfectpay", "ticto", "kirvano", "pay.", "checkout")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


_niches_cache: list[dict] | None = None


def niches() -> list[dict]:
    global _niches_cache
    if _niches_cache is None:
        _niches_cache = [{**n, "kw": [_norm(k.strip()) for k in n["keywords"].split(",") if k.strip()]} for n in db.rows("SELECT * FROM niches")]
    return _niches_cache


def classify_niche(text: str) -> tuple[str | None, list[str]]:
    """Classificação por palavras-chave (explicável). Retorna nicho e termos que justificaram."""
    t = " " + re.sub(r"[^a-z0-9 ]", " ", _norm(text or "")) + " "
    best, best_hits = None, []
    for n in niches():
        hits = [k for k in n["kw"] if f" {k} " in t]
        if len(hits) > len(best_hits):
            best, best_hits = n["id"], hits
    return best, best_hits


def upsert_advertiser(source: str, ext_id: str, name: str, url: str | None, is_demo: int, seen_at: str) -> str:
    a = db.one("SELECT id FROM advertisers WHERE source_code = ? AND external_id = ?", (source, ext_id))
    if a:
        db.execute("UPDATE advertisers SET name = ?, last_seen_at = ? WHERE id = ?", (name, seen_at, a["id"]))
        return a["id"]
    aid = db.new_id("adv_")
    db.insert("advertisers", {"id": aid, "source_code": source, "external_id": ext_id, "name": name, "page_url": url,
                              "first_seen_at": seen_at, "last_seen_at": seen_at, "is_demo": is_demo})
    return aid


def upsert_offer(domain: str | None, niche_id: str | None, is_demo: int, seen_at: str) -> str | None:
    if not domain:
        return None
    o = db.one("SELECT id, niche_id FROM offers WHERE landing_domain = ? AND is_demo = ?", (domain, is_demo))
    if o:
        if not o["niche_id"] and niche_id:
            db.execute("UPDATE offers SET niche_id = ? WHERE id = ?", (niche_id, o["id"]))
        return o["id"]
    oid = db.new_id("off_")
    db.insert("offers", {"id": oid, "landing_domain": domain, "name": domain, "niche_id": niche_id, "is_demo": is_demo, "first_seen_at": seen_at})
    return oid


def ingest(items: list[dict], run_id: str | None, collected_at: str | None = None, is_demo: int = 0) -> dict:
    """items: anúncios normalizados (ver integrations.meta_ad_library.normalize)."""
    collected_at = collected_at or db.now_iso()
    stats = {"found": len(items), "new": 0, "changed": 0, "unchanged": 0}
    seen: set[tuple] = set()
    with db.tx():
        for it in items:
            key = (it["source_code"], it["external_id"])
            if key in seen:  # duplicado dentro do mesmo lote
                continue
            seen.add(key)
            adv = upsert_advertiser(it["source_code"], it["advertiser_external_id"], it["advertiser_name"], it.get("advertiser_url"), is_demo, collected_at)
            text = " ".join(x or "" for x in (it.get("body_text"), it.get("title"), it.get("description")))
            niche_id, _ = classify_niche(text)
            offer = upsert_offer(it.get("landing_domain"), niche_id, is_demo, collected_at)
            existing = db.one("SELECT * FROM ads WHERE source_code = ? AND external_id = ?", key)
            fields = {k: it.get(k) for k in ("body_text", "title", "description", "cta", "media_type", "snapshot_url", "landing_url", "landing_domain", "start_date", "end_date", "is_active", "content_hash")}
            fields.update(languages=json.dumps(it.get("languages") or []), countries=json.dumps(sorted(set(it.get("countries") or []))),
                          platforms=json.dumps(it.get("platforms") or []), advertiser_id=adv, offer_id=offer, niche_id=niche_id, last_seen_at=collected_at)
            if not existing:
                ad_id = db.new_id("ad_")
                db.insert("ads", {"id": ad_id, "source_code": it["source_code"], "external_id": it["external_id"], "first_seen_at": collected_at, "is_demo": is_demo, **fields})
                change = "new"
                stats["new"] += 1
            else:
                ad_id = existing["id"]
                prev_c = set(db.jload(existing["countries"], []))
                fields["countries"] = json.dumps(sorted(prev_c | set(it.get("countries") or [])))
                if existing["content_hash"] != it.get("content_hash"):
                    change = "changed"
                elif existing["is_active"] and not it.get("is_active"):
                    change = "stopped"
                elif not existing["is_active"] and it.get("is_active"):
                    change = "reactivated"
                else:
                    change = "unchanged"
                stats["changed" if change != "unchanged" else "unchanged"] += 1
                db.update("ads", {"id": ad_id}, fields)
            db.insert("ad_snapshots", {"id": db.new_id("snp_"), "ad_id": ad_id, "run_id": run_id, "collected_at": collected_at,
                                       "is_active": int(it.get("is_active") or 0), "content_hash": it.get("content_hash") or "", "change_kind": change, "is_demo": is_demo})
    return stats
