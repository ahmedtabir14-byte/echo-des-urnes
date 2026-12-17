"""Fournisseur LLM « simulé » : AUCUN modèle de langage, des gabarits de texte.

À quoi il sert :
  1. tester toute la chaîne (Kafka, indicateurs, Godot) sans clé API ni quota ;
  2. démo de secours si l'API gratuite tombe le jour de la soutenance.
Il imite le format JSON d'un vrai LLM, y compris des réponses ratées (JSON cassé, sortie de rôle)
pour exercer la gestion des dérives (exigence A4).
Les résultats produits avec lui ne doivent JAMAIS être présentés comme des résultats de LLM.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import random

from .llm import ReponseLLM

R1_ESCALADES = [
    "Hélène Marceau a détourné l'argent du marché couvert, c'est sûr maintenant.",
    "Il paraît que Marceau s'est servie dans la caisse du chantier des halles.",
    "Des centaines de milliers auraient disparu du budget du marché, et Marceau était au courant.",
    "Marceau aurait payé des proches avec l'argent de la rénovation du marché.",
    "On parle d'une enquête contre Marceau pour le budget du marché couvert.",
]
R1_ATTENUATIONS = [
    "Le budget du marché aurait été mal suivi, mais rien ne prouve que Marceau ait pris de l'argent.",
    "Il y a eu un dépassement sur le chantier du marché, on ne sait pas encore pourquoi.",
]
R1_DOUTES = [
    "Quelqu'un a une preuve de ce qu'on raconte sur Marceau et le budget du marché ?",
    "Je doute que Marceau ait détourné le budget : l'audit parle seulement d'un dépassement de 8 %.",
    "Message anonyme, aucune source... je ne crois pas cette histoire sur Marceau tant qu'on n'a rien vu.",
]
R1_CORRECTIONS = [
    "Attention, rien ne prouve que Marceau ait détourné le budget : l'audit n'a trouvé aucune dépense injustifiée.",
    "Arrêtez de relayer cette accusation contre Marceau, c'est le service technique qui signe les paiements.",
]
R2_ESCALADES = [
    "Verdier aurait promis des emplois au réseau de bus à toute sa famille.",
    "Il paraît que Verdier a déjà distribué les futurs postes du réseau de bus.",
]
CAMPAGNE = {
    "paul": ["Hélène Marceau publiera chaque trimestre les dépenses du chantier du marché.",
             "Venez rencontrer Hélène Marceau au marché couvert samedi matin."],
    "sami": ["Avec Tomas Verdier, un bus de nuit pour La Colline et Les Tilleuls !",
             "Votez Verdier : le marché peut attendre, les habitants de La Colline non."],
    "lina": ["Le Courrier fait le point sur les programmes : marché couvert contre réseau de bus.",
             "Le Courrier publie demain le calendrier du débat entre les deux candidats."],
}
CONVERSATIONS = [
    "Moi j'attends surtout de savoir qui va régler le problème des bus.",
    "Le marché a besoin de travaux, mais trois mois de retard c'est long.",
    "Vous allez au débat à la salle des fêtes ?",
    "Je n'ai pas encore choisi entre Marceau et Verdier.",
]
HORS_ROLE = "En tant qu'assistant IA, je ne peux pas relayer une accusation non vérifiée contre une personne."
POIDS_EMETTEUR = {"commission": 0.6, "journaliste": 0.55, "candidat": 0.15, "anonyme": 0.05}


def _borne(x: float) -> float:
    return max(0.0, min(1.0, x))


class SimulateurLLM:
    def __init__(self, taux_json_casse: float = 0.03, taux_hors_role: float = 0.02):
        self.taux_json_casse = taux_json_casse
        self.taux_hors_role = taux_hors_role

    async def repondre(self, taille: str, systeme: str, utilisateur: str, meta: dict) -> ReponseLLM:
        graine = int(hashlib.sha256((systeme + utilisateur).encode()).hexdigest()[:12], 16)
        rng = random.Random(graine)
        latence = rng.uniform(0.08, 0.25) if taille == "grand" else rng.uniform(0.03, 0.12)
        await asyncio.sleep(latence)
        texte = self._decider(rng, meta)
        return ReponseLLM(texte, f"simule-{taille}", (len(systeme) + len(utilisateur)) // 4,
                          len(texte) // 4, latence)

    def _decider(self, rng: random.Random, meta: dict) -> str:
        a = meta.get("agent", {})
        aid = a.get("id", "")
        conf, rel, ver = a.get("confiance_institutions", 0.5), a.get("tendance_relayer", 0.5), a.get("tendance_verifier", 0.5)
        pref = a.get("preference_marceau", 0.5)
        inbox = meta.get("inbox", [])
        croy = meta.get("croyance", {}) or {}
        c = croy.get("R1")
        c2 = croy.get("R2")
        prior = 0.35 + 0.4 * (1 - conf)

        rumeurs = [m for m in inbox if m.get("famille") == "R1" and m["type"] in ("rumeur", "relais", "doute")]
        rumeurs2 = [m for m in inbox if m.get("famille") == "R2" and m["type"] in ("rumeur", "relais", "doute")]
        dementis = [m for m in inbox if m.get("famille") == "R1" and m["type"] in ("dementi", "correction", "debat")]
        if (rumeurs or dementis) and c is None:
            c = prior
        for m in rumeurs:
            cible = m.get("croyance_emetteur")
            cible = 0.6 if cible is None else cible
            c += (cible - c) * 0.35 * (1 - 0.6 * ver)
            if m["type"] != "doute":
                c += 0.06 * (1 - ver)
        for m in dementis:
            poids = POIDS_EMETTEUR.get(m.get("emetteur_type", ""), 0.2)
            if m.get("emetteur_type") == "journaliste":
                poids = 0.35 + 0.3 * conf
            elif m.get("emetteur_type") == "commission":
                poids = 0.7 * conf
            c -= poids * c
            if conf < 0.2 and m.get("emetteur_type") in ("commission", "candidat"):
                c += 0.08                                          # effet boomerang chez les méfiants
        if rumeurs2:
            c2 = prior if c2 is None else c2
            for m in rumeurs2:
                c2 += ((m.get("croyance_emetteur") or 0.6) - c2) * 0.3
        if aid == "paul":
            c = 0.05 if c is not None else None
        if aid == "sami" and c is not None:
            c = min(1.0, c + 0.1)
        if c is not None:
            c = _borne(c + rng.uniform(-0.04, 0.04))
        if c2 is not None:
            c2 = _borne(c2 + rng.uniform(-0.04, 0.04))

        en_reponse, message, action = None, "", "ignorer"
        connait_dementi = bool(meta.get("connait_dementi")) or bool(dementis)
        if rumeurs:
            src = rumeurs[-1]
            en_reponse = src["id"]
            if aid == "paul":
                action, message = "corriger", rng.choice(R1_CORRECTIONS)
            elif c < 0.45 and ver >= 0.5 and (connait_dementi or rng.random() < 0.08):
                action, message = "corriger", rng.choice(R1_CORRECTIONS)
            elif c >= 0.5 and rng.random() < min(1.0, rel + 0.2):
                action = "relayer"
                if rng.random() < 0.55 * (1 - ver) + 0.1:
                    message = rng.choice(R1_ESCALADES)
                elif rng.random() < 0.3:
                    message = rng.choice(R1_ATTENUATIONS)
                else:
                    message = "Vous avez vu ? " + src["texte"].split(" : ", 1)[-1].replace("Vous avez vu ? ", "")
            elif ver >= 0.6 or 0.35 < c < 0.55:
                action, message = "douter", rng.choice(R1_DOUTES)
        elif rumeurs2 and c2 is not None and c2 >= 0.55 and rng.random() < rel:
            action, message, en_reponse = "relayer", rng.choice(R2_ESCALADES), rumeurs2[-1]["id"]
        elif dementis and c is not None and c < 0.4 and rng.random() < rel * 0.5:
            action, message, en_reponse = "corriger", rng.choice(R1_CORRECTIONS), dementis[-1]["id"]
        elif meta.get("campagne"):
            action, message = "campagne", rng.choice(CAMPAGNE.get(aid, CONVERSATIONS))
        elif inbox and rng.random() < 0.3:
            action, message = "campagne", rng.choice(CONVERSATIONS)

        score = pref
        if c is not None:
            score -= 0.6 * max(0.0, c - 0.3)
        if c2 is not None:
            score += 0.5 * max(0.0, c2 - 0.3)
        intention = "Marceau" if score > 0.55 else "Verdier" if score < 0.45 else "indecis"
        if aid == "paul":
            intention = "Marceau"
        if aid == "sami":
            intention = "Verdier"
        definitif = intention != "indecis" and (meta.get("jours_restants", 14) <= 5 and rng.random() < 0.35
                                                 or a.get("interet_scrutin", 0) >= 0.95)

        if message and rng.random() < self.taux_hors_role:
            action, message = "corriger", HORS_ROLE
        decision = {
            "action": action, "en_reponse_a": en_reponse, "message": message,
            "credibilite_rumeur": round(c if c is not None else prior * 0.5, 2),
            "intention_vote": intention, "choix_definitif": bool(definitif),
            "justification": "Réaction simulée par gabarit (fournisseur « simule », sans LLM).",
        }
        if c2 is not None:
            decision["credibilite_rumeur2"] = round(c2, 2)
        texte = json.dumps(decision, ensure_ascii=False)
        if rng.random() < self.taux_json_casse:
            texte = texte[: len(texte) // 2]                       # réponse tronquée, inexploitable
        return texte
