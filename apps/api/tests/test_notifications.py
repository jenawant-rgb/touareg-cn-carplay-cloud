"""Pure helpers for the phone notification channel."""

import json

from backend.main import push_endpoint_allowed
from backend.notifications import (
    application_server_key,
    generate_private_key,
    load_vapid,
    web_push_payload,
)


def test_vapid_key_generation_roundtrip():
    private_key = generate_private_key()
    vapid = load_vapid(private_key)
    public_key = application_server_key(vapid)
    assert 80 < len(public_key) < 100
    assert "+" not in public_key and "/" not in public_key and "=" not in public_key


def test_web_push_payload_is_minimal():
    payload = json.loads(
        web_push_payload(
            {
                "key": "open:123",
                "title": "车窗未关",
                "message": "停车时车窗未关",
                "lat": 37.0,
                "vin": "secret",
            }
        )
    )
    assert payload == {
        "title": "车窗未关",
        "body": "停车时车窗未关",
        "tag": "open:123",
        "url": "/",
    }
    assert "secret" not in json.dumps(payload, ensure_ascii=False)


def test_web_push_payload_has_a_generic_fallback_title():
    payload = json.loads(
        web_push_payload({"key": "open:456", "message": "停车时车窗未关"})
    )
    assert payload["title"] == "车辆提醒"


def test_push_endpoint_allowlist():
    assert push_endpoint_allowed("https://web.push.apple.com/abc")
    assert push_endpoint_allowed("https://fcm.googleapis.com/fcm/send/abc")
    assert push_endpoint_allowed("https://updates.push.services.mozilla.com/wpush/v2/abc")
    assert push_endpoint_allowed("https://wns2-par02p.notify.windows.com/w/?token=abc")
    for endpoint in (
        "http://web.push.apple.com/abc",
        "https://web.push.apple.com:444/abc",
        "https://user@web.push.apple.com/abc",
        "https://web.push.apple.com.evil.example/abc",
        "https://example.com/abc",
        "https://127.0.0.1/abc",
        "not a url",
    ):
        assert not push_endpoint_allowed(endpoint)
