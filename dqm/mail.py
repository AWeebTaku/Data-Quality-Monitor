import os, smtplib
from email.message import EmailMessage


def send(to: str, subject: str, body: str):
    if not to or any(ch in to for ch in ',;<> \r\n\t'):  # exactly one bare address; a list would bypass per-address opt-in
        raise ValueError("recipient must be a single email address")
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = os.environ.get("DQM_SMTP_FROM", "dqm@localhost"), to, subject
    m.set_content(body)
    with smtplib.SMTP(os.environ.get("DQM_SMTP_HOST", "localhost"), int(os.environ.get("DQM_SMTP_PORT", 587)),
                      timeout=float(os.environ.get("DQM_SMTP_TIMEOUT", 10))) as s:  # without one, an unreachable mail host hangs the request forever
        if os.environ.get("DQM_SMTP_USER"):
            s.starttls()
            s.login(os.environ["DQM_SMTP_USER"], os.environ["DQM_SMTP_PASS"])
        s.send_message(m)
