"""Représentation vectorielle des textes (embeddings) et similarité cosinus.

Deux moteurs :
- « hashing » (par défaut) : n-grammes de caractères hachés. 100 % local, aucun téléchargement,
  déterministe. Il capte la proximité de formulation (bon pour suivre la mutation d'un texte).
- « sentence-transformers » : modèle multilingue qui capte le SENS. Plus fidèle, mais demande
  d'installer sentence-transformers et de télécharger le modèle une fois.
"""
from __future__ import annotations

import logging
import unicodedata
from functools import lru_cache

import numpy as np

log = logging.getLogger("echo.embeddings")


def normaliser(texte: str) -> str:
    texte = unicodedata.normalize("NFD", texte.lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")  # retire les accents
    return " ".join(texte.replace("«", " ").replace("»", " ").split())


class Embeddeur:
    def __init__(self, backend: str = "hashing", modele: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        self.backend = backend
        self.modele_nom = modele
        self._st = None
        if backend == "sentence-transformers":
            try:
                from sentence_transformers import SentenceTransformer

                self._st = SentenceTransformer(modele)
            except Exception as exc:
                log.warning("sentence-transformers indisponible (%s) : moteur « hashing » utilisé.", exc)
                self.backend = "hashing"
        if self.backend == "hashing":
            from sklearn.feature_extraction.text import HashingVectorizer

            self._hv_car = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=2**18,
                                             alternate_sign=False, norm="l2", preprocessor=normaliser)
            self._hv_mot = HashingVectorizer(analyzer="word", ngram_range=(1, 2), n_features=2**18,
                                             alternate_sign=False, norm="l2", preprocessor=normaliser)

    def encoder(self, textes: list[str]) -> np.ndarray:
        """Retourne une matrice (n, d) de vecteurs normés (pour le moteur hashing : matrice creuse)."""
        if self._st is not None:
            return np.asarray(self._st.encode(textes, normalize_embeddings=True))
        from scipy.sparse import hstack
        from sklearn.preprocessing import normalize

        m = hstack([self._hv_car.transform(textes), 0.7 * self._hv_mot.transform(textes)]).tocsr()
        return normalize(m)

    @staticmethod
    def cosinus(a, b) -> np.ndarray:
        s = a @ b.T
        if hasattr(s, "toarray"):
            s = s.toarray()
        return np.asarray(s, dtype=float)

    def similarite(self, t1: str, t2: str) -> float:
        e = self.encoder([t1, t2])
        return float(self.cosinus(e[0:1], e[1:2])[0, 0])


@lru_cache(maxsize=4)
def obtenir(backend: str, modele: str) -> Embeddeur:
    return Embeddeur(backend, modele)
