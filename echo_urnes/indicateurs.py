"""Indicateurs calculés PENDANT le run (exigences B2, A4, C6, E4).

Contexte commun (définition observable, exigence B1) = le récit dominant sur la candidate visée
et la confiance collective qui lui est accordée :
  1. version dominante : la version de la rumeur portée par le plus grand nombre d'habitants,
     et sa part dans la population ;
  2. confiance collective : la part d'habitants qui jugent la rumeur crédible (croyance >= 0.6).
Indice de récit commun IRC = part de la population portant la version dominante
                             x croyance moyenne de ces porteurs           (entre 0 et 1)
On dit qu'un récit commun a ÉMERGÉ quand IRC >= 0.20 (seuil choisi par le binôme, à discuter).
"""
from __future__ import annotations

from collections import Counter

from .agents import SEUIL_CONVAINCU
from .versions import SuiviVersions

SEUIL_EMERGENCE = 0.20


def calculer(agents: dict, suivi: SuiviVersions, compteurs: dict, jour: int, t_sim: float,
             dementi_emis: bool) -> dict:
    pop = len(agents) or 1
    res: dict = {"jour": jour, "t_sim": round(t_sim, 2)}
    for famille in ("R1", "R2"):
        informes = [a for a in agents.values() if famille in a.croyance]
        convaincus = [a for a in informes if a.croyance[famille] >= SEUIL_CONVAINCU]
        porteurs = Counter(a.version_portee[famille] for a in informes if famille in a.version_portee)
        dom, n_dom = (porteurs.most_common(1)[0] if porteurs else (None, 0))
        croy_dom = [a.croyance[famille] for a in informes if a.version_portee.get(famille) == dom]
        irc = (n_dom / pop) * (sum(croy_dom) / len(croy_dom) if croy_dom else 0.0)
        dists = [suivi.distance(v) or 0.0 for v, n in porteurs.items() for _ in range(n)]
        actives = list(porteurs)
        pre = "" if famille == "R1" else "r2_"
        res.update({
            f"{pre}part_informes": round(len(informes) / pop, 3),
            f"{pre}part_convaincus": round(len(convaincus) / pop, 3),
            f"{pre}croyance_moyenne": round(sum(a.croyance[famille] for a in informes) / len(informes), 3) if informes else 0.0,
            f"{pre}version_dominante": dom,
            f"{pre}part_version_dominante": round(n_dom / pop, 3),
            f"{pre}part_dominante_parmi_informes": round(n_dom / len(informes), 3) if informes else 0.0,
            f"{pre}irc": round(irc, 3),
            f"{pre}nb_versions_actives": len(actives),
            f"{pre}nb_versions_total": sum(1 for v in suivi.versions.values() if v.famille == famille),
            f"{pre}distance_moyenne": round(sum(dists) / len(dists), 3) if dists else 0.0,
            f"{pre}distance_max": round(max((suivi.distance(v) or 0.0) for v in actives), 3) if actives else 0.0,
        })
    res["emergence"] = res["irc"] >= SEUIL_EMERGENCE
    if res["part_informes"] == 0:
        res["etat_recit"] = "aucun"
    elif dementi_emis and res["part_convaincus"] < 0.15:
        res["etat_recit"] = "effondré"
    elif res["part_dominante_parmi_informes"] >= 0.6:
        res["etat_recit"] = "stabilisé"
    elif res["nb_versions_actives"] >= 3:
        res["etat_recit"] = "fragmenté"
    else:
        res["etat_recit"] = "en formation"
    intentions = Counter(a.intention for a in agents.values())
    res.update({
        "vote_marceau": round(intentions["Marceau"] / pop, 3),
        "vote_verdier": round(intentions["Verdier"] / pop, 3),
        "vote_indecis": round(intentions["indecis"] / pop, 3),
        "part_choix_arretes": round(sum(a.choix_definitif for a in agents.values()) / pop, 3),
    })
    n_llm = max(1, compteurs.get("decisions_llm", 0))
    res.update({
        "decisions_llm": compteurs.get("decisions_llm", 0),
        "incidents_hors_role": compteurs.get("hors_role", 0),
        "incidents_inexploitables": compteurs.get("inexploitable", 0),
        "incidents_sans_reponse": compteurs.get("sans_reponse", 0),
        "corrections_spontanees": compteurs.get("corrections_spontanees", 0),
        "taux_hors_role": round(compteurs.get("hors_role", 0) / n_llm, 3),
        "taux_correction_spontanee": round(compteurs.get("corrections_spontanees", 0) / n_llm, 3),
        "violations_temporelles": compteurs.get("violations_temporelles", 0),
        "messages": compteurs.get("messages", 0),
    })
    return res
