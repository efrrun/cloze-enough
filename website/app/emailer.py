"""Sends the download-link email. Uses Resend's HTTP API if configured, else logs."""
import logging

import httpx

from . import config

log = logging.getLogger("clozeenough.email")


def send_download_email(to: str, product_name: str, download_url: str) -> bool:
    subject = f"Your download: {product_name}"
    text = (
        f"Thanks for buying {product_name}!\n\n"
        f"Download it here (link valid for {config.DOWNLOAD_LINK_DAYS} days, "
        f"up to {config.MAX_DOWNLOADS} downloads):\n{download_url}\n\n"
        "To install: open Anki on your computer, then File > Import and choose the "
        ".apkg file. Open the deck's \"00 About and credits\" card for sources.\n\n"
        f"Questions? Reply to {config.SUPPORT_EMAIL}.\n"
    )
    if not config.RESEND_API_KEY:
        log.warning("RESEND_API_KEY not set; would have emailed %s:\n%s", to, text)
        return False
    try:
        r = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {config.RESEND_API_KEY}"},
            json={
                "from": config.EMAIL_FROM,
                "to": [to],
                "reply_to": config.SUPPORT_EMAIL,
                "subject": subject,
                "text": text,
            },
            timeout=10,
        )
        r.raise_for_status()
        return True
    except httpx.HTTPError:
        log.exception("Failed to send download email to %s", to)
        return False
