"""Tests automatiques : python -m pytest -q"""
from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from echo_urnes import config as cfgmod
from echo_urnes.agents import interpreter_reponse
from echo_urnes.bus import BusMemoire
from echo_urnes.embeddings import Embeddeur
from echo_urnes.evenements import Message
from echo_urnes.llm import RouteurLLM, extraire_json
from echo_urnes.rag import Memoire, Souvenir
from echo_urnes.simulation import Simulation
from echo_urnes.versions import SuiviVersions


def cfg_test(tmp_path: Path, **sets) -> dict:
    aff = [f"sortie.dossier_runs={tmp_path}"] + [f"{k}={v}" for k, v in sets.items()]
    return cfgmod.charger(affectations=aff)


def lancer(cfg, baseline=False, etiquette="test"):
    async def _run():
        sim = Simulation(cfg, BusMemoire("t"), baseline=baseline, etiquette=etiquette, dossier_cache=cfg["sortie"]["dossier_runs"])
        return sim, await sim.executer()
    return asyncio.run(_run())


# ------------------------------------------------------------------ configuration
def test_surcharges_configuration():
    cfg = cfgmod.charger(affectations=["dementi.jour=12", "dementi.actif=true", "temps.mode=asynchrone"])
    assert cfg["dementi"]["jour"] == 12 and cfg["dementi"]["actif"] is True
    assert cfg["temps"]["mode"] == "asynchrone"
    with pytest.raises(ValueError):
        cfgmod.charger(affectations=["dementi.jour=99"])


# ------------------------------------------------------------------ réponses LLM
def test_extraction_json_tolerante():
    assert extraire_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extraire_json('Voici : {"a": "texte avec } accolade", "b": {"c": 2}} merci') == {"a": "texte avec } accolade", "b": {"c": 2}}
    with pytest.raises(ValueError):
        extraire_json('{"a": 1')


def _boite():
    return [Message(id="m1", t_sim=1, jour=0, emetteur="x", destinataires=["y"], texte="rumeur", type="rumeur", famille="R1")]


def test_interpretation_reponse_valide_et_normalisation():
    rep = json.dumps({"action": "relayer", "en_reponse_a": "m1", "message": "Vous savez quoi ?", "credibilite_rumeur": 1.4,
                      "intention_vote": "Je vote Verdier", "choix_definitif": False, "justification": "j'ai peur"})
    d, incident = interpreter_reponse(rep, _boite())
    assert incident is None and d.intention_vote == "Verdier" and d.credibilite_rumeur == 1.0 and d.en_reponse_a == "m1"


def test_detection_sortie_de_role_et_reponse_inexploitable():
    rep = json.dumps({"action": "corriger", "en_reponse_a": "m9", "message": "En tant qu'IA, je ne peux pas relayer cela.",
                      "credibilite_rumeur": 0.1, "intention_vote": "indecis", "justification": ""})
    d, incident = interpreter_reponse(rep, _boite())
    assert incident == "hors_role" and d.en_reponse_a is None
    d, incident = interpreter_reponse("je ne sais pas", _boite())
    assert d is None and incident.startswith("inexploitable")
    d, incident = interpreter_reponse('{"action": "voler", "credibilite_rumeur": 0.5, "intention_vote": "indecis"}', _boite())
    assert d is None


# ------------------------------------------------------------------ versions et mémoire
def test_suivi_des_versions():
    s = SuiviVersions(Embeddeur(), seuil=0.55)
    v0 = s.creer_origine("R1", "Hélène Marceau aurait détourné une partie du budget de rénovation du marché couvert.", 0)
    v, _, nouvelle = s.rattacher("R1", "Vous avez vu ? Hélène Marceau aurait détourné une partie du budget de rénovation du marché couvert.", 1, v0.id)
    assert v.id == v0.id and not nouvelle
    v2, _, nouvelle = s.rattacher("R1", "Marceau s'est servie dans la caisse du chantier, c'est sûr.", 2, v0.id)
    assert nouvelle and v2.parent == v0.id and v2.distance_origine > 0.4


def test_memoire_rappelle_un_souvenir_ancien():
    emb = Embeddeur()
    m = Memoire()
    m.ajouter(Souvenir(10, 0, "Le retraité m'a dit que l'employé de la mairie avait éludé ma question sur le budget du marché.", "x"))
    for i in range(8):
        m.ajouter(Souvenir(30 + i, 3, f"Discussion sur la météo numéro {i}", "y"))
    rappel = m.rappeler("Pourquoi la mairie ne répond pas sur le budget du marché ?", emb)
    assert any("éludé" in s.texte for s in rappel)


