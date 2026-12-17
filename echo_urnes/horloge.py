"""Horloge simulée : de J-14 (t_sim = 0 h) à J (t_sim = 14 x 24 h).

- Mode synchrone  : c'est la boucle de simulation qui fixe l'heure (tous les agents au même pas).
- Mode asynchrone : l'heure simulée avance avec le temps réel (secondes_par_jour), chaque agent
  vit à son rythme ; un agent dont le LLM est lent « voit » le monde avancer pendant qu'il réfléchit.
"""
from __future__ import annotations

import time

MOMENTS = [(6, "nuit"), (12, "matin"), (14, "midi"), (19, "après-midi"), (24, "soir")]


class Horloge:
    def __init__(self, jours: int, mode: str = "synchrone", secondes_par_jour: float = 8.0):
        self.jours = jours
        self.mode = mode
        self.secondes_par_jour = float(secondes_par_jour)
        self._t0 = time.monotonic()
        self._t_sim_fixe = 0.0
        self._pause_debut: float | None = None
        self._pause_totale = 0.0

    # --- temps réel -------------------------------------------------------
    def reel(self) -> float:
        """Secondes réelles écoulées depuis le début du run."""
        return time.monotonic() - self._t0

    # --- temps simulé -----------------------------------------------------
    @property
    def fin(self) -> float:
        return self.jours * 24.0

    def maintenant(self) -> float:
        if self.mode == "synchrone":
            return self._t_sim_fixe
        ecoule = self.reel() - self._pause_totale
        if self._pause_debut is not None:
            ecoule -= time.monotonic() - self._pause_debut
        return min(self.fin, ecoule * 24.0 / self.secondes_par_jour)

    def regler(self, t_sim: float) -> None:
        """Mode synchrone : la boucle fixe l'heure simulée."""
        self._t_sim_fixe = float(t_sim)

    def demarrer_async(self) -> None:
        self._t0 = time.monotonic()

    def heures_en_secondes(self, heures: float) -> float:
        return heures * self.secondes_par_jour / 24.0

    def termine(self) -> bool:
        return self.maintenant() >= self.fin


def jour_de(t_sim: float) -> int:
    return int(t_sim // 24)


def libelle(t_sim: float, jours: int = 14) -> str:
    """Ex. « J-12 · 09h » ; le jour du scrutin s'affiche « J »."""
    j = jour_de(t_sim)
    h = int(t_sim % 24)
    reste = jours - j
    return f"J-{reste} · {h:02d}h" if reste > 0 else f"J · {h:02d}h"


def moment(t_sim: float) -> str:
    h = t_sim % 24
    for borne, nom in MOMENTS:
        if h < borne:
            return nom
    return "soir"
