"""RAG : base de connaissances du monde + mémoire propre de chaque agent.

Le corpus (une quinzaine de documents) tient en mémoire : une base vectorielle externe
(ChromaDB, Qdrant) n'apporterait rien à cette échelle. La recherche est un produit scalaire
entre vecteurs normés. Chaque recherche est tracée (documents retrouvés + score), ce qui permet
d'évaluer après coup la qualité de la récupération.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .embeddings import Embeddeur


@dataclass
class Document:
    id: str
    type: str
    source: str
    titre: str
    texte: str


class BaseConnaissances:
    def __init__(self, documents: list[dict], embeddeur: Embeddeur):
        self.docs = [Document(**{k: str(d[k]).strip() for k in ("id", "type", "source", "titre", "texte")})
                     for d in documents]
        self.emb = embeddeur
        self._matrice = embeddeur.encoder([f"{d.titre}. {d.texte}" for d in self.docs])

    def rechercher(self, requete: str, k: int = 3, seuil: float = 0.05) -> list[tuple[Document, float]]:
        if not requete.strip():
            return []
        q = self.emb.encoder([requete])
        scores = self.emb.cosinus(q, self._matrice)[0]
        ordre = np.argsort(-scores)[:k]
        return [(self.docs[i], float(scores[i])) for i in ordre if scores[i] >= seuil]

    def ajouter(self, doc: dict) -> None:
        """Ajoute un document en cours de run (ex. un communiqué officiel publié)."""
        from scipy.sparse import issparse, vstack

        d = Document(**{k: str(doc[k]).strip() for k in ("id", "type", "source", "titre", "texte")})
        self.docs.append(d)
        v = self.emb.encoder([f"{d.titre}. {d.texte}"])
        if issparse(self._matrice):
            self._matrice = vstack([self._matrice, v]).tocsr()
        else:
            self._matrice = np.vstack([self._matrice, v])


@dataclass
class Souvenir:
    t_sim: float
    jour: int
    texte: str
    source: str          # qui le lui a dit, ou « moi »
    message_id: str | None = None


@dataclass
class Memoire:
    """Mémoire propre d'un agent : tout ce qu'il a lu, dit et pensé, conservé sur tout le run.

    Rappel = les souvenirs les plus récents + les plus proches de la situation actuelle,
    même s'ils datent de plusieurs jours (exigence A1).
    """
    souvenirs: list[Souvenir] = field(default_factory=list)

    def ajouter(self, s: Souvenir) -> None:
        self.souvenirs.append(s)

    def rappeler(self, requete: str, emb: Embeddeur, n_recents: int = 4, n_pertinents: int = 2) -> list[Souvenir]:
        if not self.souvenirs:
            return []
        recents = self.souvenirs[-n_recents:]
        anciens = self.souvenirs[:-n_recents]
        choisis: list[Souvenir] = []
        if anciens and requete.strip():
            m = emb.encoder([s.texte for s in anciens])
            scores = emb.cosinus(emb.encoder([requete]), m)[0]
            for i in np.argsort(-scores)[:n_pertinents]:
                if scores[i] > 0.15:
                    choisis.append(anciens[i])
        choisis.sort(key=lambda s: s.t_sim)
        return choisis + list(recents)
