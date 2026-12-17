"""Sends the download-link email. Uses Resend's HTTP API if configured, else logs."""
import json
import logging

from . import config, net

log = logging.getLogger("clozeenough.email")


INSTALL_TEXT = (
    "To install: open Anki on your computer, then File > Import and choose the "
    ".apkg file. Open the deck's \"00 About and credits\" card for sources.\n\n"
)


def _limits() -> str:
    return "it doesn't expire and has no download limit"


async def send_download_email(to: str, product_name: str, download_url: str) -> bool:
    subject = f"Your download: {product_name}"
    text = (
        f"Thanks for buying {product_name}!\n\n"
        f"Download it here ({_limits()}):\n{download_url}\n\n"
        f"It's also in Your decks at {config.SITE_URL}/account when you sign in with Google "
        "(the account you bought with, or one using this email address), where you can "
        "study it online and download it again any time.\n\n"
        + INSTALL_TEXT
        + f"Questions? Reply to {config.SUPPORT_EMAIL}.\n"
    )
    return await _send(to, subject, text)


async def send_relink_email(to: str, links: list[tuple[str, str]]) -> bool:
    """Email fresh download links. links is a list of (product name, url)."""
    lines = "\n\n".join(f"{name}:\n{url}" for name, url in links)
    text = (
        f"Here are new download links for your decks (each link: {_limits()}). "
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
        body, status, _ = await net.request(
            "POST",
            "https://api.resend.com/emails",
            {"Authorization": f"Bearer {config.RESEND_API_KEY}", "Content-Type": "application/json"},
            json.dumps({
                "from": config.EMAIL_FROM,
                "to": [to],
                "reply_to": config.SUPPORT_EMAIL,
                "subject": subject,
                "text": text,
            }),
            timeout=10,
        )
        if status >= 400:
            log.error("Resend refused email to %s (%s): %s", to, status, body[:300])
            return False
        return True
    except Exception:
        log.exception("Failed to send email to %s", to)
        return False
