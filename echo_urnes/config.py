"""Chargement de la configuration (YAML) et surcharges en ligne de commande."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

RACINE = Path(__file__).resolve().parent.parent
CONFIG_DEFAUT = RACINE / "config" / "config.yaml"
AGENTS_DEFAUT = RACINE / "config" / "agents.yaml"
CORPUS_DEFAUT = RACINE / "data" / "corpus.yaml"


def fusion(base: dict, surcharge: dict) -> dict:
    """Fusion récursive : les valeurs de `surcharge` remplacent celles de `base`."""
    out = copy.deepcopy(base)
    for k, v in (surcharge or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = fusion(out[k], v)
        else:
            out[k] = v
    return out


def _convertir(valeur: str) -> Any:
    """Convertit une valeur texte de la ligne de commande (« 4 », « true », « 0.5 »...)."""
    bas = valeur.lower()
    if bas in ("true", "vrai", "oui"):
        return True
    if bas in ("false", "faux", "non"):
        return False
    for typ in (int, float):
        try:
            return typ(valeur)
        except ValueError:
            pass
    return valeur


def appliquer_set(cfg: dict, affectations: list[str]) -> dict:
    """Applique des surcharges « section.cle=valeur » (ex. dementi.jour=12)."""
    cfg = copy.deepcopy(cfg)
    for aff in affectations or []:
        if "=" not in aff:
            raise ValueError(f"Surcharge invalide « {aff} » : format attendu section.cle=valeur")
        chemin, valeur = aff.split("=", 1)
        noeud = cfg
        cles = chemin.strip().split(".")
        for cle in cles[:-1]:
            noeud = noeud.setdefault(cle, {})
        noeud[cles[-1]] = _convertir(valeur.strip())
    return cfg


def charger(chemin: str | Path | None = None, surcharges: dict | None = None,
            affectations: list[str] | None = None) -> dict:
    with open(chemin or CONFIG_DEFAUT, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg = fusion(cfg, surcharges or {})
    cfg = appliquer_set(cfg, affectations or [])
    valider(cfg)
    return cfg


def valider(cfg: dict) -> None:
    jours = cfg["monde"]["jours"]
    if cfg["temps"]["mode"] not in ("synchrone", "asynchrone"):
        raise ValueError("temps.mode doit valoir « synchrone » ou « asynchrone »")
    if cfg["dementi"]["emetteur"] not in ("commission", "journaliste", "candidat", "anonyme"):
        raise ValueError("dementi.emetteur : commission | journaliste | candidat | anonyme")
    for cle in ("jour",):
        if not 0 <= int(cfg["dementi"][cle]) < jours:
            raise ValueError(f"dementi.jour doit être entre 0 et {jours - 1}")
    if not 0 <= int(cfg["rumeur"]["jour"]) < jours:
        raise ValueError(f"rumeur.jour doit être entre 0 et {jours - 1}")
    if int(cfg["monde"]["nb_agents_regles"]) < 0:
        raise ValueError("monde.nb_agents_regles doit être positif")


def charger_yaml(chemin: str | Path) -> Any:
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)
