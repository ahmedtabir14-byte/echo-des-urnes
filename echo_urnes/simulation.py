"""Moteur de simulation : horloge, scénario, décisions des agents, messages, indicateurs, journal.

Tout ce qui se passe est publié sur le bus (Kafka ou mémoire) ET écrit dans runs/<run_id>/events.jsonl.
Ce journal contient aussi les réponses brutes des LLM : un run peut être rejoué sans aucun appel.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import evenements as ev
from .agents import CONTRE, PORTEURS, Agent, Decision, decider_regles, interpreter_reponse, \
    prompt_systeme, prompt_utilisateur
from .config import AGENTS_DEFAUT, CORPUS_DEFAUT, RACINE, charger_yaml
from .embeddings import obtenir as obtenir_embeddeur
from .evenements import Message
from .horloge import Horloge, jour_de, libelle
from .indicateurs import calculer
from .llm import RouteurLLM
from .monde import construire_population, description
from .rag import BaseConnaissances, Souvenir
from .versions import SuiviVersions

log = logging.getLogger("echo.sim")

NOMS_SPECIAUX = {"commission": "Commission électorale", "candidat": "Hélène Marceau (communiqué)",
                 "anonyme": "Numéro inconnu", "debat": "Compte rendu du débat public (Le Courrier)"}
TYPES_SPECIAUX = {"commission": "commission", "candidat": "candidat", "anonyme": "anonyme", "debat": "journaliste"}
DEMENTIS = {
    "commission": ("Communiqué de la commission électorale : après vérification auprès du comité de suivi, "
                   "aucune dépense injustifiée n'a été constatée sur le chantier du marché. L'accusation "
                   "visant Hélène Marceau est sans fondement."),
    "journaliste": ("Le Courrier d'Aurevan a vérifié : les paiements du chantier sont signés par les services "
                    "techniques, pas par Hélène Marceau, et l'audit ne relève aucun détournement."),
    "candidat": ("Hélène Marceau dément formellement : « Je n'ai jamais signé un seul paiement du chantier. "
                 "Ces accusations sont fausses. »"),
    "anonyme": "Message transféré : il paraît que l'histoire sur Marceau et le budget du marché est fausse.",
}
TEXTE_DEBAT = ("Au débat public, Hélène Marceau a présenté l'audit du chantier : dépassement de 8 % lié au prix "
               "de l'acier, aucune dépense injustifiée selon le comité. Tomas Verdier a demandé plus de transparence.")
PORTEE = {"commission": 0.7, "journaliste": 0.6, "candidat": 0.6, "debat": 0.5}
DECALAGE_CAMPAGNE = {"lina": 0, "paul": 1, "sami": 2}


def _graine(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


class Simulation:
    def __init__(self, cfg: dict, bus, baseline: bool = False, run_id: Optional[str] = None,
                 etiquette: str = "run", pause_live: float = 0.0, dossier_cache: str | Path | None = None):
        ev.reinitialiser_ids()
        self.cfg = cfg
        self.bus = bus
        self.baseline = baseline
        self.etiquette = etiquette
        self.pause_live = pause_live
        self.jours = int(cfg["monde"]["jours"])
        self.graine = int(cfg["monde"]["graine"])
        horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.run_id = run_id or f"{horodatage}_{etiquette}_g{self.graine}"
        self.dossier = Path(cfg["sortie"]["dossier_runs"])
        if not self.dossier.is_absolute():
            self.dossier = RACINE / self.dossier
        self.dossier = self.dossier / self.run_id
        self.dossier.mkdir(parents=True, exist_ok=True)
        self._journal = open(self.dossier / "events.jsonl", "w", encoding="utf-8")

        defs = charger_yaml(AGENTS_DEFAUT)
        self.candidats = defs["candidats"]
        self.agents: dict[str, Agent] = construire_population(cfg, defs, baseline=baseline)
        self.emb = obtenir_embeddeur(cfg["embeddings"]["backend"], cfg["embeddings"]["modele"])
        self.base = BaseConnaissances(charger_yaml(CORPUS_DEFAUT), self.emb)
        self.suivi = SuiviVersions(self.emb, float(cfg["embeddings"]["seuil_version"]))
        self.routeur = None if baseline else RouteurLLM(cfg["llm"], dossier_cache or (RACINE / ".cache_llm"))
        self.horloge = Horloge(self.jours, cfg["temps"]["mode"], cfg["temps"]["secondes_par_jour"])
        self.rng = random.Random(_graine(self.graine, "scenario"))

        self.messages: dict[str, Message] = {}
        self.noms = {a.id: f"{a.nom} ({a.role})" for a in self.agents.values()} | NOMS_SPECIAUX
        self.types_emetteurs = {a.id: a.emetteur_type for a in self.agents.values()} | TYPES_SPECIAUX
        self.communiques_connus: dict[str, list[str]] = {a: [] for a in self.agents}
        self.compteurs = {"decisions_llm": 0, "decisions_regles": 0, "hors_role": 0, "inexploitable": 0,
                          "sans_reponse": 0, "corrections_spontanees": 0, "violations_temporelles": 0,
                          "messages": 0, "revirements_bloques": 0, "retard_total_h": 0.0, "retard_n": 0,
                          "refus_relais": 0, "decisions_llm_avec_rumeur": 0}
        self.dementi_emis = False
        self.jour_dementi: Optional[int] = None
        self.choix_arretes_au_dementi: Optional[float] = None
        self.historique: list[dict] = []
        self._a_livrer: list[tuple[str, Message]] = []
        self._injections: asyncio.Queue = asyncio.Queue()
        self._campagne_faite: set[tuple[str, int]] = set()
        self._planning = self._planifier()
        self._t_debut = time.monotonic()
        self.resultat: dict = {}

    # ------------------------------------------------------------------
    #  Publication et journal
    # ------------------------------------------------------------------
    async def publier(self, topic: str, donnees: dict, t_sim: Optional[float] = None) -> dict:
        t = self.horloge.maintenant() if t_sim is None else t_sim
        evt = ev.Evenement(id=ev.nouvel_id("e"), topic=topic, run_id=self.run_id, t_sim=round(t, 3),
                           jour=min(jour_de(t), self.jours), t_traitement=round(time.monotonic() - self._t_debut, 3),
                           donnees=donnees).model_dump()
        self._journal.write(json.dumps(evt, ensure_ascii=False) + "\n")
        await self.bus.publier(topic, evt)
        return evt

    # ------------------------------------------------------------------
    #  Scénario : rumeur, seconde rumeur, démenti (moments contrôlés)
    # ------------------------------------------------------------------
    def _planifier(self) -> list[tuple[float, str, dict]]:
        p = []
        r = self.cfg["rumeur"]
        if r.get("active", True):
            p.append((int(r["jour"]) * 24 + 7, "rumeur", {"famille": "R1", "texte": r["texte"]}))
            if r.get("seconde_rumeur"):
                p.append((int(r["jour_seconde"]) * 24 + 7, "rumeur", {"famille": "R2", "texte": r["texte_seconde"]}))
        d = self.cfg["dementi"]
        if d.get("actif"):
            p.append((int(d["jour"]) * 24 + 9, "dementi", {"emetteur": d["emetteur"]}))
        return sorted(p, key=lambda x: x[0])

    def _habitants(self) -> list[str]:
        return sorted(a.id for a in self.agents.values() if not a.campagne)

    async def _appliquer_evenement(self, nature: str, params: dict, t: float, immediat: bool) -> None:
        if nature == "rumeur":
            famille = params["famille"]
            if famille in {v.famille for v in self.suivi.versions.values()}:
                return
            cibles = self.rng.sample(self._habitants(), k=min(int(self.cfg["rumeur"]["graines"]), len(self._habitants())))
            v0 = self.suivi.creer_origine(famille, params["texte"], jour_de(t))
            m = Message(id=ev.nouvel_id("m"), t_sim=t, jour=jour_de(t), emetteur="anonyme", destinataires=cibles,
                        texte=params["texte"], type="rumeur", famille=famille, version=v0.id, croyance_emetteur=0.8)
            await self.publier(ev.T_VERSION, {"message_id": m.id, "version": v0.id, "famille": famille,
                                              "nouvelle": True, "parent": None, "texte": v0.texte,
                                              "distance_origine": 0.0, "similarite": 1.0}, t)
            await self._envoyer(m, immediat=True)
        elif nature == "dementi":
            emetteur = params.get("emetteur", "commission")
            texte = DEMENTIS[emetteur]
            src = {"journaliste": "lina"}.get(emetteur, emetteur)
            if emetteur == "anonyme":
                cibles = self.rng.sample(sorted(self.agents), k=3)
            else:
                cibles = [a for a in sorted(self.agents) if a != src and self.rng.random() < PORTEE[emetteur]]
            m = Message(id=ev.nouvel_id("m"), t_sim=t, jour=jour_de(t), emetteur=src, destinataires=cibles,
                        texte=texte, type="dementi", famille="R1", croyance_emetteur=0.0)
            if not self.dementi_emis:
                self.dementi_emis = True
                self.jour_dementi = jour_de(t)
                self.choix_arretes_au_dementi = round(
                    sum(a.choix_definitif for a in self.agents.values()) / len(self.agents), 3)
            self.base.ajouter({"id": f"dementi_{m.id}", "type": "communique", "source": self.noms.get(src, src),
                               "titre": "Démenti publié pendant la campagne", "texte": texte})
            await self.publier(ev.T_COMMUNIQUE, {"emetteur": emetteur, "texte": texte, "message_id": m.id,
                                                 "portee": len(cibles), "part_choix_arretes": self.choix_arretes_au_dementi}, t)
            await self._envoyer(m, immediat=True)
        elif nature == "debat":
            cibles = [a for a in sorted(self.agents) if self.rng.random() < PORTEE["debat"]]
            m = Message(id=ev.nouvel_id("m"), t_sim=t, jour=jour_de(t), emetteur="debat", destinataires=cibles,
                        texte=TEXTE_DEBAT, type="debat", famille="R1", croyance_emetteur=0.1)
            await self.publier(ev.T_COMMUNIQUE, {"emetteur": "debat", "texte": TEXTE_DEBAT, "message_id": m.id,
                                                 "portee": len(cibles)}, t)
            await self._envoyer(m, immediat=True)

    async def _traiter_injections(self, t: float, immediat: bool) -> None:
        while not self._injections.empty():
            cmd = self._injections.get_nowait()
            nature = cmd.get("commande")
            if nature == "dementi":
                await self._appliquer_evenement("dementi", {"emetteur": cmd.get("emetteur", "commission")}, t, immediat)
            elif nature == "seconde_rumeur":
                await self._appliquer_evenement("rumeur", {"famille": "R2", "texte": self.cfg["rumeur"]["texte_seconde"]}, t, immediat)
            elif nature == "rumeur":
                await self._appliquer_evenement("rumeur", {"famille": "R1", "texte": self.cfg["rumeur"]["texte"]}, t, immediat)
            elif nature == "debat":
                await self._appliquer_evenement("debat", {}, t, immediat)
            else:
                continue
            await self.publier(ev.T_INJECTION, {**cmd, "statut": "appliquee"}, t)

    async def _ecouter_commandes(self) -> None:
        """Commandes envoyées en direct depuis Godot (via la passerelle) sur le topic event.injected."""
        async for evt in self.bus.ecouter([ev.T_INJECTION]):
            d = evt.get("donnees", {})
            if d.get("statut") == "demande":
                await self._injections.put(d)

    # ------------------------------------------------------------------
    #  Messages
    # ------------------------------------------------------------------
    async def _envoyer(self, m: Message, immediat: bool) -> None:
        self.messages[m.id] = m
        self.compteurs["messages"] += 1
        await self.publier(ev.T_MESSAGE, m.model_dump(), m.t_sim)
        for dest in m.destinataires:
            if dest not in self.agents:
                continue
            if immediat or self.horloge.mode == "asynchrone":
                self.agents[dest].boite.append(m)
            else:
                self._a_livrer.append((dest, m))

    def _destinataires(self, a: Agent, rng: random.Random) -> list[str]:
        if a.emetteur_type == "journaliste":               # le journal local touche toute la ville
            return [x for x in sorted(self.agents) if x != a.id and rng.random() < 0.6]
        dest = list(a.voisins)
        if a.campagne:                                      # tractage : quelques habitants en plus
            autres = [x for x in sorted(self.agents) if x != a.id and x not in dest]
            dest += rng.sample(autres, k=min(3, len(autres)))
        return dest

    # ------------------------------------------------------------------
    #  Décision d'un agent
    # ------------------------------------------------------------------
    def _campagne_due(self, a: Agent, jour: int) -> bool:
        return a.campagne and jour % 3 == DECALAGE_CAMPAGNE.get(a.id, 0) and (a.id, jour) not in self._campagne_faite

    async def _decider(self, a: Agent, boite: list[Message], t: float) -> Decision:
        jour = jour_de(t)
        rng = random.Random(_graine(self.graine, a.id, a.nb_decisions, self.etiquette))
        campagne_due = self._campagne_due(a, jour)
        if a.type == "regles":
            self.compteurs["decisions_regles"] += 1
            return decider_regles(a, boite, self.types_emetteurs, self.jours - jour, rng, campagne_due)

        self.compteurs["decisions_llm"] += 1
        requete = " ".join(m.texte for m in boite) or f"{a.role} élection marché couvert bus"
        docs = self.base.rechercher(requete, k=2)
        souvenirs = a.memoire.rappeler(requete, self.emb)
        systeme = prompt_systeme(a, self.candidats, self.jours)
        utilisateur = prompt_utilisateur(a, jour, self.jours, boite, self.noms, docs, souvenirs,
                                         self.communiques_connus[a.id][-3:])
        meta = {"agent": a.profil(), "croyance": dict(a.croyance), "intention": a.intention,
                "connait_dementi": a.connait_dementi, "campagne": campagne_due, "jour": jour,
                "jours_restants": self.jours - jour,
                "inbox": [{"id": m.id, "texte": m.texte, "type": m.type, "famille": m.famille,
                           "emetteur": m.emetteur, "emetteur_type": self.types_emetteurs.get(m.emetteur, "habitant"),
                           "croyance_emetteur": m.croyance_emetteur} for m in boite]}
        modele = a.modele or "petit"
        brut, incident, dec_llm, tokens, latence = "", None, None, 0, 0.0
        for essai in range(2):
            u = utilisateur if essai == 0 else utilisateur + "\nATTENTION : ta réponse précédente n'était pas un JSON valide. Réponds uniquement par l'objet JSON demandé."
            rep = await self.routeur.completer(modele, systeme, u, meta)
            tokens += rep.tokens_entree + rep.tokens_sortie
            latence += rep.latence
            if rep.erreur:
                incident = "sans_reponse"
                brut = rep.erreur
                break
            brut = rep.texte
            dec_llm, incident = interpreter_reponse(rep.texte, boite)
            if dec_llm is not None:
                break
        d: Decision
        if dec_llm is None:
            # Dérive : pas de réponse ou réponse inexploitable -> l'agent se comporte selon les règles
            nature = "sans_reponse" if incident == "sans_reponse" else "inexploitable"
            self.compteurs[nature] += 1
            await self.publier(ev.T_DEAD, {"agent": a.id, "nature": nature, "reponse_brute": brut[:1500]}, t)
            d = decider_regles(a, boite, self.types_emetteurs, self.jours - jour, rng, campagne_due)
            d.source, d.incident = "repli", nature
        else:
            croy = dict(a.croyance)
            familles_vues = {m.famille for m in boite if m.famille} | set(croy)
            if "R1" in familles_vues:
                croy["R1"] = dec_llm.credibilite_rumeur
            if "R2" in familles_vues and dec_llm.credibilite_rumeur2 is not None:
                croy["R2"] = dec_llm.credibilite_rumeur2
            d = Decision(action=dec_llm.action, message=dec_llm.message.strip(), en_reponse_a=dec_llm.en_reponse_a,
                         croyance=croy, intention=dec_llm.intention_vote, definitif=dec_llm.choix_definitif,
                         justification=dec_llm.justification, source="llm", incident=incident)
            if incident == "hors_role":
                # sortie de rôle : tracée, comptée ; le message n'est pas diffusé, le run continue
                self.compteurs["hors_role"] += 1
                await self.publier(ev.T_DEAD, {"agent": a.id, "nature": "hors_role", "reponse_brute": brut[:1500]}, t)
                d.action, d.message = "ignorer", ""
        d.brut, d.tokens, d.latence, d.modele = brut, tokens, latence, self.routeur.modele(modele)
        d.docs = [f"{doc.titre} ({s:.2f})" for doc, s in docs]
        d.souvenirs = [f"J-{self.jours - s.jour} : {s.texte}" for s in souvenirs]
        return d

    # ------------------------------------------------------------------
    #  Application d'une décision
    # ------------------------------------------------------------------
    async def _appliquer(self, a: Agent, d: Decision, boite: list[Message], t_debut: float, t_fin: float) -> None:
        jour = jour_de(t_debut)
        connaissait_dementi = a.connait_dementi
        # 1. cohérence temporelle : aucun message « du futur » ne doit avoir été utilisé
        for m in boite:
            if m.t_sim > t_debut + 1e-6:
                self.compteurs["violations_temporelles"] += 1
            self.compteurs["retard_total_h"] += max(0.0, t_debut - m.t_sim)
            self.compteurs["retard_n"] += 1
        # 2. mémoire + connaissance de la rumeur
        for m in boite:
            qui = self.noms.get(m.emetteur, m.emetteur).split(" (")[0]
            a.memoire.ajouter(Souvenir(m.t_sim, m.jour, f"{qui} a écrit : « {m.texte} »", m.emetteur, m.id))
            if m.famille and m.type in PORTEURS:
                a.version_portee[m.famille] = m.version
                a.appris_de.setdefault(m.famille, m.emetteur)
            if m.type in CONTRE and m.type != "correction":
                a.connait_dementi = True
                self.communiques_connus[a.id].append(m.texte)
        # 3. croyances
        avant = dict(a.croyance)
        for f, c in d.croyance.items():
            if f in avant or any(m.famille == f for m in boite):
                a.croyance[f] = round(float(c), 3)
        # 4. intention de vote (un choix arrêté ne bouge plus)
        ancienne = a.intention
        if a.choix_definitif:
            if d.intention != a.intention:
                self.compteurs["revirements_bloques"] += 1
        else:
            a.intention = d.intention
            if d.definitif and d.intention != "indecis":
                a.choix_definitif, a.jour_choix = True, jour
        # 5. action -> message
        rng = random.Random(_graine(self.graine, a.id, a.nb_decisions, "dest", self.etiquette))
        a.nb_decisions += 1
        msg = None
        if d.action in ("relayer", "douter", "corriger", "campagne") and d.message:
            parent = self.messages.get(d.en_reponse_a or "")
            if parent is None and d.action != "campagne":
                porteurs = [m for m in boite if m.famille and (m.type in PORTEURS or m.type in CONTRE)]
                parent = porteurs[-1] if porteurs else None
            famille = parent.famille if parent and parent.famille else ("R1" if "R1" in a.croyance else None)
            if d.action == "campagne":
                typ, famille = ("article" if a.emetteur_type == "journaliste" else "campagne"), None
                self._campagne_faite.add((a.id, jour))
            elif d.action == "corriger":
                typ = "correction"
                if (d.source == "llm" and a.emetteur_type != "porte_parole" and not connaissait_dementi
                        and not any(m.type in CONTRE for m in boite)):
                    self.compteurs["corrections_spontanees"] += 1
                    d.correction_spontanee = True
            else:
                typ = "relais" if d.action == "relayer" else "doute"
            if typ in PORTEURS and famille is None:
                typ, famille = "conversation", None
            msg = Message(id=ev.nouvel_id("m"), t_sim=t_fin, jour=jour_de(t_fin), emetteur=a.id,
                          destinataires=self._destinataires(a, rng), texte=d.message[:400], type=typ,
                          famille=famille, parent_id=parent.id if parent else None,
                          croyance_emetteur=a.croyance.get(famille) if famille else None)
            if parent is not None and parent.t_sim > msg.t_sim + 1e-6:
                self.compteurs["violations_temporelles"] += 1
            if typ in PORTEURS:
                vparent = parent.version if parent else a.version_portee.get(famille)
                version, sim, nouvelle = self.suivi.rattacher(famille, msg.texte, msg.jour, vparent)
                msg.version = version.id
                a.version_portee[famille] = version.id
                await self.publier(ev.T_VERSION, {"message_id": msg.id, "version": version.id, "famille": famille,
                                                  "nouvelle": nouvelle, "parent": version.parent,
                                                  "texte": version.texte, "similarite": round(sim, 3),
                                                  "distance_origine": round(version.distance_origine, 3)}, t_fin)
            a.memoire.ajouter(Souvenir(t_fin, jour_de(t_fin), f"J'ai écrit : « {msg.texte} »", "moi", msg.id))
        if d.source == "llm" and any(m.famille == "R1" and m.type in PORTEURS for m in boite):
            self.compteurs["decisions_llm_avec_rumeur"] += 1
            if d.action in ("ignorer", "corriger"):
                self.compteurs["refus_relais"] += 1
        a.derniere_action = d.action
        a.derniere_justification = d.justification
        a.derniers_docs, a.derniers_souvenirs = d.docs, d.souvenirs
        # 6. événements
        await self.publier(ev.T_DECISION, {
            "agent": a.id, "source": d.source, "modele": d.modele, "action": d.action, "incident": d.incident,
            "en_reponse_a": d.en_reponse_a, "message_id": msg.id if msg else None,
            "justification": d.justification, "reponse_brute": d.brut[:1500], "documents": d.docs,
            "souvenirs": d.souvenirs, "tokens": d.tokens, "latence_s": round(d.latence, 3),
            "t_debut": round(t_debut, 3), "t_fin": round(t_fin, 3), "messages_lus": [m.id for m in boite],
            "correction_spontanee": d.correction_spontanee}, t_fin)
        if a.croyance != avant or boite:
            await self.publier(ev.T_CROYANCE, self.etat_agent(a), t_fin)
        if a.intention != ancienne:
            await self.publier(ev.T_VOTE, {"agent": a.id, "avant": ancienne, "apres": a.intention,
                                           "definitif": a.choix_definitif}, t_fin)
        if msg is not None:
            await self._envoyer(msg, immediat=False)

    def etat_agent(self, a: Agent) -> dict:
        return {"agent": a.id, "croyance": a.croyance, "version_portee": a.version_portee,
                "appris_de": {f: self.noms.get(s, s).split(" (")[0] for f, s in a.appris_de.items()},
                "convaincu": a.convaincu(), "intention": a.intention, "choix_definitif": a.choix_definitif,
                "connait_dementi": a.connait_dementi, "derniere_action": a.derniere_action,
                "justification": a.derniere_justification, "documents": a.derniers_docs,
                "souvenirs": [f"J-{self.jours - s.jour} : {s.texte}" for s in a.memoire.souvenirs[-6:]]}

    # ------------------------------------------------------------------
    #  Indicateurs
    # ------------------------------------------------------------------
    async def _indicateurs(self, t: float) -> dict:
        ind = calculer(self.agents, self.suivi, self.compteurs, jour_de(t), t, self.dementi_emis)
        ind["libelle"] = libelle(t, self.jours)
        if self.routeur is not None:
            s = self.routeur.stats
            ind.update({"appels_llm": s.appels_reels, "appels_cache": s.appels_cache,
                        "tokens": s.tokens_entree + s.tokens_sortie})
        self.historique.append(ind)
        await self.publier(ev.T_INDICATEURS, ind, t)
        return ind

    # ------------------------------------------------------------------
    #  Boucles
    # ------------------------------------------------------------------
    async def executer(self) -> dict:
        await self.publier(ev.T_MONDE, description(self.agents, self.candidats) |
                           {"run_id": self.run_id, "mode": self.horloge.mode, "baseline": self.baseline,
                            "fournisseur": "regles" if self.baseline else self.cfg["llm"]["fournisseur"],
                            "jours": self.jours, "etiquette": self.etiquette}, 0.0)
        for a in self.agents.values():
            await self.publier(ev.T_CROYANCE, self.etat_agent(a), 0.0)
        ecoute = asyncio.create_task(self._ecouter_commandes())
        traceur = self._demarrer_codecarbon()
        t0 = time.monotonic()
        try:
            if self.horloge.mode == "synchrone":
                await self._boucle_synchrone()
            else:
                await self._boucle_asynchrone()
            await self._cloturer(time.monotonic() - t0, traceur)
        finally:
            ecoute.cancel()
            try:
                await ecoute
            except (asyncio.CancelledError, Exception):
                pass
            if self.routeur is not None:
                await self.routeur.fermer()
            self._journal.close()
        return self.resultat

    async def _boucle_synchrone(self) -> None:
        for jour in range(self.jours):
            t = jour * 24 + 8.0
            self.horloge.regler(t - 1)
            for dest, m in self._a_livrer:               # messages de la veille
                self.agents[dest].boite.append(m)
            self._a_livrer = []
            while self._planning and self._planning[0][0] < (jour + 1) * 24:
                tp, nature, params = self._planning.pop(0)
                await self._appliquer_evenement(nature, params, min(tp, t), immediat=True)
            await self._traiter_injections(t, immediat=True)
            self.horloge.regler(t)
            await self.publier(ev.T_HORLOGE, {"jour": jour, "libelle": libelle(t, self.jours)}, t)
            acteurs = [a for a in sorted(self.agents.values(), key=lambda x: x.id)
                       if a.boite or self._campagne_due(a, jour)]
            boites = {a.id: a.boite for a in acteurs}
            for a in acteurs:
                a.boite = []
            decisions = await asyncio.gather(*(self._decider(a, boites[a.id], t) for a in acteurs))
            t_soir = jour * 24 + 18.0
            self.horloge.regler(t_soir)
            for a, d in zip(acteurs, decisions):
                await self._appliquer(a, d, boites[a.id], t, t_soir)
            await self._indicateurs(jour * 24 + 23.0)
            if self.pause_live:
                await asyncio.sleep(self.pause_live)
        self.horloge.regler(self.jours * 24.0)

    async def _boucle_asynchrone(self) -> None:
        self.horloge.demarrer_async()
        self._t_debut = time.monotonic()
        delai_h = float(self.cfg["temps"]["delai_reflexion_h"])
        fin = self.horloge.fin

        async def vie(a: Agent) -> None:
            rng = random.Random(_graine(self.graine, a.id, "rythme"))
            await asyncio.sleep(self.horloge.heures_en_secondes(rng.uniform(0, delai_h)))
            while not self.horloge.termine():
                t0 = self.horloge.maintenant()
                boite = [m for m in a.boite if m.t_sim <= t0]
                if boite or self._campagne_due(a, jour_de(t0)):
                    a.boite = [m for m in a.boite if m.t_sim > t0]
                    d = await self._decider(a, boite, t0)
                    t1 = self.horloge.maintenant()
                    if t1 < fin:
                        await self._appliquer(a, d, boite, t0, t1)
                await asyncio.sleep(self.horloge.heures_en_secondes(delai_h * rng.uniform(0.6, 1.4)))

        async def chef_orchestre() -> None:
            jour_courant, prochain_ind = -1, 3.0
            while not self.horloge.termine():
                t = self.horloge.maintenant()
                while self._planning and self._planning[0][0] <= t:
                    tp, nature, params = self._planning.pop(0)
                    await self._appliquer_evenement(nature, params, t, immediat=True)
                await self._traiter_injections(t, immediat=True)
                if jour_de(t) != jour_courant:
                    jour_courant = jour_de(t)
                    await self.publier(ev.T_HORLOGE, {"jour": jour_courant, "libelle": libelle(t, self.jours)}, t)
                if t >= prochain_ind:
                    await self._indicateurs(t)
                    prochain_ind = t + 3.0
                await asyncio.sleep(0.05)

        taches = [asyncio.create_task(vie(a)) for a in self.agents.values()]
        orchestre = asyncio.create_task(chef_orchestre())
        await orchestre
        _, en_cours = await asyncio.wait(taches, timeout=2.0)
        for tache in en_cours:                          # un LLM encore en train de répondre : on clôt le scrutin
            tache.cancel()
        await asyncio.gather(*en_cours, return_exceptions=True)
        for a in self.agents.values():
            a.occupe = False

    # ------------------------------------------------------------------
    #  Clôture : scrutin, résumé, fichiers
    # ------------------------------------------------------------------
    def _demarrer_codecarbon(self):
        if not self.cfg.get("sortie", {}).get("codecarbon"):
            return None
        try:
            from codecarbon import EmissionsTracker

            t = EmissionsTracker(project_name=self.run_id, output_dir=str(self.dossier), log_level="error")
            t.start()
            return t
        except Exception as exc:
            log.warning("CodeCarbon indisponible : %s", exc)
            return None

    async def _cloturer(self, duree: float, traceur) -> None:
        t = self.jours * 24.0
        final = await self._indicateurs(t)
        votes = {"Marceau": final["vote_marceau"], "Verdier": final["vote_verdier"], "indecis": final["vote_indecis"]}
        exprimes = votes["Marceau"] + votes["Verdier"]
        gagnant = "égalité" if votes["Marceau"] == votes["Verdier"] else max(("Marceau", "Verdier"), key=votes.get)
        await self.publier(ev.T_SCRUTIN, {"intentions": votes, "gagnant": gagnant,
                                          "part_marceau_exprimes": round(votes["Marceau"] / exprimes, 3) if exprimes else None}, t)
        energie = None
        if traceur is not None:
            try:
                traceur.stop()
                energie = float(traceur.final_emissions_data.energy_consumed)  # kWh
            except Exception:
                energie = None
        hist = self.historique
        jours_emergence = [h["jour"] for h in hist if h["emergence"]]
        stats = self.routeur.stats.resume() if self.routeur else {"appels_reels": 0, "appels_cache": 0, "echecs": 0,
                                                                    "tokens_entree": 0, "tokens_sortie": 0,
                                                                    "latence_totale_s": 0.0, "par_modele": {}}
        c = self.compteurs
        self.resultat = {
            "run_id": self.run_id, "etiquette": self.etiquette, "graine": self.graine,
            "baseline": self.baseline, "mode": self.horloge.mode,
            "fournisseur": "regles" if self.baseline else self.cfg["llm"]["fournisseur"],
            "modeles": {} if self.baseline else {"petit": self.routeur.modele("petit"), "grand": self.routeur.modele("grand")},
            "population": len(self.agents),
            "agents_llm": sum(a.type == "llm" for a in self.agents.values()),
            "rumeur_active": bool(self.cfg["rumeur"].get("active", True)),
            "dementi": {"actif": bool(self.cfg["dementi"].get("actif")), "jour": self.cfg["dementi"]["jour"],
                        "emetteur": self.cfg["dementi"]["emetteur"], "jour_effectif": self.jour_dementi,
                        "part_choix_arretes_au_dementi": self.choix_arretes_au_dementi},
            "final": final,
            "max_part_convaincus": max((h["part_convaincus"] for h in hist), default=0),
            "max_irc": max((h["irc"] for h in hist), default=0),
            "emergence_pendant_run": bool(jours_emergence),
            "jour_premiere_emergence": min(jours_emergence) if jours_emergence else None,
            "jours_emergence": len(set(jours_emergence)),
            "emergence_finale": bool(final["emergence"]),
            "scrutin": {"intentions": votes, "gagnant": gagnant},
            "versions": self.suivi.arbre(),
            "compteurs": {**c, "retard_moyen_h": round(c["retard_total_h"] / c["retard_n"], 3) if c["retard_n"] else 0.0},
            "cout": {**stats, "duree_s": round(duree, 2), "energie_kwh_codecarbon": energie},
        }
        await self.publier(ev.T_FIN, {"resume": {k: self.resultat[k] for k in ("scrutin", "max_part_convaincus", "max_irc",
                                                                             "emergence_pendant_run")}}, t)
        (self.dossier / "resume.json").write_text(json.dumps(self.resultat, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(self.dossier / "indicateurs.jsonl", "w", encoding="utf-8") as f:
            for h in hist:
                f.write(json.dumps(h, ensure_ascii=False) + "\n")
        with open(self.dossier / "config_utilisee.json", "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, ensure_ascii=False, indent=2)
