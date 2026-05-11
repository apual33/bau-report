import smtplib
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import date, datetime

logger = logging.getLogger(__name__)


def _get_kw(d: date) -> int:
    return d.isocalendar()[1]


def _duration_label(start_str: str | None, ende_str: str | None) -> str:
    """Gibt '(Startdatum bis Enddatum)' zurück."""
    if not start_str or not ende_str:
        return ""
    return f" <em style='color:#888'>({start_str} bis {ende_str})</em>"


def _remaining_days_label(ende_str: str | None, today: date) -> str:
    """Gibt 'noch X Tage', 'endet heute' oder '' zurück."""
    if not ende_str:
        return ""
    try:
        end_date = datetime.strptime(ende_str, "%d.%m.%Y").date()
        delta = (end_date - today).days
        if delta == 0:
            return " <em style='color:#e67e22'>(endet heute)</em>"
        if delta == 1:
            return " <em style='color:#888'>(noch 1 Tag)</em>"
        if delta > 1:
            return f" <em style='color:#888'>(noch {delta} Tage)</em>"
        return " <em style='color:#c0392b'>(überfällig)</em>"
    except ValueError:
        return ""


def _grouped_items_html(
    items: list,
    today: date | None = None,
    show_duration: bool = False,
    show_remaining: bool = False,
    show_bis: bool = False,
    show_ende: bool = False,
    show_abgeschlossen: bool = False,
) -> str:
    if not items:
        return "<p><em>– Keine Einträge –</em></p>"

    # Fallback: reine Strings (kein Dict)
    if items and isinstance(items[0], str):
        return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"

    # Dicts mit "kategorie" + "aufgabe" — nach Kategorie gruppieren
    grouped: dict[str, list[tuple[date | None, str]]] = {}
    for item in items:
        kat = item.get("kategorie") or "Allgemein"
        aufgabe = item.get("aufgabe") or str(item)
        if show_duration:
            aufgabe += _duration_label(item.get("start"), item.get("ende"))
        if show_remaining and today and item.get("ende"):
            aufgabe += _remaining_days_label(item["ende"], today)
        if show_bis and item.get("ende"):
            aufgabe += f" <em style='color:#888'>(bis {item['ende']})</em>"
        if show_ende and item.get("ende"):
            aufgabe += f" <em style='color:#c0392b'>(sollte fertig sein: {item['ende']})</em>"
        if show_abgeschlossen and item.get("ende"):
            aufgabe += f" <em style='color:#27ae60'>(abgeschlossen {item['ende']})</em>"
        sort_key: date | None = None
        if show_abgeschlossen and item.get("ende"):
            try:
                sort_key = datetime.strptime(item["ende"], "%d.%m.%Y").date()
            except ValueError:
                pass
        grouped.setdefault(kat, []).append((sort_key, aufgabe))

    html = ""
    for kat, entries in grouped.items():
        if show_abgeschlossen:
            entries.sort(key=lambda x: x[0] or date.min)
        html += f'<p><strong>&#128296; {kat}</strong></p>'
        html += "<ul>" + "".join(f"<li>{a}</li>" for _, a in entries) + "</ul>"
    return html


def _build_html(analysis: dict, today: date) -> str:
    kw = _get_kw(today)
    prev_kw = today.isocalendar()[1] - 1
    next_kw = today.isocalendar()[1] + 1

    prev = analysis.get("vorherige_woche", {})
    curr = analysis.get("aktuelle_woche", {})
    nxt = analysis.get("naechste_woche", {})

    return f"""<!DOCTYPE html>
<html lang="de">
<body style="font-family: Arial, sans-serif; max-width: 700px; margin: 0 auto; color: #333; line-height: 1.6;">
  <p>Guten Morgen,</p>
  <p>anbei der automatische Statusbericht für die Haussanierung, Stand Mittwoch {today.strftime('%d.%m.%Y')}.</p>

  <hr style="border: 1px solid #ccc;">
  <h2 style="color: #555;">&#128197; LETZTE WOCHE (KW {prev_kw})</h2>
  <h3>&#9989; Abgeschlossen:</h3>
  {_grouped_items_html(prev.get('abgeschlossen', []), show_duration=True)}

  <hr style="border: 1px solid #ccc;">
  <h2 style="color: #555;">&#128198; DIESE WOCHE (KW {kw})</h2>
  <h3>&#9881;&#65039; Was läuft diese Woche:</h3>
  {_grouped_items_html(curr.get('laufend', []), show_duration=True)}

  <hr style="border: 1px solid #ccc;">
  <h2 style="color: #555;">&#128202; NÄCHSTE WOCHE (KW {next_kw})</h2>
  <h3>&#128640; Fängt neu an:</h3>
  {_grouped_items_html(nxt.get('faengt_neu_an', []), show_duration=True)}

  <hr style="border: 1px solid #ccc;">
  <h2 style="color: #c0392b;">&#9888;&#65039; SOLLTEN ABGESCHLOSSEN SEIN</h2>
  {_grouped_items_html(analysis.get('ueberfaellig', []), show_ende=True)}

  <hr style="border: 1px solid #ccc;">
  <h2 style="color: #27ae60;">&#9989; BEREITS ABGESCHLOSSEN</h2>
  {_grouped_items_html(analysis.get('bereits_abgeschlossen', []), show_abgeschlossen=True)}

  <hr style="border: 1px solid #ccc;">
  <p><em>Dieser Bericht wurde automatisch generiert.</em></p>
</body>
</html>"""


def _build_fallback_html(error_msg: str, today: date) -> str:
    kw = _get_kw(today)
    return f"""<!DOCTYPE html>
<html lang="de">
<body style="font-family: Arial, sans-serif; max-width: 700px; margin: 0 auto; color: #333;">
  <p>Guten Morgen,</p>
  <p>Der automatische Statusbericht für KW {kw} ({today.strftime('%d.%m.%Y')}) konnte nicht erstellt werden.</p>
  <p><strong>Fehler:</strong> {error_msg}</p>
  <p><em>Bitte den Bericht manuell überprüfen.</em></p>
</body>
</html>"""


def send_email(
    gmail_user: str,
    gmail_password: str,
    recipients: list[str],
    analysis: dict | None,
    today: date,
    test_mode: bool = False,
    error_msg: str | None = None,
):
    kw = _get_kw(today)
    subject = f"\U0001f3d7\ufe0f Bausanierung Wochenbericht \u2013 KW{kw} / {today.strftime('%d.%m.%Y')}"

    if analysis is not None:
        html_body = _build_html(analysis, today)
    else:
        html_body = _build_fallback_html(error_msg or "Unbekannter Fehler", today)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = gmail_user

    if test_mode:
        msg["To"] = gmail_user
        recipients = [gmail_user]
        logger.info("Test-Modus: Email wird nur an GMAIL_USER gesendet")
    else:
        msg["To"] = recipients[0]
        if len(recipients) > 1:
            msg["Cc"] = ", ".join(recipients[1:])

    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.login(gmail_user, gmail_password)
            smtp.sendmail(gmail_user, recipients, msg.as_string())
        logger.info(f"Email erfolgreich gesendet an: {', '.join(recipients)}")
    except Exception as e:
        logger.error(f"Email-Versand fehlgeschlagen: {e}")
        raise
