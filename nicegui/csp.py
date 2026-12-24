import re
import secrets

from fastapi import Response

from .version import __version__

SCRIPT_TAG = re.compile(r'<script(?=[\s>])|<link(?= rel="modulepreload")', re.IGNORECASE)


def add_strict_csp(response: Response, prefix: str) -> None:
    """Allow only the scripts which are part of the given page, using a fresh nonce for every response.

    The elements are embedded with escaped angle brackets, so script tags in their content don't get the nonce.
    """
    nonce = secrets.token_urlsafe(16)
    html = bytes(response.body).decode()
    html = html.replace('<head>', f'<head><script src="{prefix}/_nicegui/{__version__}/static/csp.js"></script>', 1)
    html = SCRIPT_TAG.sub(rf'\g<0> nonce={nonce}', html)  # without quotes because the tag might be part of a JS string
    response.body = html.encode()
    response.headers['Content-Length'] = str(len(response.body))
    response.headers['Content-Security-Policy'] = \
        f"script-src 'nonce-{nonce}' 'strict-dynamic'; object-src 'none'; base-uri 'none'"
