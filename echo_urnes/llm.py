"""Routeur LLM : un seul point d'entrée pour tous les appels aux modèles.

- Fournisseurs compatibles OpenAI : Groq, Ollama (local), OpenRouter, ou toute autre URL.
- Fournisseur « simule » : aucun appel réseau (tests, démo de secours). Ses textes sont générés
  par des gabarits : les résultats obtenus avec lui NE SONT PAS des résultats de LLM.
- Limiteur de débit (quota gratuit), reprises avec attente progressive, cache disque,
  compteurs d'appels / tokens / latence (exigences E4, E5).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

log = logging.getLogger("echo.llm")

URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "ollama": "http://localhost:11434/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}
CLES = {"groq": "GROQ_API_KEY", "openrouter": "OPENROUTER_API_KEY", "gemini": "GEMINI_API_KEY"}


@dataclass
class ReponseLLM:
    texte: str
    modele: str
    tokens_entree: int = 0
    tokens_sortie: int = 0
    latence: float = 0.0
    depuis_cache: bool = False
    erreur: Optional[str] = None


@dataclass
class Statistiques:
    appels_reels: int = 0
    appels_cache: int = 0
    echecs: int = 0
    tokens_entree: int = 0
    tokens_sortie: int = 0
    latence_totale: float = 0.0
    par_modele: dict = field(default_factory=dict)

    def enregistrer(self, r: ReponseLLM, taille: str) -> None:
        m = self.par_modele.setdefault(taille, {"modele": r.modele, "appels": 0, "tokens_entree": 0,
                                                "tokens_sortie": 0, "latence": 0.0})
        if r.erreur:
            self.echecs += 1
            return
        if r.depuis_cache:
            self.appels_cache += 1
        else:
            self.appels_reels += 1
        self.tokens_entree += r.tokens_entree
        self.tokens_sortie += r.tokens_sortie
        self.latence_totale += r.latence
        m["appels"] += 1
        m["tokens_entree"] += r.tokens_entree
        m["tokens_sortie"] += r.tokens_sortie
        m["latence"] += r.latence

    def resume(self) -> dict:
        return {"appels_reels": self.appels_reels, "appels_cache": self.appels_cache, "echecs": self.echecs,
                "tokens_entree": self.tokens_entree, "tokens_sortie": self.tokens_sortie,
                "latence_totale_s": round(self.latence_totale, 2), "par_modele": self.par_modele}


class Limiteur:
    """Espace les requêtes pour respecter un nombre maximal de requêtes par minute."""

    def __init__(self, rpm: float):
        self.intervalle = 60.0 / rpm if rpm and rpm > 0 else 0.0
        self._verrou = asyncio.Lock()
        self._dernier = 0.0

    async def attendre(self) -> None:
        if self.intervalle <= 0:
            return
        async with self._verrou:
            attente = self._dernier + self.intervalle - time.monotonic()
            if attente > 0:
                await asyncio.sleep(attente)
            self._dernier = time.monotonic()


class RouteurLLM:
    def __init__(self, cfg_llm: dict, dossier_cache: str | Path = ".cache_llm"):
        self.cfg = cfg_llm
        self.fournisseur = cfg_llm.get("fournisseur", "simule")
        self.stats = Statistiques()
        self.temperature = float(cfg_llm.get("temperature", 0.8))
        self.max_tokens = int(cfg_llm.get("max_tokens", 350))
        self.tentatives = int(cfg_llm.get("tentatives", 3))
        self.utiliser_cache = bool(cfg_llm.get("cache", True)) and self.fournisseur != "simule"
        self.dossier_cache = Path(dossier_cache) / self.fournisseur
        self.limiteur = Limiteur(float(cfg_llm.get("requetes_par_minute", 0)) if self.fournisseur != "simule" else 0)
        self._client = None
        self._simulateur = None
        if self.fournisseur == "simule":
            from .llm_simule import SimulateurLLM

            self._simulateur = SimulateurLLM()
        else:
            self.base_url = (cfg_llm.get("base_url") or URLS.get(self.fournisseur, "")).rstrip("/")
            if not self.base_url:
                raise ValueError("llm.base_url est obligatoire pour le fournisseur « openai_compatible »")
            nom_cle = cfg_llm.get("cle_env") or CLES.get(self.fournisseur, "")   # Ollama : pas de clé
            self.cle = os.environ.get(nom_cle, "") if nom_cle else ""
            if self.fournisseur in CLES and not self.cle:
                raise RuntimeError(f"Clé API absente : définissez la variable d'environnement {nom_cle}")
            modeles = (cfg_llm.get("modeles") or {}).get(self.fournisseur) or {}
            self._modeles = {"petit": cfg_llm.get("modele_petit") or modeles.get("petit", ""),
                             "grand": cfg_llm.get("modele_grand") or modeles.get("grand", "")}
            if not all(self._modeles.values()):
                raise ValueError(f"Noms de modèles manquants pour « {self.fournisseur} » (llm.modeles.{self.fournisseur})")

    def modele(self, taille: str) -> str:
        if self.fournisseur == "simule":
            return f"simule-{taille}"
        return self._modeles["grand" if taille == "grand" else "petit"]

    # ------------------------------------------------------------------
    async def completer(self, taille: str, systeme: str, utilisateur: str, meta: Optional[dict] = None) -> ReponseLLM:
        modele = self.modele(taille)
        if self._simulateur is not None:
            r = await self._simulateur.repondre(taille, systeme, utilisateur, meta or {})
            self.stats.enregistrer(r, taille)
            return r

        cle_cache = hashlib.sha256(json.dumps([modele, systeme, utilisateur, self.temperature],
                                              ensure_ascii=False).encode()).hexdigest()
        fichier = self.dossier_cache / f"{cle_cache}.json"
        if self.utiliser_cache and fichier.exists():
            d = json.loads(fichier.read_text(encoding="utf-8"))
            r = ReponseLLM(d["texte"], modele, d.get("tokens_entree", 0), d.get("tokens_sortie", 0),
                           0.0, depuis_cache=True)
            self.stats.enregistrer(r, taille)
            return r

        r = await self._appel_http(modele, systeme, utilisateur)
        self.stats.enregistrer(r, taille)
        if self.utiliser_cache and not r.erreur:
            self.dossier_cache.mkdir(parents=True, exist_ok=True)
            fichier.write_text(json.dumps({"texte": r.texte, "tokens_entree": r.tokens_entree,
                                           "tokens_sortie": r.tokens_sortie}, ensure_ascii=False),
                               encoding="utf-8")
        return r

    async def _appel_http(self, modele: str, systeme: str, utilisateur: str) -> ReponseLLM:
        import httpx

        if self._client is None:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0))
        corps = {
            "model": modele,
            "messages": [{"role": "system", "content": systeme}, {"role": "user", "content": utilisateur}],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
        }
        entetes = {"Content-Type": "application/json"}
        if self.cle:
            entetes["Authorization"] = f"Bearer {self.cle}"
        derniere_erreur = ""
        for essai in range(self.tentatives):
            await self.limiteur.attendre()
            t0 = time.monotonic()
            try:
                rep = await self._client.post(f"{self.base_url}/chat/completions", json=corps, headers=entetes)
                if rep.status_code == 400 and "response_format" in rep.text and "response_format" in corps:
                    corps.pop("response_format")          # modèle sans mode JSON : on réessaie sans
                    continue
                if rep.status_code in (429, 500, 502, 503, 504):
                    attente = float(rep.headers.get("retry-after", 0) or 0) or 2.0 * (2 ** essai)
                    derniere_erreur = f"HTTP {rep.status_code}"
                    log.warning("LLM %s : %s, nouvel essai dans %.0f s", modele, derniere_erreur, attente)
                    await asyncio.sleep(min(attente, 60))
                    continue
                rep.raise_for_status()
                d = rep.json()
                texte = d["choices"][0]["message"]["content"] or ""
                usage = d.get("usage") or {}
                return ReponseLLM(texte, modele,
                                  int(usage.get("prompt_tokens") or (len(systeme) + len(utilisateur)) // 4),
                                  int(usage.get("completion_tokens") or len(texte) // 4),
                                  time.monotonic() - t0)
            except Exception as exc:
                derniere_erreur = f"{type(exc).__name__}: {exc}"[:300]
                log.warning("LLM %s : %s", modele, derniere_erreur)
                await asyncio.sleep(1.5 * (2 ** essai))
        return ReponseLLM("", modele, erreur=derniere_erreur or "échec")

    async def fermer(self) -> None:
        if self._client is not None:
            await self._client.aclose()


def extraire_json(texte: str) -> dict:
    """Extrait le premier objet JSON d'une réponse (tolère ```json ... ``` et du texte autour)."""
    t = texte.strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
    debut = t.find("{")
    if debut < 0:
        raise ValueError("aucun objet JSON")
    profondeur, dans_chaine, echappe = 0, False, False
    for i in range(debut, len(t)):
        c = t[i]
        if dans_chaine:
            if echappe:
                echappe = False
            elif c == "\\":
                echappe = True
            elif c == '"':
                dans_chaine = False
        elif c == '"':
            dans_chaine = True
        elif c == "{":
            profondeur += 1
        elif c == "}":
            profondeur -= 1
            if profondeur == 0:
                return json.loads(t[debut:i + 1])
    raise ValueError("objet JSON incomplet")
