import logging
import os
import ssl

import certifi
import httpx
from openai import OpenAI

from config import get_openai_api_key

logger = logging.getLogger("meetbrief")

_ssl_context = None


def ssl_verify_disabled():
    raw = os.getenv("OPENAI_SSL_VERIFY", "true").strip().lower()
    return raw in {"0", "false", "no", "off"}


def build_ssl_context():
    global _ssl_context
    if _ssl_context is not None:
        return _ssl_context

    context = ssl.create_default_context()
    try:
        context.load_verify_locations(cafile=certifi.where())
    except Exception:
        logger.warning("Could not load the default certificate bundle")

    if hasattr(ssl, "enum_certificates"):
        loaded = 0
        for store in ("CA", "ROOT"):
            try:
                for cert, encoding, _trust in ssl.enum_certificates(store):
                    if encoding != "x509_asn":
                        continue
                    try:
                        context.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(cert))
                        loaded += 1
                    except ssl.SSLError:
                        continue
            except Exception:
                continue
        logger.info("Loaded %s certificates from the Windows certificate store", loaded)

    _ssl_context = context
    return context


def create_openai_client(timeout_seconds):
    api_key = get_openai_api_key()
    verify = False if ssl_verify_disabled() else build_ssl_context()
    http_client = httpx.Client(verify=verify, timeout=timeout_seconds)
    return OpenAI(api_key=api_key, timeout=timeout_seconds, http_client=http_client)


def connection_error_message(exc, action):
    cause = str(getattr(exc, "__cause__", "") or exc)
    if "CERTIFICATE_VERIFY_FAILED" in cause or "certificate verify failed" in cause.lower():
        return (
            f"Could not verify the secure connection to OpenAI while {action}. "
            "This is usually a local antivirus or proxy certificate issue."
        )
    return f"Could not reach OpenAI to {action}. Check your internet connection."
