"""Formats de course de la FFCO : sprint, moyenne distance, longue distance (étape 4.2)."""

from __future__ import annotations

from enum import Enum


class Format(str, Enum):
    SPRINT = "sprint"
    MD = "md"
    LD = "ld"

    @property
    def domain(self) -> str:
        """Jeu de règles : la moyenne et la longue distance partagent celles de la forêt."""
        return "sprint" if self is Format.SPRINT else "forest"
