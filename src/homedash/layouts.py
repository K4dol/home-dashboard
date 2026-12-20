"""Eigene Reihenfolge der Karten je Benutzer und Seite (data/layouts.json).

Format: {benutzer: {seite: [kartenschlüssel, …]}}. Die Schlüssel vergibt das Frontend (meist der
Kartentitel); unbekannte Schlüssel stören nicht, das Frontend übergeht sie."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

MAX_CARDS = 60

CardKey = Annotated[str, StringConstraints(min_length=1, max_length=80)]


class LayoutBody(BaseModel):
    order: list[CardKey] = Field(max_length=MAX_CARDS)


class LayoutStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, dict[str, list[str]]]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def save(self, data: dict[str, dict[str, list[str]]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def get(self, user: str) -> dict[str, list[str]]:
        return self.load().get(user, {})

    def set(self, user: str, page: str, order: list[str] | None) -> None:
        """Reihenfolge speichern; None setzt die Seite auf die Grundordnung zurück."""
        data = self.load()
        pages = data.setdefault(user, {})
        if order is None:
            pages.pop(page, None)
        else:
            # Doppelte Schlüssel nur einmal, in der ersten Position
            pages[page] = list(dict.fromkeys(order))
        if not pages:
            data.pop(user)
        self.save(data)

    def remove(self, user: str) -> None:
        data = self.load()
        if data.pop(user, None) is not None:
            self.save(data)
