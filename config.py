import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

PDF_PATH = os.getenv("PDF_PATH")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
RECIPIENT_1 = os.getenv("RECIPIENT_1")
RECIPIENT_2 = os.getenv("RECIPIENT_2")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")


def validate_config():
    missing = [
        name
        for name, val in [
            ("PDF_PATH", PDF_PATH),
            ("GMAIL_USER", GMAIL_USER),
            ("GMAIL_APP_PASSWORD", GMAIL_APP_PASSWORD),
            ("RECIPIENT_1", RECIPIENT_1),
            ("RECIPIENT_2", RECIPIENT_2),
            ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
        ]
        if not val
    ]
    if missing:
        raise ValueError(f"Fehlende Konfiguration in .env: {', '.join(missing)}")
