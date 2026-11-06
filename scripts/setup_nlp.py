"""Download the NLTK corpora and spaCy model used by ResumeGuardian AI.

Usage::

    python scripts/setup_nlp.py

Safe to run repeatedly. Uses the ``certifi`` CA bundle when available, which
fixes the common ``CERTIFICATE_VERIFY_FAILED`` error on macOS python.org builds.
"""

from __future__ import annotations

import os
import subprocess
import sys

NLTK_PACKAGES = ("stopwords", "punkt", "punkt_tab", "wordnet", "omw-1.4")
SPACY_MODEL = "en_core_web_sm"


def configure_ssl() -> None:
    """Point Python's SSL at certifi's CA bundle if the package is installed."""
    try:
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except ImportError:
        pass


def download_nltk() -> bool:
    """Download every required NLTK package; return True if all succeeded."""
    import nltk

    results = {pkg: nltk.download(pkg, quiet=True) for pkg in NLTK_PACKAGES}
    for pkg, ok in results.items():
        print(f"  nltk:{pkg:<10} {'ok' if ok else 'FAILED'}")
    return all(results.values())


def download_spacy() -> bool:
    """Install the spaCy English model if it is not already available."""
    try:
        import spacy

        spacy.load(SPACY_MODEL)
        print(f"  spacy:{SPACY_MODEL} already installed")
        return True
    except OSError:
        code = subprocess.call([sys.executable, "-m", "spacy", "download", SPACY_MODEL])
        return code == 0


def main() -> int:
    """Run all downloads and return a process exit code."""
    configure_ssl()
    print("Setting up NLP resources…")
    ok = download_nltk() & download_spacy()
    print("Done." if ok else "Some downloads failed; the app will fall back to simpler NLP.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
