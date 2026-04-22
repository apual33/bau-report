"""
Einmaliger Claude-API-Call zur Hierarchie-Erkennung (Kategorie vs. Aufgabe).
Ergebnis wird in hierarchy_cache.json gecacht, Key = Hash der Eintrags-IDs+Namen.
Bei unveränderter PDF wird der Cache verwendet – kein erneuter API-Call.
"""

import json
import hashlib
import logging
import re
from pathlib import Path

import anthropic

logger = logging.getLogger(__name__)

CACHE_FILE = Path(__file__).parent / "hierarchy_cache.json"


def _compute_hash(entries: list[dict]) -> str:
    """Stabiler Fingerprint aus sortierten IDs + Namen."""
    fingerprint = "|".join(
        f"{e['id']}:{e['name']}" for e in sorted(entries, key=lambda x: x["id"])
    )
    return hashlib.sha256(fingerprint.encode()).hexdigest()[:16]


def _load_cache() -> dict:
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_cache(cache: dict) -> None:
    CACHE_FILE.write_text(
        json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _call_claude(entries: list[dict], api_key: str) -> dict:
    entries_str = "\n".join(
        f"  ID {e['id']}: {e['name']} | {e.get('start', '?')} – {e.get('ende', '?')}"
        for e in entries
    )

    user_prompt = f"""Hier sind alle Einträge eines Bauprojekt-Zeitplans:
{entries_str}

Bestimme welche Einträge Überkategorien sind und welche echte Arbeitsaufgaben.
Überkategorien erkennst du an: übergeordnetem Namen (z.B. 'Rohbau', 'Elektro'),
langer Zeitspanne die andere umschließt, oder typischen Sammelbezeichnungen im Bauwesen.

Antworte mit:
{{
  "kategorien": [{{"id": 1, "name": "Rohbau- + Abbrucharbeiten"}}, ...],
  "aufgaben": [{{"id": 2, "kategorie": "Rohbau- + Abbrucharbeiten"}}, ...]
}}"""

    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=2048,
        temperature=0,
        system="Du analysierst eine Projektplan-Struktur. Antworte ausschließlich als JSON ohne Markdown-Codeblöcke.",
        messages=[{"role": "user", "content": user_prompt}],
    )

    response_text = message.content[0].text
    json_match = re.search(r"\{.*\}", response_text, re.DOTALL)
    if json_match:
        return json.loads(json_match.group())
    return json.loads(response_text)


def enrich_with_hierarchy(entries: list[dict], api_key: str) -> list[dict]:
    """Gibt nur Aufgaben zurück (Kategorien herausgefiltert), jede mit 'kategorie'-Feld.

    Beim ersten Aufruf wird Claude API kontaktiert und das Ergebnis gecacht.
    Folgeaufrufe mit derselben PDF lesen aus dem Cache.
    Fallback bei API-Fehler: alle Einträge als Aufgaben ohne Kategorie.
    """
    cache_key = _compute_hash(entries)
    cache = _load_cache()

    if cache_key in cache:
        logger.info(f"Hierarchie aus Cache (Hash: {cache_key})")
        hierarchy = cache[cache_key]
    else:
        logger.info(f"Hierarchie-Erkennung via Claude API (Hash: {cache_key}) ...")
        try:
            hierarchy = _call_claude(entries, api_key)
            cache[cache_key] = hierarchy
            _save_cache(cache)
            logger.info("Hierarchie gecacht → hierarchy_cache.json")
        except Exception as e:
            logger.error(f"Hierarchie-API-Fehler: {e} – Fallback: alle Einträge als Aufgaben")
            return [{**entry, "kategorie": None} for entry in entries]

    kategorie_ids = {k["id"] for k in hierarchy.get("kategorien", [])}
    aufgabe_to_kat = {a["id"]: a["kategorie"] for a in hierarchy.get("aufgaben", [])}

    result = []
    for entry in entries:
        if entry["id"] in kategorie_ids:
            continue  # Kategorien nicht als Aufgaben ausgeben
        result.append({
            **entry,
            "kategorie": aufgabe_to_kat.get(entry["id"]),
        })

    logger.info(f"Hierarchie: {len(kategorie_ids)} Kategorien, {len(result)} Aufgaben")
    return result
