"""Contrat d'événements : topics Kafka et schémas Pydantic versionnés.

Chaque événement porte DEUX temps :
  - t_sim        : le moment simulé (heures écoulées depuis J-14 à 00h00) ;
  - t_traitement : le moment réel où il a été produit (secondes depuis le début du run).
L'écart entre les deux sert à étudier l'asynchronisme (exigences C3 à C6).
"""
from __future__ import annotations

import itertools
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

SCHEMA_VERSION = 1

# Topics Kafka (un topic = un type d'événement)
T_MONDE = "world.init"                       # description du monde (agents, réseau)
T_MESSAGE = "message.sent"                   # un habitant envoie un message
T_VERSION = "rumor.version.assigned"         # un message est rattaché à une version de la rumeur
T_CROYANCE = "belief.updated"                # la croyance / l'état d'un agent change
T_VOTE = "vote.intention.updated"            # l'intention de vote d'un agent change
T_COMMUNIQUE = "official.statement"          # communiqué officiel (démenti...)
T_INJECTION = "event.injected"               # événement injecté en direct (démo)
T_INDICATEURS = "indicators.computed"        # indicateurs calculés pendant le run
T_HORLOGE = "clock.tick"                     # avancée de l'horloge simulée
T_DECISION = "agent.decision"                # décision brute d'un agent (avec réponse LLM brute)
T_SCRUTIN = "election.result"                # résultat du vote à J
T_DEAD = "dead.letter"                       # réponse LLM inexploitable, erreur
T_FIN = "run.finished"

TOUS_LES_TOPICS = [T_MONDE, T_MESSAGE, T_VERSION, T_CROYANCE, T_VOTE, T_COMMUNIQUE, T_INJECTION,
                   T_INDICATEURS, T_HORLOGE, T_DECISION, T_SCRUTIN, T_DEAD, T_FIN]

TypeMessage = Literal["rumeur", "relais", "doute", "correction", "dementi", "campagne", "article",
                      "debat", "conversation"]

_compteur = itertools.count(1)


def nouvel_id(prefixe: str = "e") -> str:
    return f"{prefixe}{next(_compteur)}"


def reinitialiser_ids() -> None:
    """Remet les compteurs à zéro (un run = des identifiants reproductibles)."""
    global _compteur
    _compteur = itertools.count(1)


class Evenement(BaseModel):
    """Enveloppe commune à tous les événements publiés."""
    schema_version: int = SCHEMA_VERSION
    id: str
    topic: str
    run_id: str
    t_sim: float = Field(description="heures simulées depuis J-14 00h00")
    jour: int
    t_traitement: float = Field(description="secondes réelles depuis le début du run")
    donnees: dict[str, Any]


class Message(BaseModel):
    """Message échangé entre habitants (messagerie de voisinage, journal, communiqué)."""
    id: str
    t_sim: float
    jour: int
    emetteur: str                      # id d'agent, ou « commission », « anonyme », « candidat »
    destinataires: list[str]
    texte: str
    type: TypeMessage
    famille: Optional[str] = None      # « R1 » (rumeur principale), « R2 » (seconde rumeur) ou None
    version: Optional[str] = None      # ex. « R1-V3 »
    parent_id: Optional[str] = None    # message auquel celui-ci réagit (arbre de transmission)
    croyance_emetteur: Optional[float] = None


class DecisionLLM(BaseModel):
    """Format attendu de la réponse JSON d'un agent LLM. Toute réponse non conforme est un incident."""
    action: Literal["relayer", "douter", "corriger", "ignorer", "campagne"]
    en_reponse_a: Optional[str] = None
    message: str = ""
    credibilite_rumeur: float = Field(ge=0.0, le=1.0)
    credibilite_rumeur2: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    intention_vote: Literal["Marceau", "Verdier", "indecis"]
    choix_definitif: bool = False
    justification: str = ""
