"""
meta_whatsapp_alerter.py
──────────────────────────
WhatsApp delivery via Meta's own Cloud API — direct, no Twilio, no BSP
markup, no paywalled Content Editor. Template creation and approval are
free with Meta directly; you only pay Meta's per-message rate once
you're sending real traffic (utility-category messages to India: a
fraction of a cent each).

Same send(alert) interface as TelegramAlerter/EmailAlerter, so it drops
into flask_app.py's alert_dispatcher the same way.

One-time setup — see chat for the full walkthrough:
  1. Create a Meta Developer app, add the WhatsApp product
  2. Create + get approval for a Utility-category template named
     "novisentra_alert" with 5 variables: alert type, person, zone,
     severity, time
  3. Generate a permanent access token via a System User (never-expiring)
  4. Set in .env:
       META_WHATSAPP_TOKEN=...
       META_PHONE_NUMBER_ID=...
       META_TEMPLATE_NAME=novisentra_alert
  5. In rules_config.yaml:
       meta_whatsapp:
         enabled: true
         recipient_number: "+919876543210"
         alert_types: [...]   # same filtering convention as telegram/email
"""

import os
import sys
import time
import queue
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
try:
    from utils.logger import get_logger
    _log = get_logger("meta_whatsapp_alerter")
except Exception:
    import logging
    _log = logging.getLogger("meta_whatsapp_alerter")

GRAPH_API_VERSION = "v21.0"


class MetaWhatsAppAlerter:

    def __init__(self, config: dict):
        self._enabled     = config.get("enabled", False)
        self._alert_types = set(config.get("alert_types", []))

        self._token           = os.environ.get("META_WHATSAPP_TOKEN", "")
        self._phone_number_id = os.environ.get("META_PHONE_NUMBER_ID", "")
        self._template_name   = os.environ.get("META_TEMPLATE_NAME", "novisentra_alert")

        raw = config.get("recipient_number", "")
        self._recipient = self._parse_number(str(raw))

        self._send_queue = queue.Queue(maxsize=50)

        if not self._enabled:
            _log.info("Meta WhatsApp alerts disabled (meta_whatsapp.enabled=false in config).")
            return

        if not self._token or not self._phone_number_id:
            _log.warning("Meta WhatsApp enabled but META_WHATSAPP_TOKEN / "
                        "META_PHONE_NUMBER_ID env vars not set.")
            self._enabled = False
            return

        if not self._recipient:
            _log.warning("Meta WhatsApp: recipient_number not configured.")
            self._enabled = False
            return

        try:
            import requests  # noqa: F401
        except ImportError:
            _log.warning("'requests' package not installed. Run: pip install requests")
            self._enabled = False
            return

        _log.info(f"Meta WhatsApp ready | phone_number_id: {self._phone_number_id} | "
                  f"template: {self._template_name} | 1 recipient configured")

        threading.Thread(target=self._worker, daemon=True, name="meta-wa-worker").start()

    @staticmethod
    def _parse_number(raw) -> str:
        digits = "".join(c for c in str(raw) if c.isdigit())
        return digits  # Meta wants digits only, no leading +, e.g. "919876543210"

    def _matches(self, alert_type: str) -> bool:
        if not self._alert_types:
            return True
        return any(t.lower() in alert_type.lower() for t in self._alert_types)

    def send(self, alert: dict):
        if not self._enabled:
            return
        if not self._matches(alert.get("type", "")):
            return
        if alert.get("type", "").lower().startswith("unknown person"):
            return
        try:
            self._send_queue.put_nowait(alert)
        except queue.Full:
            _log.warning("Meta WhatsApp send queue full — alert dropped.")

    def _worker(self):
        while True:
            try:
                alert = self._send_queue.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self._send_alert_now(alert)
            except Exception as e:
                _log.error(f"Meta WhatsApp send error: {e}", exc_info=True)
            finally:
                self._send_queue.task_done()
                time.sleep(1)

    def _send_alert_now(self, alert: dict):
        import requests

        alert_type = alert.get("type", "")
        guard_id   = alert.get("guard_id", "—")
        zone       = alert.get("zone", "—")
        severity   = alert.get("severity", "high")
        timestamp  = alert.get("timestamp", "")

        person = guard_id if guard_id not in ("Camera", "Post", "—", "") else "System"
        zone_display = zone if zone not in ("—", "-", "") else "—"

        url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{self._phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": self._recipient,
            "type": "template",
            "template": {
                "name": self._template_name,
                "language": {"code": "en_US"},
                "components": [{
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": alert_type},
                        {"type": "text", "text": person},
                        {"type": "text", "text": zone_display},
                        {"type": "text", "text": severity.upper()},
                        {"type": "text", "text": timestamp},
                    ],
                }],
            },
        }
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

        try:
            r = requests.post(url, json=payload, headers=headers, timeout=10)
            if r.status_code == 200:
                msg_id = r.json().get("messages", [{}])[0].get("id", "")[:16]
                _log.info(f"[Meta WhatsApp ✓] Sent: {alert_type} | {person} | "
                         f"Zone {zone_display} (id={msg_id}...)")
            else:
                _log.error(f"Meta WhatsApp send failed: {r.status_code} {r.text[:300]}")
        except Exception as e:
            _log.error(f"Meta WhatsApp send failed: {type(e).__name__}: {e}")
