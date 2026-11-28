"""Locale-independent messages for the daily summary and its English text API."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SummaryValue:
    kind: str
    value: str | int | float
    english: str | None = None

    def __str__(self) -> str:
        return self.english if self.english is not None else str(self.value)


@dataclass(frozen=True, init=False)
class SummaryMessage:
    text: str
    values: dict[str, object]

    def __init__(self, text: str, **values: object):
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "values", values)

    def __str__(self) -> str:
        return self.text.format_map({
            key: " | ".join(map(str, value)) if isinstance(value, list) else value
            for key, value in self.values.items()
        })

def render_summary(sections: list[list[str | SummaryMessage]]) -> str:
    return "\n\n".join("\n".join(map(str, section)) for section in sections if section)
