"""Suivi des versions de la rumeur (mutation du récit).

Chaque message qui porte la rumeur est comparé aux versions déjà connues de la même famille :
- similarité >= seuil : il est rattaché à la version la plus proche ;
- sinon : c'est une NOUVELLE version, dont le parent est la version du message auquel il réagit.
On obtient un arbre des versions (« l'arbre généalogique de la rumeur ») et, pour chaque version,
sa distance au message d'origine (0 = identique, 1 = plus rien en commun).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .embeddings import Embeddeur


@dataclass
class Version:
    id: str
    famille: str
    texte: str
    parent: Optional[str]
    jour: int
    distance_origine: float
    vecteur: object = None


class SuiviVersions:
    def __init__(self, emb: Embeddeur, seuil: float = 0.55):
        self.emb = emb
        self.seuil = seuil
        self.versions: dict[str, Version] = {}
        self._compteurs: dict[str, int] = {}
        self._origines: dict[str, object] = {}

    def creer_origine(self, famille: str, texte: str, jour: int) -> Version:
        vec = self.emb.encoder([texte])
        vid = f"{famille}-V0"
        v = Version(vid, famille, texte, None, jour, 0.0, vec)
        self.versions[vid] = v
        self._compteurs[famille] = 1
        self._origines[famille] = vec
        return v

    def rattacher(self, famille: str, texte: str, jour: int,
                  version_parent: Optional[str] = None) -> tuple[Version, float, bool]:
        """Retourne (version, similarité avec cette version, est_nouvelle)."""
        if famille not in self._origines:
            return self.creer_origine(famille, texte, jour), 1.0, True
        vec = self.emb.encoder([texte])
        candidates = [v for v in self.versions.values() if v.famille == famille]
        meilleure, sim_max = None, -1.0
        for v in candidates:
            s = float(self.emb.cosinus(vec, v.vecteur)[0, 0])
            if s > sim_max:
                meilleure, sim_max = v, s
        if meilleure is not None and sim_max >= self.seuil:
            return meilleure, sim_max, False
        n = self._compteurs[famille]
        self._compteurs[famille] = n + 1
        dist = 1.0 - float(self.emb.cosinus(vec, self._origines[famille])[0, 0])
        parent = version_parent if version_parent in self.versions else (meilleure.id if meilleure else None)
        v = Version(f"{famille}-V{n}", famille, texte, parent, jour, max(0.0, min(1.0, dist)), vec)
        self.versions[v.id] = v
        return v, sim_max, True

    def distance(self, version_id: Optional[str]) -> Optional[float]:
        v = self.versions.get(version_id or "")
        return v.distance_origine if v else None

    def arbre(self) -> list[dict]:
        return [{"id": v.id, "famille": v.famille, "texte": v.texte, "parent": v.parent, "jour": v.jour,
                 "distance_origine": round(v.distance_origine, 3)} for v in self.versions.values()]
