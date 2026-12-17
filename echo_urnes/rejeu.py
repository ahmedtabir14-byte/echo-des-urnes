"""Rejeu d'un run enregistré : AUCUN appel LLM, aucun Kafka nécessaire.

Le journal runs/<run_id>/events.jsonl contient tous les événements, y compris les réponses brutes
des LLM. Le rejeu les renvoie à la visualisation au rythme voulu (démo de secours, exigence
« au moins un run rejouable sans LLM »).
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from .bus import BusMemoire
from .passerelle import Passerelle, servir

log = logging.getLogger("echo.rejeu")


def lire_journal(dossier: str | Path) -> list[dict]:
    chemin = Path(dossier) / "events.jsonl"
    if not chemin.exists():
        raise FileNotFoundError(f"Journal introuvable : {chemin}")
    with open(chemin, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


async def rejouer(dossier: str | Path, secondes_par_jour: float = 3.0, port: int = 8765,
                  attendre_client: float = 0.0, garder: bool = True) -> None:
    evts = lire_journal(dossier)
    run_id = evts[0]["run_id"]
    bus = BusMemoire(run_id)
    passerelle = Passerelle(bus, run_id)
    relais = asyncio.create_task(passerelle.relayer_bus())
    await asyncio.sleep(0)
    serveur, tache = await servir(passerelle.app, port=port)
    print(f"Rejeu de {run_id} : {len(evts)} événements. Visualisation : Godot ou http://127.0.0.1:{port}")
    if attendre_client:
        for _ in range(int(attendre_client * 10)):
            if passerelle.clients:
                break
            await asyncio.sleep(0.1)
    t_prec = 0.0
    for e in evts:
        dt = (e["t_sim"] - t_prec) * secondes_par_jour / 24.0
        if dt > 0:
            await asyncio.sleep(min(dt, 5.0))
        t_prec = max(t_prec, e["t_sim"])
        await bus.publier(e["topic"], e)
    print("Rejeu terminé.")
    try:
        if garder:
            print("La visualisation reste ouverte (Ctrl+C pour quitter).")
            await tache
    except asyncio.CancelledError:
        pass
    finally:
        await passerelle.fermer()
        serveur.should_exit = True
        relais.cancel()
        await asyncio.gather(tache, relais, return_exceptions=True)
