"""Accept keys from more than one place, for when you're moving between stores.

    AnyOf(Polar(ORG_ID), Offline(PUBLIC_KEY, "haiku", legacy="legacy.json"))

New buyers activate through Polar, old Lemon Squeezy buyers through the
legacy list. Each machine remembers which provider took its key.
"""

from __future__ import annotations

from .base import Grant, Provider, Rejected, Unavailable


class AnyOf(Provider):
    def __init__(self, *providers: Provider):
        if not providers:
            raise ValueError("AnyOf needs at least one provider")
        super().__init__(transport=None)
        self.providers = providers
        self.name = "anyof:" + "+".join(p.name for p in providers)

    def _split(self, activation_id: str) -> tuple[Provider, str]:
        index, _, inner = activation_id.partition(":")
        if not index.isdigit() or int(index) >= len(self.providers):
            raise Rejected("not-found", "This activation is from an older setup. Activate the key again.")
        return self.providers[int(index)], inner

    def activate(self, key: str, label: str, fingerprint: str) -> Grant:
        errors: list[Rejected] = []
        down: list[Unavailable] = []
        for index, provider in enumerate(self.providers):
            try:
                grant = provider.activate(key, label, fingerprint)
            except Rejected as err:
                errors.append(err)
                continue
            except Unavailable as err:
                down.append(err)
                continue
            grant.activation_id = f"{index}:{grant.activation_id}"
            return grant
        if down:  # the key may be valid at a provider we couldn't reach
            raise down[0]
        # Show the most useful reason: anything beats "not found here".
        best = next((e for e in errors if e.reason not in ("not-found", "malformed")), errors[0])
        raise best

    def validate(self, key: str, activation_id: str, fingerprint: str) -> Grant:
        provider, inner = self._split(activation_id)
        grant = provider.validate(key, inner, fingerprint)
        grant.activation_id = activation_id
        return grant

    def deactivate(self, key: str, activation_id: str) -> None:
        provider, inner = self._split(activation_id)
        provider.deactivate(key, inner)
