"""Phone notification channels for the private garage cloud.

Web Push is the only channel for now. Future channels (for example a WeChat
webhook) should dispatch from the same alert event without changing alert
detection.
"""

import base64
import json

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid01
from pywebpush import webpush

DEFAULT_TITLE = "车辆提醒"


def load_vapid(private_key):
    """Load a VAPID private key encoded as base64url raw bytes or DER."""
    return Vapid01.from_string(private_key.strip())


def application_server_key(vapid):
    """Return the base64url uncompressed P-256 public key for PushManager."""
    raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def generate_private_key():
    """Generate a VAPID private key suitable for VAPID_PRIVATE_KEY."""
    vapid = Vapid01()
    vapid.generate_keys()
    raw = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def web_push_payload(event):
    """Serialize the minimal reminder payload shown by the service worker."""
    return json.dumps(
        {
            "title": event.get("title") or DEFAULT_TITLE,
            "body": event["message"],
            "tag": event["key"],
            "url": "/",
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def send_web_push(vapid, subject, subscription, event, timeout=5):
    """Send one reminder to one browser push subscription.

    Failures raise pywebpush.WebPushException (or a network error) so the
    caller can update or remove the subscription.
    """
    return webpush(
        subscription_info=subscription,
        data=web_push_payload(event),
        vapid_private_key=vapid,
        vapid_claims={"sub": subject},
        ttl=6 * 3600,
        timeout=timeout,
    )


if __name__ == "__main__":
    generated = generate_private_key()
    print("VAPID_PRIVATE_KEY=" + generated)
    print("VAPID_PUBLIC_KEY=" + application_server_key(load_vapid(generated)))