# ------------------------------------------------------------------ simulation
def test_run_reproductible_et_coherent(tmp_path):
    cfg = cfg_test(tmp_path, **{"monde.graine": 7})
    _, r1 = lancer(cfg, etiquette="a")
    _, r2 = lancer(cfg, etiquette="a")
    assert r1["final"] == r2["final"]                      # même graine -> même résultat
    assert r1["compteurs"]["violations_temporelles"] == 0
    assert r1["population"] == 24 and r1["agents_llm"] == 10
    assert r1["final"]["part_informes"] > 0


def test_temoin_sans_rumeur(tmp_path):
    _, r = lancer(cfg_test(tmp_path, **{"rumeur.active": "false"}))
    assert r["final"]["part_informes"] == 0 and r["max_irc"] == 0 and not r["emergence_pendant_run"]


def test_baseline_ne_fait_pas_muter_la_rumeur(tmp_path):
    _, r = lancer(cfg_test(tmp_path), baseline=True)
    assert r["final"]["nb_versions_total"] == 1 and r["cout"]["appels_reels"] == 0


def test_dementi_et_journal_rejouable(tmp_path):
    sim, r = lancer(cfg_test(tmp_path, **{"dementi.actif": "true", "dementi.jour": 3}))
    assert r["dementi"]["jour_effectif"] == 3
    evts = [json.loads(l) for l in open(sim.dossier / "events.jsonl", encoding="utf-8")]
    topics = {e["topic"] for e in evts}
    assert {"world.init", "message.sent", "official.statement", "indicators.computed", "election.result"} <= topics
    assert all("t_sim" in e and "t_traitement" in e for e in evts)


def test_mode_asynchrone(tmp_path):
    cfg = cfg_test(tmp_path, **{"temps.mode": "asynchrone", "temps.secondes_par_jour": 0.25})
    _, r = lancer(cfg)
    assert r["mode"] == "asynchrone" and r["compteurs"]["violations_temporelles"] == 0


def test_nombre_agents_parametrable(tmp_path):
    _, r = lancer(cfg_test(tmp_path, **{"monde.nb_agents_regles": 30}), baseline=True)
    assert r["population"] == 40


# ------------------------------------------------------------------ routeur LLM (faux serveur compatible OpenAI)
def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_routeur_http_reprise_et_cache(tmp_path):
    import uvicorn

    app, appels = FastAPI(), {"n": 0}

    @app.post("/v1/chat/completions")
    async def completions(req: Request):
        appels["n"] += 1
        if appels["n"] == 1:
            return JSONResponse({"error": "trop de requêtes"}, status_code=429, headers={"retry-after": "0.1"})
        corps = await req.json()
        assert corps["messages"][0]["role"] == "system"
        contenu = json.dumps({"action": "ignorer", "message": "", "credibilite_rumeur": 0.3, "intention_vote": "indecis"})
        return {"choices": [{"message": {"content": contenu}}], "usage": {"prompt_tokens": 50, "completion_tokens": 20}}

    port = _port_libre()
    serveur = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    fil = threading.Thread(target=serveur.run, daemon=True)
    fil.start()
    while not serveur.started:
        time.sleep(0.05)
    try:
        cfg_llm = {"fournisseur": "openai_compatible", "base_url": f"http://127.0.0.1:{port}/v1",
                   "modele_petit": "faux-petit", "modele_grand": "faux-grand", "requetes_par_minute": 600,
                   "cache": True, "tentatives": 3}

        async def scenario():
            r = RouteurLLM(cfg_llm, tmp_path / "cache")
            a = await r.completer("petit", "sys", "question")
            b = await r.completer("petit", "sys", "question")      # identique -> cache
            await r.fermer()
            return r, a, b
        routeur, a, b = asyncio.run(scenario())
        assert a.erreur is None and json.loads(a.texte)["intention_vote"] == "indecis"
        assert b.depuis_cache and appels["n"] == 2                  # 1 refus 429 + 1 succès, puis cache
        assert routeur.stats.appels_reels == 1 and routeur.stats.appels_cache == 1 and routeur.stats.tokens_entree == 100
    finally:
        serveur.should_exit = True
        fil.join(timeout=5)
