"""Construction du monde : population hybride, quartiers, réseau de voisinage, positions à l'écran."""
from __future__ import annotations

import math
import random

from .agents import Agent

LARGEUR, HAUTEUR = 1000, 700
CENTRES = {"Centre-Halles": (500, 360), "Les Tilleuls": (240, 520), "La Colline": (760, 200)}
TYPES_EMETTEUR = {"lina": "journaliste", "paul": "porte_parole", "sami": "militant"}


def construire_population(cfg: dict, def_agents: dict, baseline: bool = False) -> dict[str, Agent]:
    """baseline=True : tous les habitants deviennent des agents à règles (même profils, même réseau)."""
    rng = random.Random(cfg["monde"]["graine"])
    agents: dict[str, Agent] = {}
    for d in def_agents["agents_llm"]:
        a = Agent(
            id=d["id"], nom=d["nom"], role=d["role"],
            type="regles" if baseline else "llm", modele=None if baseline else d["modele"],
            quartier=d["quartier"], personnalite=d.get("personnalite", ""),
            confiance_institutions=d["confiance_institutions"], tendance_relayer=d["tendance_relayer"],
            tendance_verifier=d["tendance_verifier"], interet_scrutin=d["interet_scrutin"],
            preference_marceau=d["preference_marceau"],
            emetteur_type=TYPES_EMETTEUR.get(d["id"], "habitant"), campagne=d["id"] in TYPES_EMETTEUR,
        )
        agents[a.id] = a

    quartiers = def_agents["quartiers"]
    prenoms = def_agents["prenoms_passifs"]
    n = int(cfg["monde"]["nb_agents_regles"])
    part_mef = float(cfg["monde"]["part_mefiants"])
    for i in range(n):
        mefiant = rng.random() < part_mef
        prenom = prenoms[i % len(prenoms)] + ("" if i < len(prenoms) else f" {i // len(prenoms) + 1}")
        a = Agent(
            id=f"p{i + 1:02d}", nom=prenom, role="habitant d'Aurevan (électeur peu engagé)",
            type="regles", modele=None, quartier=quartiers[i % len(quartiers)],
            confiance_institutions=rng.uniform(0.05, 0.25) if mefiant else rng.uniform(0.4, 0.8),
            tendance_relayer=rng.uniform(0.2, 0.7), tendance_verifier=rng.uniform(0.1, 0.5),
            interet_scrutin=rng.uniform(0.2, 0.7), preference_marceau=rng.uniform(0.3, 0.7),
        )
        agents[a.id] = a

    for a in agents.values():
        a.intention = a.intention_initiale()
    placer(agents, rng)
    relier(agents, cfg, rng)
    return agents


def placer(agents: dict[str, Agent], rng: random.Random) -> None:
    par_quartier: dict[str, list[Agent]] = {}
    for a in agents.values():
        par_quartier.setdefault(a.quartier, []).append(a)
    for q, membres in par_quartier.items():
        cx, cy = CENTRES.get(q, (LARGEUR / 2, HAUTEUR / 2))
        for i, a in enumerate(membres):
            ang = 2 * math.pi * i / max(1, len(membres)) + rng.uniform(-0.2, 0.2)
            r = 70 + 55 * (i % 2) + rng.uniform(-12, 12)
            a.x, a.y = round(cx + r * math.cos(ang), 1), round(cy + r * math.sin(ang), 1)


def relier(agents: dict[str, Agent], cfg: dict, rng: random.Random) -> None:
    """Réseau de voisinage : dense dans un quartier, quelques ponts entre quartiers, aucun isolé."""
    ids = sorted(agents)
    p_in = float(cfg["monde"]["proba_lien_quartier"])
    p_out = float(cfg["monde"]["proba_lien_externe"])
    liens: set[tuple[str, str]] = set()
    for i, u in enumerate(ids):
        for v in ids[i + 1:]:
            p = p_in if agents[u].quartier == agents[v].quartier else p_out
            if rng.random() < p:
                liens.add((u, v))
    degre_min = max(1, int(cfg["monde"].get("degre_moyen", 4)) // 2)
    for u in ids:
        deg = sum(1 for e in liens if u in e)
        candidats = [v for v in ids if v != u and agents[v].quartier == agents[u].quartier
                     and (min(u, v), max(u, v)) not in liens]
        rng.shuffle(candidats)
        while deg < degre_min and candidats:
            v = candidats.pop()
            liens.add((min(u, v), max(u, v)))
            deg += 1
    # chaque quartier relié aux autres par au moins un pont
    qs = sorted({a.quartier for a in agents.values()})
    for i, q1 in enumerate(qs):
        q2 = qs[(i + 1) % len(qs)]
        if q1 == q2 or any(agents[u].quartier in (q1, q2) and agents[v].quartier in (q1, q2)
                           and agents[u].quartier != agents[v].quartier for u, v in liens):
            continue
        u = rng.choice([a for a in ids if agents[a].quartier == q1])
        v = rng.choice([a for a in ids if agents[a].quartier == q2])
        liens.add((min(u, v), max(u, v)))
    for a in agents.values():
        a.voisins = []
    for u, v in sorted(liens):
        agents[u].voisins.append(v)
        agents[v].voisins.append(u)


def description(agents: dict[str, Agent], candidats: dict) -> dict:
    """Ce que la visualisation reçoit au démarrage (topic world.init)."""
    return {
        "largeur": LARGEUR, "hauteur": HAUTEUR,
        "quartiers": [{"nom": q, "x": c[0], "y": c[1]} for q, c in CENTRES.items()],
        "candidats": candidats,
        "agents": [{"id": a.id, "nom": a.nom, "role": a.role, "type": a.type, "modele": a.modele,
                    "quartier": a.quartier, "x": a.x, "y": a.y, "voisins": a.voisins,
                    "intention": a.intention} for a in agents.values()],
    }
