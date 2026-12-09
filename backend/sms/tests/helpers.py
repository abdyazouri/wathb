"""HotSMS is never called in tests: requests.request is replaced by FakeHotSMS, which answers by path and records
every call."""
import json

TOKEN = "test-hotsms-token-0123456789"
DLR_KEY = "test-dlr-key-0123456789abcdef0123456789"
ON = {"SMS_SENDING_ENABLED": True, "HOTSMS_API_TOKEN": TOKEN, "HOTSMS_SENDER": "Wathb", "HOTSMS_DLR_KEY": DLR_KEY,
      "PUBLIC_BASE_URL": "https://wathb.example.org"}


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def ok(data):
    return FakeResponse(200, {"status": True, "code": 1001, "message": "ok", "data": data})


def sent(request_id="a1b2c3d4e5f60718", **extra):
    response = {"request_id": request_id, "sms_refs": ["r1"], "total_cost": 1, "networks_report": {},
                "filter_flag": False, "filtered": 0, **extra}
    return ok({"provider": "queue_sms", "provider_response": response})


class FakeHotSMS:
    """Pass as side_effect of requests.request. answers: {"METHOD /path": response or exception or callable}."""

    def __init__(self, answers=None):
        self.answers = answers or {}
        self.calls = []

    def __call__(self, method, url, json=None, params=None, headers=None, timeout=None):
        path = url.split("/api/rest/v2", 1)[1]
        self.calls.append({"method": method, "path": path, "json": json, "params": params, "headers": headers,
                           "timeout": timeout})
        answer = self.answers.get(f"{method} {path}")
        if answer is None:
            raise AssertionError(f"unexpected HotSMS call {method} {path}")
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def paths(self):
        return [f"{c['method']} {c['path']}" for c in self.calls]
