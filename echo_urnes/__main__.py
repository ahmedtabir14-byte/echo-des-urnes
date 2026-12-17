"""Point d'entrée : python -m echo_urnes <commande> [options]

  run        un run (option --live pour la visualisation Godot en direct)
  rejouer    rejouer un run enregistré, sans LLM
  campagne   lancer une campagne d'expériences (configurations x graines)
  analyser   produire tableaux, figures et tests d'hypothèses à partir d'une campagne
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from . import config as cfgmod
from .bus import creer_bus
from .evenements import TOUS_LES_TOPICS


def _options_communes(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", help="fichier de configuration (défaut : config/config.yaml)")
    p.add_argument("--set", action="append", default=[], metavar="section.cle=valeur",
                   help="surcharge, ex. --set dementi.actif=true --set dementi.jour=4")
    p.add_argument("--fournisseur", help="simule | groq | ollama | openrouter | openai_compatible")
    p.add_argument("--kafka", action="store_true", help="publier les événements sur Kafka")
    p.add_argument("--agents-regles", type=int, help="nombre d'électeurs passifs (agents à règles)")


def _charger(args) -> dict:
    aff = list(args.set)
    if args.fournisseur:
        aff.append(f"llm.fournisseur={args.fournisseur}")
    if args.kafka:
        aff.append("sortie.kafka=true")
    if getattr(args, "agents_regles", None) is not None:
        aff.append(f"monde.nb_agents_regles={args.agents_regles}")
    if getattr(args, "mode", None):
        aff.append(f"temps.mode={args.mode}")
    if getattr(args, "graine", None) is not None:
        aff.append(f"monde.graine={args.graine}")
    if getattr(args, "dementi", None):
        jour, _, emetteur = args.dementi.partition(":")
        aff += ["dementi.actif=true", f"dementi.jour={jour}"]
        if emetteur:
            aff.append(f"dementi.emetteur={emetteur}")
    if getattr(args, "sans_rumeur", False):
        aff.append("rumeur.active=false")
    return cfgmod.charger(args.config, affectations=aff)


async def commande_run(args) -> None:
    from .passerelle import Passerelle, servir
    from .simulation import Simulation

    cfg = _charger(args)
    pause = args.pause if args.live and cfg["temps"]["mode"] == "synchrone" else 0.0
    sim = Simulation(cfg, None, baseline=args.baseline, etiquette=args.etiquette, pause_live=pause)
    sim.bus = await creer_bus(cfg, sim.run_id, TOUS_LES_TOPICS)
    print(f"Run {sim.run_id} | bus : {sim.bus.nom} | mode : {cfg['temps']['mode']} | "
          f"{'baseline à règles' if args.baseline else 'LLM : ' + cfg['llm']['fournisseur']} | "
          f"{len(sim.agents)} habitants")
    serveur = relais = tache = passerelle = None
    if args.live:
        passerelle = Passerelle(sim.bus, sim.run_id)
        relais = asyncio.create_task(passerelle.relayer_bus())
        serveur, tache = await servir(passerelle.app, port=args.port)
        print(f"Visualisation : lancez Godot (dossier godot/) ou ouvrez http://127.0.0.1:{args.port}")
        if args.attendre:
            print(f"En attente d'un client ({args.attendre:.0f} s max)...")
            for _ in range(int(args.attendre * 10)):
                if passerelle.clients:
                    break
                await asyncio.sleep(0.1)
        await asyncio.sleep(0.3)
    try:
        res = await sim.executer()
    finally:
        if not args.live:
            await sim.bus.arreter()
    f = res["final"]
    print(json.dumps({"run": res["run_id"], "convaincus_final": f["part_convaincus"], "max_convaincus": res["max_part_convaincus"],
                      "versions": f["nb_versions_total"], "irc_max": res["max_irc"], "emergence": res["emergence_pendant_run"],
                      "scrutin": res["scrutin"], "appels_llm": res["cout"]["appels_reels"], "tokens":
                      res["cout"]["tokens_entree"] + res["cout"]["tokens_sortie"], "incidents": {
                          k: res["compteurs"][k] for k in ("hors_role", "inexploitable", "sans_reponse", "corrections_spontanees",
                                                           "violations_temporelles")}}, ensure_ascii=False, indent=2))
    print(f"Fichiers : {sim.dossier}")
    if args.live:
        try:
            if not args.quitter:
                print("Run terminé. La visualisation reste ouverte (Ctrl+C pour quitter).")
                await tache
        except asyncio.CancelledError:
            pass
        finally:
            await passerelle.fermer()
            serveur.should_exit = True
            relais.cancel()
            await asyncio.gather(tache, relais, return_exceptions=True)
            await sim.bus.arreter()


async def commande_campagne(args) -> None:
    from .campagne import executer_campagne

    cfg = _charger(args)
    await executer_campagne(cfg, nom=args.nom, configs=args.configs, runs=args.runs,
                            avec_llm=not args.sans_llm, avec_baseline=not args.sans_baseline,
                            premiere_graine=args.premiere_graine)


def main(argv=None) -> None:
    for flux in (sys.stdout, sys.stderr):          # consoles Windows : éviter les erreurs d'encodage
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s : %(message)s")
    for bruyant in ("aiokafka", "httpx", "uvicorn", "uvicorn.error"):
        logging.getLogger(bruyant).setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="python -m echo_urnes", description="Écho des urnes : simulation multi-agents LLM")
    sp = p.add_subparsers(dest="cmd", required=True)

    r = sp.add_parser("run", help="lancer un run")
    _options_communes(r)
    r.add_argument("--baseline", action="store_true", help="tous les habitants à règles (aucun LLM)")
    r.add_argument("--mode", choices=["synchrone", "asynchrone"])
    r.add_argument("--graine", type=int)
    r.add_argument("--dementi", metavar="JOUR[:EMETTEUR]", help="ex. 4:commission (jour 0 = J-14)")
    r.add_argument("--sans-rumeur", action="store_true", help="scénario témoin")
    r.add_argument("--etiquette", default="run")
    r.add_argument("--live", action="store_true", help="visualisation en direct (Godot / navigateur)")
    r.add_argument("--port", type=int, default=8765)
    r.add_argument("--pause", type=float, default=2.5, help="live synchrone : secondes entre deux jours simulés")
    r.add_argument("--attendre", type=float, default=0.0, help="live : attendre un client avant de démarrer (s)")
    r.add_argument("--quitter", action="store_true", help="live : fermer la visualisation dès la fin du run")

    j = sp.add_parser("rejouer", help="rejouer un run enregistré sans LLM")
    j.add_argument("dossier", help="ex. runs/20261216-140000_run_g42")
    j.add_argument("--secondes-par-jour", type=float, default=3.0)
    j.add_argument("--port", type=int, default=8765)
    j.add_argument("--attendre", type=float, default=30.0, help="attendre un client avant de démarrer (s)")

    c = sp.add_parser("campagne", help="campagne d'expériences")
    _options_communes(c)
    c.add_argument("--nom", default="campagne")
    c.add_argument("--configs", default="essentiel", help="essentiel | emetteur | temps | complet | liste de configs")
    c.add_argument("--runs", type=int, default=5)
    c.add_argument("--premiere-graine", type=int, default=1)
    c.add_argument("--sans-llm", action="store_true", help="seulement la baseline")
    c.add_argument("--sans-baseline", action="store_true")

    a = sp.add_parser("analyser", help="analyser une campagne")
    a.add_argument("dossier", nargs="?", default="runs/campagne")

    args = p.parse_args(argv)
    try:
        if args.cmd == "run":
            asyncio.run(commande_run(args))
        elif args.cmd == "rejouer":
            from .rejeu import rejouer

            asyncio.run(rejouer(args.dossier, args.secondes_par_jour, args.port, args.attendre))
        elif args.cmd == "campagne":
            asyncio.run(commande_campagne(args))
        elif args.cmd == "analyser":
            from .analyse import analyser

            print(f"Résultats : {analyser(args.dossier)}")
    except KeyboardInterrupt:
        print("\nArrêt demandé.")
    except (RuntimeError, ValueError, FileNotFoundError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
