"""Global company-registry backbone: GLEIF LEI records (covers EU, US, CN, JP, LATAM registries).

Each LEI record carries the legal name, legal/HQ address, the *official business register*
the entity is filed with (registrationAuthority id + local registry number) and its status.
"""
from __future__ import annotations

import logging

from .. import net

log = logging.getLogger("100index.gleif")
API = "https://api.gleif.org/api/v1"

# A few registration-authority codes -> human-readable registry names (GLEIF RA list)
RA_NAMES = {
    "RA000665": "SEC EDGAR / Delaware Division of Corporations",
    "RA000602": "Delaware Division of Corporations",
    "RA000585": "Companies House (UK)",
    "RA000242": "Handelsregister (Germany)",
    "RA000189": "Registre du Commerce et des Sociétés (France)",
    "RA000463": "Kamer van Koophandel (Netherlands)",
    "RA000412": "Legal Entities Registry (Japan, NTA corporate number)",
    "RA000110": "Commercial register (Switzerland)",
    "RA000123": "State Administration for Market Regulation (China, USCC)",
    "RA000100": "Receita Federal CNPJ (Brazil)",
}


def _pick(records: list[dict], country: str) -> dict | None:
    def score(r):
        e = r["attributes"]["entity"]
        s = 0
        if e.get("status") == "ACTIVE":
            s += 2
        if (e.get("legalAddress") or {}).get("country") == country or \
           (e.get("headquartersAddress") or {}).get("country") == country:
            s += 3
        if not e.get("associatedEntity"):
            s += 1
        if r["attributes"]["registration"].get("status") == "ISSUED":
            s += 1
        return s
    return max(records, key=score) if records else None


def lookup(company: dict) -> dict | None:
    lei = company.get("lei")
    if lei:
        rec = net.get_json(f"{API}/lei-records/{lei}")["data"]
    else:
        recs = net.get_json(f"{API}/lei-records", params={
            "filter[entity.legalName]": company["legal_name"], "page[size]": 10})["data"]
        if not recs:
            recs = net.get_json(f"{API}/lei-records", params={
                "filter[fulltext]": company["legal_name"], "page[size]": 10})["data"]
        rec = _pick(recs, company["hq"])
    if not rec:
        return None
    a = rec["attributes"]
    e = a["entity"]
    ra = (e.get("registeredAt") or {}).get("id")
    hq = e.get("headquartersAddress") or {}
    return {
        "lei": a["lei"],
        "legal_name": (e.get("legalName") or {}).get("name"),
        "jurisdiction": e.get("jurisdiction"),
        "legal_form": (e.get("legalForm") or {}).get("other") or (e.get("legalForm") or {}).get("id"),
        "entity_status": e.get("status"),
        "registry_id": ra,
        "registry_name": RA_NAMES.get(ra, ra),
        "registry_number": e.get("registeredAs"),
        "hq_city": hq.get("city"),
        "hq_country": hq.get("country"),
        "founded": (e.get("creationDate") or "")[:10] or None,
        "lei_status": a["registration"].get("status"),
        "lei_next_renewal": (a["registration"].get("nextRenewalDate") or "")[:10] or None,
    }
