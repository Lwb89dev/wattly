"""Single access point for PyMuPDF.

Two things live here so the rest of the code doesn't have to care:

* **Module name.** PyMuPDF >= 1.24.3 exposes ``pymupdf``; importing the old
  ``fitz`` alias on PyMuPDF 2.x (Arch ships it) prints a ``FutureWarning`` on
  every launch. ``pymupdf`` is tried first, ``fitz`` is the fallback for older
  installs.
* **Import cost.** Loading libmupdf takes ~0.5 s *and ~115 MB of resident
  memory*. :func:`installed` answers "is it there?" without paying that (used
  by the Settings page). :func:`warm_up` pays it in the background, and is
  only called when the user opens the Import page — i.e. when a PDF is about
  to be uploaded — so people who just browse their archive never load it.
"""

from __future__ import annotations

import importlib
import importlib.util
import threading

_NAMES = ("pymupdf", "fitz")
_warm_lock = threading.Lock()
_warm_started = False


def installed() -> bool:
    """True when PyMuPDF can be found — without importing it."""
    try:
        return any(importlib.util.find_spec(name) is not None for name in _NAMES)
    except (ImportError, ValueError):
        return False


def load():
    """Import and return the PyMuPDF module, or ``None`` if unusable."""
    for name in _NAMES:
        try:
            return importlib.import_module(name)
        except ImportError:
            continue
    return None


def warm_up() -> threading.Thread | None:
    """Import PyMuPDF on a daemon thread, once per process.

    A concurrent first real use just waits on the import lock, so this can
    never make things slower than not calling it.
    """
    global _warm_started
    with _warm_lock:
        if _warm_started or not installed():
            return None
        _warm_started = True

    def _run() -> None:
        load()

    thread = threading.Thread(target=_run, name="wattly-mupdf-warmup", daemon=True)
    thread.start()
    return thread
