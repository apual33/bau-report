import logging
import logging.handlers
import sys
import argparse
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)


def setup_logging():
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    file_handler = logging.handlers.TimedRotatingFileHandler(
        LOG_DIR / "report.log",
        when="D",
        interval=1,
        backupCount=28,
        encoding="utf-8",
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))

    root.addHandler(file_handler)
    root.addHandler(console_handler)


def main():
    setup_logging()
    logger = logging.getLogger(__name__)

    parser = argparse.ArgumentParser(description="Bausanierung Wochenreport")
    parser.add_argument(
        "--test",
        action="store_true",
        help="Test-Modus: Email nur an GMAIL_USER senden",
    )
    parser.add_argument(
        "--debug-pdf",
        action="store_true",
        help="Debug: Parsed PDF-Tasks als JSON ausgeben und beenden",
    )
    parser.add_argument(
        "--debug-tasks",
        action="store_true",
        help="Debug: Tasks mit kategorie/aufgabe/start/ende ausgeben und beenden",
    )
    args = parser.parse_args()

    logger.info(f"Starte Bausanierung Report{'  [TEST-MODUS]' if args.test else ''}")

    # Config laden und validieren
    from config import (
        validate_config,
        PDF_PATH,
        GMAIL_USER,
        GMAIL_APP_PASSWORD,
        RECIPIENT_1,
        RECIPIENT_2,
        ANTHROPIC_API_KEY,
    )

    try:
        validate_config()
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)

    berlin_tz = ZoneInfo("Europe/Berlin")
    today = datetime.now(tz=berlin_tz).date()

    # Schritt 1: PDF lesen
    logger.info(f"Lese PDF: {PDF_PATH}")
    from pdf_reader import read_pdf
    pdf_content = read_pdf(PDF_PATH)  # exit(1) bei Fehler

    if args.debug_pdf:
        import json
        print(json.dumps(pdf_content["tasks"], indent=2, ensure_ascii=False))
        sys.exit(0)

    if args.debug_tasks:
        tasks = pdf_content["tasks"]
        print(f"=== {len(tasks)} Einträge geparst ===\n")
        for t in tasks:
            print(f"  {t['id']:>3}. {t['name']:<45}  {t.get('start') or '?':>10} – {t.get('ende') or '?'}")
        sys.exit(0)

    # Schritt 2: Hierarchie-Erkennung (einmalig, gecacht)
    logger.info("Hierarchie-Erkennung ...")
    from hierarchy import enrich_with_hierarchy
    enriched_tasks = enrich_with_hierarchy(pdf_content["tasks"], ANTHROPIC_API_KEY)
    pdf_content = {**pdf_content, "tasks": enriched_tasks}

    # Schritt 3: Claude-Analyse
    logger.info("Starte Claude-Analyse...")
    from analyzer import analyze_pdf_content
    analysis = None
    error_msg = None

    try:
        analysis = analyze_pdf_content(pdf_content, ANTHROPIC_API_KEY)
        if analysis is None:
            error_msg = "JSON-Parsing nach Retry fehlgeschlagen"
            logger.error(error_msg)
    except Exception as e:
        logger.error(f"Claude API Fehler: {e}")
        sys.exit(2)

    # Schritt 3: Email versenden
    logger.info("Versende Email...")
    from email_sender import send_email

    try:
        send_email(
            gmail_user=GMAIL_USER,
            gmail_password=GMAIL_APP_PASSWORD,
            recipient_1=RECIPIENT_1,
            recipient_2=RECIPIENT_2,
            analysis=analysis,
            today=today,
            test_mode=args.test,
            error_msg=error_msg,
        )
    except Exception as e:
        logger.error(f"Email-Versand Fehler: {e}")
        sys.exit(3)

    logger.info("Report erfolgreich abgeschlossen.")
    sys.exit(0)


if __name__ == "__main__":
    main()
