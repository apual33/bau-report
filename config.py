import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

PDF_PATH = os.getenv("PDF_PATH")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

recipients = []
i = 1
while True:
    r = os.getenv(f"RECIPIENT_{i}")
    if not r:
        break
    recipients.append(r)
    i += 1


def validate_config():
    missing = [
        name
        for name, val in [
            ("PDF_PATH", PDF_PATH),
            ("GMAIL_USER", GMAIL_USER),
            ("GMAIL_APP_PASSWORD", GMAIL_APP_PASSWORD),
            ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
        ]
        if not val
    ]
    if not recipients:
        missing.append("RECIPIENT_1 (mindestens ein Empfänger erforderlich)")
    if missing:
        raise ValueError(f"Fehlende Konfiguration in .env: {', '.join(missing)}")
