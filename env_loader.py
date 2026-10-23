"""
env_loader.py
───────────────
Loads secrets from a .env file at process startup, on every platform,
regardless of the current working directory the process was launched
from. This is what replaces manually running `$env:X="..."` in
PowerShell every session — set values once in .env, they're available
every time the program starts, forever, until you change them.

Why this needed its own small module instead of just calling
`load_dotenv()` inline in flask_app.py: the naive call
`load_dotenv()` with no arguments looks for a file named ".env" in the
CURRENT WORKING DIRECTORY — which is NOT always the project folder. It
depends on how the process was launched: running `python flask_app.py`
from a terminal that's cd'd into the project folder works fine, but
PyCharm's "Run" button, a Windows shortcut, a scheduled task, or a
Docker container can all launch the process with a different working
directory. This module resolves the path explicitly relative to THIS
file's own location instead, which is always correct no matter how or
from where the process was started — the one thing "read config
properly on Windows and Linux, in dev and on deployment" actually
requires.

Usage — call this as the very first thing flask_app.py does, before
importing anything that reads os.environ.get(...) at import time
(email_alerter, whatsapp_alerter, telegram_alerter, camera_manager all
do this):

    from env_loader import load_env
    load_env()
    # only now import/instantiate anything that reads env vars
"""

import os
import sys
from pathlib import Path


# Every secret the project currently uses. Extend this list as new
# integrations are added — it's what powers the "still missing" warning
# below, so a misconfigured deployment is loud and obvious at startup
# instead of silently failing three log lines later.
_KNOWN_VARS = [
    "SMTP_PASSWORD",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "DATABASE_URL",
    "NOVISENTRA_ADMIN_USER",
    "NOVISENTRA_ADMIN_PASS",
]

# Vars that are genuinely optional — their absence shouldn't print a
# warning (e.g. DATABASE_URL only matters once the RBAC layer is wired
# in; a deployment still running the old single-admin login won't have
# it set, and that's fine).
_OPTIONAL_VARS = {"DATABASE_URL", "NOVTEK_ADMIN_USERNAME", "NOVTEK_ADMIN_PASSWORD"}


def load_env(env_path: str = None) -> None:
    """
    Load a .env file into os.environ. Call once, at the very top of
    flask_app.py, before anything else.

    env_path: explicit path override. Normally left as None — the
    default resolves to a ".env" file sitting next to THIS module,
    i.e. the project root, regardless of the process's working
    directory.
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        print("[env_loader] ✗ 'python-dotenv' not installed. "
              "Run: pip install python-dotenv")
        print("[env_loader]   Falling back to whatever is already in "
              "the OS environment (old behavior).")
        _report_missing()
        return

    if env_path is None:
        # Resolve relative to this file's own location — NOT the
        # current working directory. This is the one line that makes
        # the whole thing actually work identically on Windows/Linux,
        # from PyCharm, from a terminal, or from a Docker container.
        env_path = Path(__file__).resolve().parent / ".env"
    else:
        env_path = Path(env_path)

    if not env_path.exists():
        print(f"[env_loader] ⚠ No .env file found at {env_path}")
        print(f"[env_loader]   Copy .env.example to .env in that same "
              f"folder and fill in real values.")
        _report_missing()
        return

    load_dotenv(dotenv_path=env_path, override=False)
    # override=False: an env var already set in the real OS environment
    # (e.g. by a Docker `environment:` block in production, or by CI)
    # always wins over .env — .env is a local-dev convenience layer,
    # never a way to silently shadow a real deployment's configuration.

    print(f"[env_loader] ✓ Loaded {env_path}")
    _report_missing()


def _report_missing() -> None:
    missing = [v for v in _KNOWN_VARS
               if v not in _OPTIONAL_VARS and not os.environ.get(v)]
    if missing:
        print(f"[env_loader] ⚠ Still not set: {', '.join(missing)} — "
              f"the corresponding feature(s) will be disabled until "
              f"these are filled in.")


if __name__ == "__main__":
    # Quick manual check: `python env_loader.py` prints exactly what
    # would happen at real startup, without running the whole app.
    load_env()
    print("\nCurrent values (blank = not set):")
    for var in _KNOWN_VARS:
        val = os.environ.get(var, "")
        shown = ("*" * min(len(val), 8)) if val and "PASS" in var.upper() or "TOKEN" in var.upper() or "SECRET" in var.upper() else val
        print(f"  {var} = {shown}")
