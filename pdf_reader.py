import re
import pdfplumber
import logging
import sys
from datetime import datetime, timedelta, date

logger = logging.getLogger(__name__)

# Matched: "1 Rohbau- + Abbrucharbeiten 57 dys Mon 20.04.26 Tue 07.07.26"
# Gruppe 5 (optional): Text nach dem Enddatum – Namensüberlauf der NACH den Daten
# im pdfplumber-Output erscheint (z.B. "... Wed 22.04.26 Boden").
_ENTRY_PATTERN = re.compile(
    r'^(\d+)\s+'                        # Gruppe 1: ID
    r'(.+?)\s+'                         # Gruppe 2: Vorgangsname (lazy)
    r'\d+\s+dys?\s+'                    # Duration
    r'[A-Za-z]{2,3}\s+'                 # Start-Wochentag
    r'(\d{2}\.\d{2}\.\d{2})\s+'        # Gruppe 3: Startdatum
    r'[A-Za-z]{2,3}\s+'                 # End-Wochentag
    r'(\d{2}\.\d{2}\.\d{2})'           # Gruppe 4: Enddatum
    r'(?:\s+(.+))?$'                    # Gruppe 5: optionaler Namensüberlauf nach Datum
)

_DATE_IN_LINE = re.compile(r'\d{2}\.\d{2}\.\d{2}')

# Schlüsselwörter aus der Gantt-Legende – Fortsetzungszeilen die eines davon
# enthalten werden verworfen (und beenden das Zusammenführen für den aktuellen Eintrag).
_LEGEND_STOP_WORDS = (
    "Project:", "Task", "Milestone", "Summary", "Manual",
    "Inactive", "Duration-only", "Finish-only", "External",
    "Deadline", "Page ", "Date:",
)


def _parse_date(date_str: str | None) -> date | None:
    """Parst DD.MM.YY oder DD.MM.YYYY, optional mit Wochentag-Prefix."""
    if not date_str:
        return None
    cleaned = re.sub(r'^[A-Za-z]{2,3}\s+', '', date_str.strip())
    for fmt in ("%d.%m.%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _normalize_date(date_str: str | None, is_end: bool) -> str | None:
    """Verschiebt Wochenend-Daten: Start Sa/So → nächster Mo; Ende Sa/So → vorheriger Fr."""
    d = _parse_date(date_str)
    if d is None:
        return date_str
    wd = d.weekday()  # 0=Mo … 5=Sa, 6=So
    if is_end:
        if wd == 5:
            d -= timedelta(days=1)   # Sa → Fr
        elif wd == 6:
            d -= timedelta(days=2)   # So → Fr
    else:
        if wd == 5:
            d += timedelta(days=2)   # Sa → Mo
        elif wd == 6:
            d += timedelta(days=1)   # So → Mo
    return d.strftime("%d.%m.%Y")


def _is_legend_line(line: str) -> bool:
    return any(kw in line for kw in _LEGEND_STOP_WORDS)


def _join_continuation_lines(text: str) -> list[str]:
    """Hängt Vorgangsname-Überlaufzeilen an die vorherige ID-Zeile.

    Regel: Eine Zeile ist Fortsetzung wenn sie
      - nicht mit einer Zahl beginnt (keine neue ID), UND
      - kein Datumsmuster enthält (also reiner Namenstext).
    Zeilen mit Datum aber ohne ID (z.B. abgetrennte Datumszeile) werden
    ebenfalls an die vorherige Zeile gehängt, da sie zur selben Zeile gehören.
    Enthält eine Fortsetzungszeile ein Gantt-Legende-Schlüsselwort, wird sie
    verworfen – der Name des aktuellen Eintrags endet dort.
    """
    joined: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r'^\d+\s', stripped):
            joined.append(stripped)
        elif joined and _is_legend_line(stripped):
            # Gantt-Legende erreicht – nicht anhängen, Zeile verwerfen
            continue
        elif joined and not _DATE_IN_LINE.search(stripped):
            joined[-1] = joined[-1] + " " + stripped
        elif joined:
            joined[-1] = joined[-1] + " " + stripped
    return joined


def _shift_week(date_str: str | None) -> str | None:
    """Verschiebt ein Datum um 7 Tage nach hinten."""
    d = _parse_date(date_str)
    if d is None:
        return date_str
    return (d + timedelta(weeks=1)).strftime("%d.%m.%Y")


def read_pdf(pdf_path: str) -> dict:
    try:
        raw_text = ""
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    raw_text += text + "\n"

        entries: list[dict] = []
        for line in _join_continuation_lines(raw_text):
            m = _ENTRY_PATTERN.match(line)
            if not m:
                continue

            entry_id = int(m.group(1))
            name = m.group(2).strip()
            start_raw = m.group(3)
            ende_raw = m.group(4)
            trailing = m.group(5)

            # Namensüberlauf nach dem Datum anhängen (Fix 1)
            if trailing and trailing.strip():
                name = name + " " + trailing.strip()

            start_norm = _normalize_date(start_raw, is_end=False)
            ende_norm = _normalize_date(ende_raw, is_end=True)

            # Einträge mit Ende < Start verwerfen – kaputte Kategorien aus PDF-Export (Fix 2)
            start_date = _parse_date(start_norm)
            ende_date = _parse_date(ende_norm)
            if start_date and ende_date and ende_date < start_date:
                logger.warning(
                    f"Eintrag ID {entry_id} '{name}' verworfen: "
                    f"Ende ({ende_norm}) liegt vor Start ({start_norm})"
                )
                continue

            entries.append({
                "id": entry_id,
                "name": name,
                "start": _shift_week(start_norm),
                "ende": _shift_week(ende_norm),
            })

        logger.info(f"PDF gelesen: {len(entries)} Einträge, {len(raw_text)} Zeichen Text")
        return {"tasks": entries, "raw_text": raw_text}

    except FileNotFoundError:
        logger.error(f"PDF nicht gefunden: {pdf_path}")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Fehler beim Lesen der PDF: {e}")
        sys.exit(1)
