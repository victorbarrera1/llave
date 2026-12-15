"""A fake network for provider tests: scripted answers, recorded requests."""

from __future__ import annotations

import json
import urllib.parse


class FakeTransport:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, method, url, headers, body):
        if body and headers.get("Content-Type") == "application/json":
            parsed = json.loads(body)
        elif body:
            parsed = dict(urllib.parse.parse_qsl(body.decode()))
        else:
            parsed = None
        self.requests.append({"method": method, "url": url, "headers": headers, "body": parsed})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def last(self):
        return self.requests[-1]
