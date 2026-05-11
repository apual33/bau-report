import anthropic
import json
import logging
import re
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)


def _get_week_bounds(today: date):
    weekday = today.weekday()  # 0 = Montag
    curr_mon = today - timedelta(days=weekday)
    curr_sun = curr_mon + timedelta(days=6)
    prev_mon = curr_mon - timedelta(weeks=1)
    prev_sun = curr_mon - timedelta(days=1)
    next_mon = curr_mon + timedelta(weeks=1)
    next_sun = next_mon + timedelta(days=6)
    return prev_mon, prev_sun, curr_mon, curr_sun, next_mon, next_sun


def analyze_pdf_content(pdf_content: dict, api_key: str) -> dict | None:
    berlin_tz = ZoneInfo("Europe/Berlin")
    today = datetime.now(tz=berlin_tz).date()
    kw = today.isocalendar()[1]

    prev_mon, prev_sun, curr_mon, curr_sun, next_mon, next_sun = _get_week_bounds(today)

    # Einträge als nummerierte Liste formatieren – Hierarchie ist bereits vorberechnet
    entries = pdf_content.get("tasks", [])
    tasks_lines = [
        f"  {e['id']}. [{e.get('kategorie') or 'Allgemein'}] {e['name']} "
        f"| Start: {e.get('start') or '?'} | Ende: {e.get('ende') or '?'}"
        for e in entries
    ]
    tasks_str = "\n".join(tasks_lines) if tasks_lines else "(keine Einträge gefunden)"
    pdf_content_str = f"ARBEITSAUFGABEN (ID. [Kategorie] Name | Start | Ende):\n{tasks_str}"

    system_prompt = (
        "Du bist ein Projektcontroller für eine Haussanierung. Du erhältst eine Liste echter "
        "Arbeitsaufgaben (Kategorien wurden bereits herausgefiltert) sowie das heutige Datum. "
        "Wichtige Regeln:\n"
        "1. Die Liste enthält ausschließlich Arbeitsaufgaben – keine Überkategorien. "
        "Jede Aufgabe hat bereits ein 'kategorie'-Feld das du im JSON-Output verwendest.\n"
        "2. Einordnungslogik:\n"
        "   - bereits_abgeschlossen: Enddatum liegt VOR dem Montag der aktuellen Woche. "
        "Diese Aufgaben tauchen in KEINER anderen Kategorie auf.\n"
        "   - vorherige_woche.abgeschlossen: Enddatum liegt IN der vorherigen Woche.\n"
        "   - aktuelle_woche.laufend: Aufgabe überlappt mit der aktuellen Woche, d.h. "
        "Startdatum <= letzter Tag der aktuellen Woche UND Enddatum >= erster Tag der aktuellen Woche.\n"
        "   - naechste_woche.faengt_neu_an: Startdatum liegt GENAU IN der nächsten Woche "
        "(die genauen Datumsgrenzen stehen im User-Prompt). "
        "Aufgaben die erst in späteren Wochen starten gehören NICHT hier rein.\n"
        "   - ueberfaellig: Enddatum liegt VOR dem heutigen Datum UND Enddatum liegt NICHT vor dem Montag der aktuellen Woche "
        "(d.h. Enddatum >= Montag der aktuellen Woche ist FALSCH, also bereits_abgeschlossen hat Vorrang).\n"
        "3. Erfinde keine Aufgaben – nur was explizit im Plan steht.\n"
        "4. Datumsangaben sind im deutschen Format TT.MM.JJJJ.\n"
        "5. Antworte ausschließlich als JSON ohne Markdown-Codeblöcke."
    )

    user_prompt = f"""Heute ist {today.strftime('%d.%m.%Y')} (Mittwoch, KW{kw}).

Zeitfenster:
- Vorherige Woche (KW{prev_mon.isocalendar()[1]}): {prev_mon.strftime('%d.%m.%Y')} – {prev_sun.strftime('%d.%m.%Y')}
- Aktuelle Woche (KW{kw}): {curr_mon.strftime('%d.%m.%Y')} – {curr_sun.strftime('%d.%m.%Y')}
- Nächste Woche (KW{next_mon.isocalendar()[1]}): {next_mon.strftime('%d.%m.%Y')} – {next_sun.strftime('%d.%m.%Y')}

Projektplan-Inhalt:
{pdf_content_str}

Erstelle eine JSON-Analyse mit dieser Struktur.
Jedes Element in ALLEN Arrays hat die Felder "kategorie", "aufgabe", "start" und "ende" (TT.MM.JJJJ):
{{
  "vorherige_woche": {{
    "abgeschlossen": [{{"kategorie": "Rohbau", "aufgabe": "Beispiel", "start": "21.04.2026", "ende": "25.04.2026"}}, ...]
  }},
  "aktuelle_woche": {{
    "laufend": [{{"kategorie": "Rohbau", "aufgabe": "Beispiel", "start": "24.04.2026", "ende": "02.05.2026"}}, ...]
  }},
  "naechste_woche": {{  // NUR Aufgaben mit Startdatum zwischen {next_mon.strftime('%d.%m.%Y')} und {next_sun.strftime('%d.%m.%Y')}
    "faengt_neu_an": [{{"kategorie": "Rohbau", "aufgabe": "Beispiel", "start": "05.05.2026", "ende": "08.05.2026"}}, ...]
  }},
  "ueberfaellig": [{{"kategorie": "Rohbau", "aufgabe": "Beispiel", "start": "01.04.2026", "ende": "10.04.2026"}}, ...],
  "bereits_abgeschlossen": [{{"aufgabe": "Beispiel", "kategorie": "Rohbau", "ende": "22.04.2026"}}, ...]
}}
Regeln:
- bereits_abgeschlossen: NUR Aufgaben deren Enddatum VOR {curr_mon.strftime('%d.%m.%Y')} (Montag der aktuellen Woche) liegt.
  Diese Aufgaben dürfen in KEINER anderen Kategorie auftauchen.
- naechste_woche.faengt_neu_an darf NUR Aufgaben enthalten deren Startdatum zwischen
  {next_mon.strftime('%d.%m.%Y')} und {next_sun.strftime('%d.%m.%Y')} liegt.
- Aufgaben mit Startdatum ab {(next_sun + timedelta(days=1)).strftime('%d.%m.%Y')} oder später gehören NICHT in naechste_woche.
- Wenn für eine Liste keine Aufgaben existieren, gib zwingend ein leeres Array [] zurück."""

    client = anthropic.Anthropic(api_key=api_key)

    def call_api() -> str:
        message = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=2048,
            temperature=0,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return message.content[0].text

    for attempt in range(2):
        try:
            response_text = call_api()
            json_match = re.search(r"\{.*\}", response_text, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return json.loads(response_text)
        except json.JSONDecodeError as e:
            if attempt == 0:
                logger.warning(f"JSON-Parsing-Fehler (Versuch 1): {e}. Retry...")
                continue
            logger.error(f"JSON-Parsing-Fehler nach Retry: {e}")
            return None
