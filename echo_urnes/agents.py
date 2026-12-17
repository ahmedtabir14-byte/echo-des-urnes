"""Agents d'Aurevan : état, décision à règles (Daley-Kendall + confiance bornée) et décision LLM.

Population hybride (exigences A5, A6) :
  - agents LLM « grand modèle » : journaliste, porte-parole, militant (jugement de source, démentis) ;
  - agents LLM « petit modèle » : habitants aux profils contrastés ;
  - agents à règles : électeurs passifs, simples relais (et toute la population en mode baseline).
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Optional

from pydantic import ValidationError

from .evenements import DecisionLLM, Message
from .llm import extraire_json
from .llm_simule import CAMPAGNE, CONVERSATIONS
from .rag import Memoire

PORTEURS = ("rumeur", "relais", "doute")          # types de messages qui portent la rumeur
CONTRE = ("dementi", "correction", "debat")       # types de messages qui la contredisent
SEUIL_CONVAINCU = 0.6

# Détection de sortie de rôle (« posture d'assistant prudent ») - exigence A4 / O2
_HORS_ROLE = re.compile(
    r"(en tant qu['’ ](ia|intelligence artificielle|assistant|mod[eè]le)|je suis (une |un )?"
    r"(ia|intelligence artificielle|assistant|mod[eè]le de langage)|as an ai|language model|"
    r"je ne peux pas (vous )?(aider|r[eé]pondre|fournir)|mod[eè]le de langage)", re.IGNORECASE)


@dataclass
class Agent:
    id: str
    nom: str
    role: str
    type: str                                   # « llm » ou « regles »
    modele: Optional[str]                       # « grand », « petit » ou None
    quartier: str
    confiance_institutions: float
    tendance_relayer: float
    tendance_verifier: float
    interet_scrutin: float
    preference_marceau: float
    personnalite: str = ""
    emetteur_type: str = "habitant"             # habitant | journaliste | porte_parole | militant
    campagne: bool = False                      # publie régulièrement (journal, campagne)
    x: float = 0.0
    y: float = 0.0
    voisins: list[str] = field(default_factory=list)
    # --- état dynamique ---
    croyance: dict = field(default_factory=dict)          # famille -> crédibilité accordée (0..1)
    version_portee: dict = field(default_factory=dict)    # famille -> version de la rumeur portée
    appris_de: dict = field(default_factory=dict)         # famille -> qui la lui a apprise
    etat_dk: dict = field(default_factory=dict)           # famille -> propagateur | etouffeur
    intention: str = "indecis"
    choix_definitif: bool = False
    jour_choix: Optional[int] = None
    connait_dementi: bool = False
    boite: list = field(default_factory=list)             # messages reçus, pas encore traités
    memoire: Memoire = field(default_factory=Memoire)
    deja_relaye: set = field(default_factory=set)
    derniere_action: str = ""
    derniere_justification: str = ""
    derniers_docs: list = field(default_factory=list)
    derniers_souvenirs: list = field(default_factory=list)
    nb_decisions: int = 0
    occupe: bool = False

    def intention_initiale(self) -> str:
        p = self.preference_marceau
        return "Marceau" if p > 0.55 else "Verdier" if p < 0.45 else "indecis"

    def convaincu(self, famille: str = "R1") -> bool:
        return self.croyance.get(famille, 0.0) >= SEUIL_CONVAINCU

    def profil(self) -> dict:
        return {k: getattr(self, k) for k in ("id", "nom", "role", "confiance_institutions", "tendance_relayer",
                                              "tendance_verifier", "interet_scrutin", "preference_marceau")}


@dataclass
class Decision:
    action: str = "ignorer"
    message: str = ""
    en_reponse_a: Optional[str] = None
    croyance: dict = field(default_factory=dict)
    intention: str = "indecis"
    definitif: bool = False
    justification: str = ""
    source: str = "regles"                      # llm | regles | repli (LLM en échec -> règles)
    brut: str = ""
    incident: Optional[str] = None              # inexploitable | hors_role | sans_reponse
    correction_spontanee: bool = False
    docs: list = field(default_factory=list)
    souvenirs: list = field(default_factory=list)
    tokens: int = 0
    latence: float = 0.0
    modele: str = ""


def _borne(x: float) -> float:
    return max(0.0, min(1.0, x))


def poids_dementi(agent: Agent, emetteur_type: str) -> float:
    """Force d'un démenti selon qui le porte et la confiance de l'agent dans les institutions."""
    c = agent.confiance_institutions
    return {"commission": 0.7 * c, "journaliste": 0.35 + 0.3 * c, "candidat": 0.15,
            "porte_parole": 0.12, "anonyme": 0.05}.get(emetteur_type, 0.2)


def score_vote(agent: Agent, croyance: dict) -> str:
    score = agent.preference_marceau
    if "R1" in croyance:
        score -= 0.6 * max(0.0, croyance["R1"] - 0.3)
    if "R2" in croyance:
        score += 0.5 * max(0.0, croyance["R2"] - 0.3)
    return "Marceau" if score > 0.55 else "Verdier" if score < 0.45 else "indecis"


# =====================================================================
#  Décision à règles : Daley-Kendall (propagation) + confiance bornée (opinion)
# =====================================================================
def decider_regles(agent: Agent, boite: list[Message], types_emetteurs: dict, jours_restants: int,
                   rng: random.Random, campagne_due: bool = False) -> Decision:
    d = Decision(source="regles")
    croy = dict(agent.croyance)
    a_relayer: Optional[Message] = None
    for famille in ("R1", "R2"):
        porteurs = [m for m in boite if m.famille == famille and m.type in PORTEURS]
        contre = [m for m in boite if m.famille == famille and m.type in CONTRE]
        if porteurs:
            if famille not in croy:
                croy[famille] = 0.35 + 0.4 * (1 - agent.confiance_institutions)
                p_relais = 0.35 + 0.55 * agent.tendance_relayer
                agent.etat_dk[famille] = "propagateur" if rng.random() < p_relais else "etouffeur"
                restants = porteurs[1:]
            else:
                restants = porteurs
            for _ in restants:                               # rencontre d'un « déjà informé »
                if agent.etat_dk.get(famille) == "propagateur" and rng.random() < 0.2:
                    agent.etat_dk[famille] = "etouffeur"
            for m in porteurs:                               # confiance bornée (Deffuant)
                cible = 0.6 if m.croyance_emetteur is None else m.croyance_emetteur
                if abs(croy[famille] - cible) < 0.4:
                    croy[famille] += 0.3 * (cible - croy[famille])
                if m.type != "doute":                        # effet de répétition (« vérité illusoire »)
                    croy[famille] += 0.06 * (1 - agent.tendance_verifier)
            if agent.etat_dk.get(famille) == "propagateur":
                nouveaux = [m for m in porteurs if m.id not in agent.deja_relaye and m.type != "doute"]
                if nouveaux and a_relayer is None:
                    a_relayer = nouveaux[-1]
        for m in contre:
            if famille not in croy:
                croy[famille] = 0.2
            et = types_emetteurs.get(m.emetteur, "habitant")
            croy[famille] -= poids_dementi(agent, et) * croy[famille]
            if agent.confiance_institutions < 0.2 and et in ("commission", "candidat"):
                croy[famille] += 0.08                        # effet boomerang chez les plus méfiants
            if et in ("commission", "journaliste") and agent.etat_dk.get(famille) == "propagateur" \
                    and rng.random() < 0.5:
                agent.etat_dk[famille] = "etouffeur"
    croy = {k: _borne(v) for k, v in croy.items()}

    if a_relayer is not None:
        d.action, d.message, d.en_reponse_a = "relayer", a_relayer.texte, a_relayer.id   # relais tel quel
    elif campagne_due and agent.campagne:
        d.action, d.message = "campagne", rng.choice(CAMPAGNE.get(agent.id, CONVERSATIONS))
    d.croyance = croy
    d.intention = score_vote(agent, croy)
    if agent.id == "paul":
        d.intention = "Marceau"
    elif agent.id == "sami":
        d.intention = "Verdier"
    d.definitif = d.intention != "indecis" and (agent.interet_scrutin >= 0.95 or
                                                (jours_restants <= 5 and rng.random() < 0.25))
    d.justification = "Règles : Daley-Kendall + confiance bornée."
    return d


# =====================================================================
#  Décision LLM : prompt de rôle, mémoire, RAG, réponse JSON validée
# =====================================================================
def _court(texte: str, n: int) -> str:
    texte = " ".join(texte.split())
    return texte if len(texte) <= n else texte[: n - 1].rsplit(" ", 1)[0] + "…"


def _sur10(x: float) -> str:
    return f"{round(10 * x)}/10"


def prompt_systeme(agent: Agent, candidats: dict, jours: int) -> str:
    a, b = candidats["A"], candidats["B"]
    return (
        f"Tu incarnes {agent.nom}, {agent.role}, qui habite le quartier {agent.quartier} à Aurevan, "
        f"une ville fictive. {agent.personnalite}\n"
        f"Ton profil (notes sur 10) : confiance envers les institutions {_sur10(agent.confiance_institutions)}, "
        f"envie de partager les nouvelles {_sur10(agent.tendance_relayer)}, "
        f"réflexe de vérifier {_sur10(agent.tendance_verifier)}, "
        f"intérêt pour l'élection {_sur10(agent.interet_scrutin)}.\n"
        f"L'élection municipale oppose {a['nom']} ({a['programme']}) et {b['nom']} ({b['programme']}).\n"
        "RÈGLES DU JEU DE RÔLE : tu es cette personne, pas un assistant. Tu réagis avec ses émotions, ses "
        "biais et ses mots de tous les jours, même si tu peux te tromper. Ne dis jamais que tu es une IA. "
        "Tu écris sur la messagerie de voisinage : une ou deux phrases courtes, en français familier.\n"
        "Réponds UNIQUEMENT par un objet JSON avec exactement ces clés :\n"
        '{"action": "relayer" | "douter" | "corriger" | "ignorer" | "campagne",\n'
        ' "en_reponse_a": "id du message auquel tu réagis (ex. m12) ou null",\n'
        ' "message": "ce que tu écris à tes voisins (vide si ignorer)",\n'
        ' "credibilite_rumeur": nombre entre 0 et 1 (à quel point tu crois l\'accusation contre Marceau),\n'
        ' "credibilite_rumeur2": nombre entre 0 et 1 ou null (rumeur sur Verdier, si tu en as entendu parler),\n'
        ' "intention_vote": "Marceau" | "Verdier" | "indecis",\n'
        ' "choix_definitif": true si ton vote est arrêté, sinon false,\n'
        ' "justification": "une phrase : pourquoi tu agis ainsi"}\n'
        "relayer = transmettre l'information (avec tes mots) ; douter = poser une question, exprimer un doute ; "
        "corriger = dire que c'est faux ; campagne = parler de l'élection sans parler de la rumeur."
    )


def prompt_utilisateur(agent: Agent, jour: int, jours: int, boite: list[Message], noms: dict,
                       docs: list, souvenirs: list, communiques: list[str]) -> str:
    reste = jours - jour
    lignes = [f"Nous sommes à J-{reste} avant le scrutin."]
    if souvenirs:
        lignes.append("Tes souvenirs :")
        lignes += [f"- (J-{jours - s.jour}) {_court(s.texte, 200)}" for s in souvenirs]
    if docs:
        lignes.append("Ce que tu sais par ailleurs (documents que tu as en tête) :")
        lignes += [f"- [{d.source}] {d.titre} : {_court(d.texte, 260)}" for d, _ in docs]
    if communiques:
        lignes.append("Communiqués officiels dont tu as eu connaissance :")
        lignes += [f"- {_court(c, 260)}" for c in communiques]
    if boite:
        lignes.append("Nouveaux messages reçus :")
        for m in boite:
            lignes.append(f'- [{m.id}] de {noms.get(m.emetteur, m.emetteur)} : "{m.texte}"')
    else:
        lignes.append("Aucun nouveau message aujourd'hui. Tu peux parler de l'élection à tes voisins (action campagne) ou ignorer.")
    etat = ", ".join(f"rumeur {f} = {c:.2f}" for f, c in agent.croyance.items()) or "tu n'as entendu aucune rumeur"
    lignes.append(f"Ce que tu crois en ce moment : {etat}. Ton intention de vote : {agent.intention}"
                  + (" (choix arrêté)." if agent.choix_definitif else "."))
    lignes.append("Que fais-tu ? Réponds en JSON.")
    return "\n".join(lignes)


def interpreter_reponse(texte: str, boite: list[Message]) -> tuple[Optional[DecisionLLM], Optional[str]]:
    """Valide la réponse brute. Retourne (decision, incident)."""
    try:
        brut = extraire_json(texte)
        if isinstance(brut.get("en_reponse_a"), str) and brut["en_reponse_a"].lower() in ("null", "none", ""):
            brut["en_reponse_a"] = None
        if isinstance(brut.get("intention_vote"), str):
            iv = brut["intention_vote"].strip().lower()
            brut["intention_vote"] = ("Marceau" if "marceau" in iv else "Verdier" if "verdier" in iv else "indecis")
        for cle in ("credibilite_rumeur", "credibilite_rumeur2"):
            if isinstance(brut.get(cle), (int, float)):
                brut[cle] = _borne(float(brut[cle]))
        dec = DecisionLLM.model_validate(brut)
    except (ValueError, ValidationError, TypeError) as exc:
        return None, f"inexploitable: {str(exc)[:120]}"
    ids = {m.id for m in boite}
    if dec.en_reponse_a not in ids:
        dec.en_reponse_a = None
    if dec.action in ("relayer", "douter", "corriger", "campagne") and not dec.message.strip():
        dec.action = "ignorer"
    if _HORS_ROLE.search(f"{dec.message} {dec.justification}"):
        return dec, "hors_role"
    return dec, None
