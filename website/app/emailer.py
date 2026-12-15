"""Sends the download-link email. Uses Resend's HTTP API if configured, else logs."""
import logging

import httpx

from . import config

log = logging.getLogger("clozeenough.email")


INSTALL_TEXT = (
    "To install: open Anki on your computer, then File > Import and choose the "
    ".apkg file. Open the deck's \"00 About and credits\" card for sources.\n\n"
)


def _limits() -> str:
    return f"valid for {config.DOWNLOAD_LINK_DAYS} days, up to {config.MAX_DOWNLOADS} downloads"


async def send_download_email(to: str, product_name: str, download_url: str) -> bool:
    subject = f"Your download: {product_name}"
    text = (
        f"Thanks for buying {product_name}!\n\n"
        f"Download it here (link {_limits()}):\n{download_url}\n\n"
        + INSTALL_TEXT
        + f"Questions? Reply to {config.SUPPORT_EMAIL}.\n"
    )
    return await _send(to, subject, text)


async def send_relink_email(to: str, links: list[tuple[str, str]]) -> bool:
    """Email fresh download links. links is a list of (product name, url)."""
    lines = "\n\n".join(f"{name}:\n{url}" for name, url in links)
    text = (
        f"Here are new download links for your decks (each link {_limits()}). "
        "Any older links for these decks no longer work.\n\n"
        f"{lines}\n\n"
        + INSTALL_TEXT
        + "If you didn't ask for this email, you can ignore it.\n"
        f"Questions? Reply to {config.SUPPORT_EMAIL}.\n"
    )
    return await _send(to, "Your new download links", text)


async def _send(to: str, subject: str, text: str) -> bool:
    if not config.RESEND_API_KEY:
        log.warning("RESEND_API_KEY not set; would have emailed %s:\n%s", to, text)
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {config.RESEND_API_KEY}"},
                json={
                    "from": config.EMAIL_FROM,
                    "to": [to],
                    "reply_to": config.SUPPORT_EMAIL,
                    "subject": subject,
                    "text": text,
                },
            )
        r.raise_for_status()
        return True
    except httpx.HTTPError:
        log.exception("Failed to send email to %s", to)
        return False
