"""Campagne d'expériences : plusieurs configurations x plusieurs graines, LLM et baseline à règles.

La même graine donne le même monde (mêmes habitants, même réseau) dans toutes les configurations :
on compare donc chaque scénario à son témoin sans rumeur « à graine identique ».
Une campagne interrompue (quota épuisé...) reprend là où elle s'est arrêtée : les runs déjà
terminés (resume.json présent) sont sautés.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from .bus import creer_bus
from .config import RACINE, fusion
from .evenements import TOUS_LES_TOPICS
from .simulation import Simulation

log = logging.getLogger("echo.campagne")

CONFIGS: dict[str, dict] = {
    "temoin":               {"rumeur": {"active": False}, "dementi": {"actif": False}},
    "sans_dementi":         {"dementi": {"actif": False}},
    "precoce":              {"dementi": {"actif": True, "jour": 4, "emetteur": "commission"}},    # J-10
    "tardif":               {"dementi": {"actif": True, "jour": 13, "emetteur": "commission"}},   # J-1
    "j7_commission":        {"dementi": {"actif": True, "jour": 7, "emetteur": "commission"}},
    "j7_journaliste":       {"dementi": {"actif": True, "jour": 7, "emetteur": "journaliste"}},
    "j7_candidat":          {"dementi": {"actif": True, "jour": 7, "emetteur": "candidat"}},
    "async_j7_commission":  {"dementi": {"actif": True, "jour": 7, "emetteur": "commission"},
                             "temps": {"mode": "asynchrone"}},
}
GROUPES = {
    "essentiel": ["temoin", "sans_dementi", "precoce", "tardif"],                    # H1 + validité (B3)
    "emetteur": ["j7_commission", "j7_journaliste", "j7_candidat"],                   # H2
    "temps": ["j7_commission", "async_j7_commission"],                                # H3
    "complet": list(CONFIGS),
}


def liste_configs(choix: str) -> list[str]:
    noms: list[str] = []
    for morceau in choix.split(","):
        morceau = morceau.strip()
        for n in GROUPES.get(morceau, [morceau]):
            if n not in CONFIGS:
                raise ValueError(f"Configuration inconnue : {n}. Disponibles : {', '.join(CONFIGS)}")
            if n not in noms:
                noms.append(n)
    return noms


async def executer_campagne(cfg_base: dict, nom: str = "campagne", configs: str = "essentiel", runs: int = 5,
                            avec_llm: bool = True, avec_baseline: bool = True, premiere_graine: int = 1) -> Path:
    dossier = RACINE / cfg_base["sortie"]["dossier_runs"] / nom
    dossier.mkdir(parents=True, exist_ok=True)
    plan = []
    for cname in liste_configs(configs):
        for g in range(premiere_graine, premiere_graine + runs):
            if avec_llm:
                plan.append((cname, g, False))
            if avec_baseline:
                plan.append((cname, g, True))
    print(f"Campagne « {nom} » : {len(plan)} runs prévus -> {dossier}")
    t0 = time.monotonic()
    for i, (cname, g, baseline) in enumerate(plan, 1):
        etiquette = ("baseline_" if baseline else "llm_") + cname
        run_id = f"{etiquette}_g{g}"
        if (dossier / run_id / "resume.json").exists():
            print(f"[{i}/{len(plan)}] {run_id} : déjà fait, sauté")
            continue
        cfg = fusion(cfg_base, CONFIGS[cname])
        cfg = fusion(cfg, {"monde": {"graine": g}, "sortie": {"dossier_runs": str(Path(cfg_base["sortie"]["dossier_runs"]) / nom)}})
        if baseline and cfg["temps"]["mode"] == "asynchrone":
            cfg = fusion(cfg, {"temps": {"secondes_par_jour": min(2.0, float(cfg["temps"]["secondes_par_jour"]))}})
        sim = Simulation(cfg, None, baseline=baseline, run_id=run_id, etiquette=etiquette)
        sim.bus = await creer_bus(cfg, run_id, TOUS_LES_TOPICS)
        debut = time.monotonic()
        try:
            res = await sim.executer()
        finally:
            await sim.bus.arreter()
        f = res["final"]
        print(f"[{i}/{len(plan)}] {run_id} : convaincus {f['part_convaincus']:.0%}, versions {f['nb_versions_total']}, "
              f"Marceau {f['vote_marceau']:.0%}, appels LLM {res['cout']['appels_reels']} "
              f"({time.monotonic() - debut:.0f} s)")
    (dossier / "campagne.json").write_text(json.dumps({"configs": liste_configs(configs), "runs": runs,
                                                       "llm": avec_llm, "baseline": avec_baseline,
                                                       "fournisseur": cfg_base["llm"]["fournisseur"]},
                                                      ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Campagne terminée en {time.monotonic() - t0:.0f} s.")
    return dossier
