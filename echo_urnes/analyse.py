"""Analyse d'une campagne : tableaux, tests des hypothèses H1 à H4, validité de l'indicateur, coût.

Produit <campagne>/analyse/resultats.md et des figures PNG. Toutes les valeurs viennent des fichiers
des runs : rien n'est saisi à la main.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .config import RACINE

CONFIGS_ORDRE = ["temoin", "sans_dementi", "precoce", "tardif", "j7_commission", "j7_journaliste", "j7_candidat",
                 "async_j7_commission"]
LIBELLES = {"temoin": "Témoin (sans rumeur)", "sans_dementi": "Rumeur, sans démenti",
            "precoce": "Démenti précoce (J-10, commission)", "tardif": "Démenti tardif (J-1, commission)",
            "j7_commission": "Démenti J-7 commission", "j7_journaliste": "Démenti J-7 journaliste",
            "j7_candidat": "Démenti J-7 candidate", "async_j7_commission": "Démenti J-7 commission, asynchrone"}


# ---------------------------------------------------------------- chargement
def charger_runs(dossier: Path) -> list[dict]:
    runs = []
    for d in sorted(dossier.iterdir()):
        f = d / "resume.json"
        if not f.exists():
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        etiq = r["etiquette"]
        r["config"] = etiq.split("_", 1)[1] if etiq.startswith(("llm_", "baseline_")) else etiq
        r["famille"] = "baseline" if r["baseline"] else "llm"
        r["hist"] = [json.loads(l) for l in open(d / "indicateurs.jsonl", encoding="utf-8")] if (d / "indicateurs.jsonl").exists() else []
        r["dossier"] = d
        r["jours_emergence"] = len({h["jour"] for h in r["hist"] if h.get("emergence")})
        par_jour: dict[int, dict] = {}
        for h in r["hist"]:                           # une valeur par jour (dernière mesure du jour)
            par_jour[h["jour"]] = h
        r["hist_jour"] = [par_jour[j] for j in sorted(par_jour)]
        runs.append(r)
    return runs


def _moy(xs) -> str:
    xs = [x for x in xs if x is not None]
    if not xs:
        return "–"
    m, s = float(np.mean(xs)), float(np.std(xs, ddof=1)) if len(xs) > 1 else 0.0
    return f"{m:.2f} ± {s:.2f}"


def _pct(xs) -> str:
    xs = [x for x in xs if x is not None]
    if not xs:
        return "–"
    return f"{100 * np.mean(xs):.0f} % ± {100 * (np.std(xs, ddof=1) if len(xs) > 1 else 0):.0f}"


def bootstrap_diff(a: list[float], b: list[float], apparies: bool, n: int = 5000, graine: int = 0):
    """Différence de moyennes a - b et intervalle de confiance bootstrap à 95 %."""
    rng = np.random.default_rng(graine)
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) == 0 or len(b) == 0:
        return None
    if apparies and len(a) == len(b):
        d = a - b
        idx = rng.integers(0, len(d), size=(n, len(d)))
        boot = d[idx].mean(axis=1)
        return float(d.mean()), float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))
    ia = rng.integers(0, len(a), size=(n, len(a)))
    ib = rng.integers(0, len(b), size=(n, len(b)))
    boot = a[ia].mean(axis=1) - b[ib].mean(axis=1)
    return float(a.mean() - b.mean()), float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))


def _verdict(res, sens: str) -> str:
    """sens « negatif » : l'hypothèse prédit une différence < 0."""
    if res is None:
        return "non testable (runs manquants)"
    m, lo, hi = res
    if sens == "negatif":
        if hi < 0:
            return "**compatible avec l'hypothèse** (intervalle entièrement négatif)"
        if lo > 0:
            return "**contraire à l'hypothèse** (intervalle entièrement positif)"
    else:
        if lo > 0:
            return "**compatible avec l'hypothèse** (intervalle entièrement positif)"
        if hi < 0:
            return "**contraire à l'hypothèse** (intervalle entièrement négatif)"
    return "**non concluant** (l'intervalle contient 0 : la différence peut être due au hasard)"


def _fmt(res) -> str:
    return "–" if res is None else f"{res[0]:+.3f} [IC95 % {res[1]:+.3f} ; {res[2]:+.3f}]"


# ---------------------------------------------------------------- analyse
def analyser(dossier: str | Path) -> Path:
    dossier = Path(dossier)
    if not dossier.is_absolute():
        dossier = RACINE / dossier
    runs = charger_runs(dossier)
    if not runs:
        raise FileNotFoundError(f"Aucun run terminé dans {dossier}")
    sortie = dossier / "analyse"
    sortie.mkdir(exist_ok=True)

    groupes: dict[tuple[str, str], list[dict]] = {}
    for r in runs:
        groupes.setdefault((r["famille"], r["config"]), []).append(r)
    configs = [c for c in CONFIGS_ORDRE if any(k[1] == c for k in groupes)] + \
              sorted({k[1] for k in groupes} - set(CONFIGS_ORDRE))
    fournisseurs = sorted({r["fournisseur"] for r in runs if not r["baseline"]})

    # écart d'intention de vote avec le témoin de même graine (même monde)
    temoin = {(r["famille"], r["mode"], r["graine"]): r for r in runs if r["config"] == "temoin"}
    for r in runs:
        t = temoin.get((r["famille"], r["mode"], r["graine"])) or temoin.get((r["famille"], "synchrone", r["graine"]))
        r["ecart_vote"] = (r["final"]["vote_marceau"] - t["final"]["vote_marceau"]) if t else None

    L: list[str] = []
    L.append(f"# Résultats de la campagne « {dossier.name} »\n")
    L.append(f"Fichier généré automatiquement par `python -m echo_urnes analyser` à partir de {len(runs)} runs. "
             "Ne pas modifier à la main : relancer l'analyse.\n")
    if "simule" in fournisseurs:
        L.append("> **ATTENTION : ces runs « LLM » ont été produits avec le fournisseur `simule` (gabarits de texte, "
                 "AUCUN modèle de langage).** Ils valident la chaîne technique, pas le comportement d'un LLM. "
                 "Relancer la campagne avec `--fournisseur ollama` (ou groq / gemini) avant de conclure sur H4.\n")
    L.append(f"Fournisseur(s) LLM : {', '.join(fournisseurs) or 'aucun'}.  Modèles : "
             + ", ".join(sorted({f'{k} = {v}' for r in runs for k, v in (r.get('modeles') or {}).items()})) + "\n")

    # ---- tableau principal
    L.append("## 1. Vue d'ensemble par configuration\n")
    L.append("Moyenne ± écart-type sur les runs (une graine = un monde différent). Convaincus = croyance ≥ 0.6.\n")
    L.append("| Famille | Configuration | Runs | Convaincus à J | Pic de convaincus | Versions créées | IRC max | Jours d'émergence | Marceau à J | Écart Marceau vs témoin |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for fam in ("llm", "baseline"):
        for c in configs:
            g = groupes.get((fam, c))
            if not g:
                continue
            L.append(f"| {'LLM' if fam == 'llm' else 'Règles'} | {LIBELLES.get(c, c)} | {len(g)} | "
                     f"{_pct([r['final']['part_convaincus'] for r in g])} | {_pct([r['max_part_convaincus'] for r in g])} | "
                     f"{_moy([r['final']['nb_versions_total'] for r in g])} | {_moy([r['max_irc'] for r in g])} | "
                     f"{_moy([r.get('jours_emergence', 0) for r in g])} | {_pct([r['final']['vote_marceau'] for r in g])} | "
                     f"{_moy([r['ecart_vote'] for r in g])} |")
    L.append("")

    # ---- hypothèses
    def valeurs(fam, c, cle):
        g = sorted(groupes.get((fam, c), []), key=lambda r: r["graine"])
        return [cle(r) for r in g], [r["graine"] for r in g]

    def comparer(fam, c1, c2, cle):
        a, ga = valeurs(fam, c1, cle)
        b, gb = valeurs(fam, c2, cle)
        if not a or not b:
            return None
        commun = sorted(set(ga) & set(gb))
        if len(commun) >= 2:
            a = [x for x, g in zip(a, ga) if g in commun]
            b = [x for x, g in zip(b, gb) if g in commun]
            return bootstrap_diff(a, b, apparies=True)
        return bootstrap_diff(a, b, apparies=False)

    conv = lambda r: r["final"]["part_convaincus"]
    ecart = lambda r: r["ecart_vote"] if r["ecart_vote"] is not None else np.nan
    L.append("## 2. Tests des hypothèses\n")
    L.append("Différence de moyennes et intervalle de confiance à 95 % par bootstrap (runs appariés par graine quand c'est possible). "
             "Avec 5 runs par configuration, seules les différences nettes sont détectables : un résultat « non concluant » n'est pas une preuve d'absence d'effet.\n")
    for fam in ("llm", "baseline"):
        nomfam = "agents LLM" if fam == "llm" else "baseline à règles"
        L.append(f"### Population : {nomfam}\n")
        h1 = comparer(fam, "precoce", "tardif", conv)
        h1v = comparer(fam, "precoce", "tardif", ecart)
        L.append(f"- **H1 (moment)** : convaincus à J, précoce − tardif = {_fmt(h1)} → {_verdict(h1, 'negatif')}. "
                 f"Effet sur l'écart de vote Marceau (précoce − tardif) = {_fmt(h1v)} → {_verdict(h1v, 'positif')}.")
        h2 = comparer(fam, "j7_journaliste", "j7_candidat", conv)
        L.append(f"- **H2 (émetteur)** : convaincus à J, journaliste − candidate = {_fmt(h2)} → {_verdict(h2, 'negatif')}.")
        h3 = comparer(fam, "async_j7_commission", "j7_commission", ecart)
        h3b = comparer(fam, "async_j7_commission", "j7_commission", lambda r: r["max_part_convaincus"])
        L.append(f"- **H3 (temps)** : écart de vote Marceau, asynchrone − synchrone = {_fmt(h3)} → {_verdict(h3, 'negatif')} ; "
                 f"pic de convaincus, asynchrone − synchrone = {_fmt(h3b)} → {_verdict(h3b, 'positif')}.")
        L.append("")
    L.append("### H4 : apport du LLM (LLM − règles, même configuration, même graine)\n")
    L.append("| Configuration | Versions créées | Convaincus à J | Écart Marceau vs témoin |")
    L.append("|---|---|---|---|")
    for c in configs:
        if (("llm", c) in groupes) and (("baseline", c) in groupes):
            def croise(cle):
                a = {r["graine"]: cle(r) for r in groupes[("llm", c)]}
                b = {r["graine"]: cle(r) for r in groupes[("baseline", c)]}
                com = sorted(set(a) & set(b))
                return bootstrap_diff([a[g] for g in com], [b[g] for g in com], apparies=True) if com else None
            L.append(f"| {LIBELLES.get(c, c)} | {_fmt(croise(lambda r: r['final']['nb_versions_total']))} | "
                     f"{_fmt(croise(conv))} | {_fmt(croise(ecart) if c != 'temoin' else None)} |")
    L.append("\nLa baseline relaie la rumeur mot pour mot : elle ne crée jamais de nouvelle version. "
             "Une différence de versions mesure donc directement la mutation du récit apportée par le LLM. "
             "Conclure que le LLM n'apporte rien sur le scrutin reste un résultat recevable s'il est démontré.\n")

    # ---- validité de l'indicateur (B3, Q2 du jury)
    L.append("## 3. Validité de l'indicateur d'émergence (exigence B3)\n")
    L.append("| Famille | Configuration | Runs avec émergence (IRC ≥ 0.20 au moins un jour) | Émergence encore présente à J |")
    L.append("|---|---|---|---|")
    for fam in ("llm", "baseline"):
        for c in configs:
            g = groupes.get((fam, c))
            if g:
                L.append(f"| {'LLM' if fam == 'llm' else 'Règles'} | {LIBELLES.get(c, c)} | "
                         f"{sum(r['emergence_pendant_run'] for r in g)} / {len(g)} | {sum(bool(r.get('emergence_finale')) for r in g)} / {len(g)} |")
    L.append("")
    placebo = controle_placebo([r for r in runs if r["config"] == "temoin" and not r["baseline"]])
    if placebo:
        L.append("**Contrôle « même modèle, phrases semblables »** : on applique le même suivi de versions aux messages "
                 "de campagne des runs témoins (aucune rumeur). Si l'indicateur ne mesurait que la ressemblance des phrases "
                 "produites par un même modèle, il trouverait là aussi un « récit dominant ».\n")
        L.append(f"- messages analysés : {placebo['messages']} ; groupes formés : {placebo['groupes']} ; "
                 f"part du plus grand groupe : {placebo['part_max']:.0%} des messages, portés par {placebo['part_agents']:.0%} des habitants.")
        L.append(f"- À comparer avec la part de la population portant la version dominante dans les runs avec rumeur "
                 f"(tableau 1). Un écart net plaide pour la validité de l'indicateur.\n")

    # ---- dérives LLM
    llm_runs = [r for r in runs if not r["baseline"]]
    if llm_runs:
        L.append("## 4. Dérives des agents LLM (exigence A4)\n")
        L.append("| Configuration | Décisions LLM | Sorties de rôle | Réponses inexploitables | Sans réponse | Corrections spontanées | Refus de relayer la rumeur | Revirements bloqués (choix arrêté) |")
        L.append("|---|---|---|---|---|---|---|---|")
        for c in configs:
            g = groupes.get(("llm", c))
            if not g:
                continue
            s = lambda k: sum(r["compteurs"].get(k, 0) for r in g)
            n = max(1, s("decisions_llm"))
            nr = max(1, s("decisions_llm_avec_rumeur"))
            L.append(f"| {LIBELLES.get(c, c)} | {s('decisions_llm')} | {s('hors_role')} ({s('hors_role') / n:.1%}) | "
                     f"{s('inexploitable')} ({s('inexploitable') / n:.1%}) | {s('sans_reponse')} | "
                     f"{s('corrections_spontanees')} ({s('corrections_spontanees') / n:.1%}) | "
                     f"{s('refus_relais')} / {s('decisions_llm_avec_rumeur')} ({s('refus_relais') / nr:.0%}) | {s('revirements_bloques')} |")
        L.append("\nUne correction spontanée = un agent LLM (hors porte-parole) dit que la rumeur est fausse sans avoir reçu "
                 "aucun démenti : c'est la signature de la posture « assistant prudent ».\n")

    # ---- temps
    L.append("## 5. Modèle de temps (exigences C3 à C6)\n")
    L.append("| Famille | Configuration | Mode | Violations de cohérence temporelle | Retard moyen de traitement (heures simulées) |")
    L.append("|---|---|---|---|---|")
    for (fam, c), g in sorted(groupes.items(), key=lambda kv: (kv[0][0] != "llm", configs.index(kv[0][1]) if kv[0][1] in configs else 99)):
        L.append(f"| {'LLM' if fam == 'llm' else 'Règles'} | {LIBELLES.get(c, c)} | {g[0]['mode']} | "
                 f"{sum(r['compteurs']['violations_temporelles'] for r in g)} | {_moy([r['compteurs']['retard_moyen_h'] for r in g])} |")
    L.append("")
    choix = [r["dementi"]["part_choix_arretes_au_dementi"] for r in runs if r["dementi"].get("part_choix_arretes_au_dementi") is not None]
    if choix:
        L.append(f"Part des habitants ayant déjà arrêté leur choix au moment du démenti : {_pct(choix)} (tous runs avec démenti).\n")

    # ---- coût
    L.append("## 6. Coût et sobriété (exigences E4, E5)\n")
    L.append("| Famille | Configuration | Appels LLM réels / run | Appels servis par le cache | Tokens / run | Latence LLM cumulée (s) | Durée du run (s) |")
    L.append("|---|---|---|---|---|---|---|")
    for fam in ("llm", "baseline"):
        for c in configs:
            g = groupes.get((fam, c))
            if g:
                L.append(f"| {'LLM' if fam == 'llm' else 'Règles'} | {LIBELLES.get(c, c)} | {_moy([r['cout']['appels_reels'] for r in g])} | "
                         f"{_moy([r['cout']['appels_cache'] for r in g])} | "
                         f"{_moy([r['cout']['tokens_entree'] + r['cout']['tokens_sortie'] for r in g])} | "
                         f"{_moy([r['cout']['latence_totale_s'] for r in g])} | {_moy([r['cout']['duree_s'] for r in g])} |")
    energies = [r["cout"].get("energie_kwh_codecarbon") for r in runs if r["cout"].get("energie_kwh_codecarbon")]
    if energies:
        L.append(f"\nÉnergie mesurée par CodeCarbon (machine locale) : {_moy([e * 1000 for e in energies])} Wh par run.")
    L.append("\nLecture : la baseline ne coûte aucun appel. Le gain du LLM (tableau H4) doit être mis en regard de ce coût.\n")

    # ---- B4 : variation marquée
    ex = exemple_basculement([r for r in runs if not r["baseline"] and r["config"] in ("sans_dementi", "tardif")])
    if ex:
        L.append("## 7. Ce qui précède une variation marquée de l'indicateur (exigence B4)\n")
        L.append(ex)

    figures(groupes, configs, runs, sortie)
    L.append("## 8. Figures\n")
    for f, titre in (("convaincus_par_jour.png", "Part de convaincus jour par jour"),
                     ("vote_marceau_par_jour.png", "Intention de vote Marceau jour par jour"),
                     ("versions_llm_vs_regles.png", "Versions créées : LLM contre règles"),
                     ("arbre_versions.png", "Arbre des versions d'un run")):
        if (sortie / f).exists():
            L.append(f"![{titre}]({f})\n")
    (sortie / "resultats.md").write_text("\n".join(L), encoding="utf-8")
    return sortie / "resultats.md"


def controle_placebo(runs_temoin: list[dict]) -> dict | None:
    from .embeddings import obtenir
    from .versions import SuiviVersions

    msgs_total, groupes, part_max, part_agents = 0, [], [], []
    for r in runs_temoin:
        cfg = json.loads((r["dossier"] / "config_utilisee.json").read_text(encoding="utf-8"))
        suivi = SuiviVersions(obtenir(cfg["embeddings"]["backend"], cfg["embeddings"]["modele"]),
                              float(cfg["embeddings"]["seuil_version"]))
        portes: dict[str, str] = {}
        compte: dict[str, int] = {}
        n = 0
        for l in open(r["dossier"] / "events.jsonl", encoding="utf-8"):
            e = json.loads(l)
            if e["topic"] != "message.sent" or e["donnees"]["type"] not in ("campagne", "article", "conversation"):
                continue
            d = e["donnees"]
            v, _, _ = suivi.rattacher("P", d["texte"], d["jour"])
            compte[v.id] = compte.get(v.id, 0) + 1
            portes[d["emetteur"]] = v.id
            n += 1
        if n:
            msgs_total += n
            groupes.append(len(compte))
            part_max.append(max(compte.values()) / n)
            top = max(compte, key=compte.get)
            part_agents.append(sum(1 for v in portes.values() if v == top) / r["population"])
    if not msgs_total:
        return None
    return {"messages": msgs_total, "groupes": int(np.mean(groupes)), "part_max": float(np.mean(part_max)),
            "part_agents": float(np.mean(part_agents))}


def exemple_basculement(runs: list[dict]) -> str | None:
    meilleur = None
    for r in runs:
        h = r["hist"]
        for a, b in zip(h, h[1:]):
            saut = b["part_convaincus"] - a["part_convaincus"]
            if meilleur is None or abs(saut) > abs(meilleur[0]):
                meilleur = (saut, r, b["jour"])
    if meilleur is None or abs(meilleur[0]) < 0.08:
        return None
    saut, r, jour = meilleur
    noms, msgs = {}, []
    for l in open(r["dossier"] / "events.jsonl", encoding="utf-8"):
        e = json.loads(l)
        if e["topic"] == "world.init":
            noms = {a["id"]: a["nom"] for a in e["donnees"]["agents"]}
        if e["topic"] == "message.sent" and jour - 1 <= e["jour"] <= jour and e["donnees"].get("famille") == "R1":
            msgs.append(e["donnees"])
    lignes = [f"Run `{r['run_id']}` : la part de convaincus varie de **{saut:+.0%}** au jour {jour} "
              f"(J-{14 - jour}). Messages sur la rumeur échangés la veille et le jour même :\n"]
    for m in msgs[:12]:
        lignes.append(f"- {noms.get(m['emetteur'], m['emetteur'])} ({m['type']}, {m.get('version') or 'sans version'}) : « {m['texte']} »")
    lignes.append("\nÀ commenter dans le rapport : quels messages (qui, quelle version, quel ton) expliquent ce basculement ?\n")
    return "\n".join(lignes)


def figures(groupes, configs, runs, sortie: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    couleurs = dict(zip(CONFIGS_ORDRE, ["#888888", "#d1495b", "#59cd90", "#e0a84f", "#3fa7d6", "#7f6fd6", "#ee6c9a", "#5bc0be"]))
    for cle, fichier, titre in (("part_convaincus", "convaincus_par_jour.png", "Part de convaincus"),
                                ("vote_marceau", "vote_marceau_par_jour.png", "Intention de vote Marceau")):
        fams = [f for f in ("llm", "baseline") if any(k[0] == f for k in groupes)]
        fig, axes = plt.subplots(1, len(fams), figsize=(6.5 * len(fams), 4.8), sharey=True, squeeze=False)
        for ax, fam in zip(axes[0], fams):
            for c in configs:
                g = groupes.get((fam, c))
                if not g:
                    continue
                n = min(len(r["hist_jour"]) for r in g)
                if n == 0:
                    continue
                m = np.array([[h[cle] for h in r["hist_jour"][:n]] for r in g])
                x = [h["jour"] for h in g[0]["hist_jour"][:n]]
                ax.plot(x, m.mean(0), label=LIBELLES.get(c, c), color=couleurs.get(c), lw=2)
                ax.fill_between(x, m.min(0), m.max(0), color=couleurs.get(c), alpha=0.12)
            ax.set_title(f"{titre} - {'agents LLM' if fam == 'llm' else 'baseline à règles'}")
            ax.set_xlabel("jour simulé (0 = J-14)")
            ax.grid(alpha=0.3)
        axes[0][0].set_ylabel("part de la population")
        poignees, etiquettes = axes[0][0].get_legend_handles_labels()
        fig.legend(poignees, etiquettes, loc="lower center", ncol=4, fontsize=8, frameon=False)
        fig.tight_layout(rect=(0, 0.12, 1, 1))
        fig.savefig(sortie / fichier, dpi=130)
        plt.close(fig)

    cs = [c for c in configs if ("llm", c) in groupes and ("baseline", c) in groupes and c != "temoin"]
    if cs:
        fig, ax = plt.subplots(figsize=(8, 4))
        x = np.arange(len(cs))
        for i, fam in enumerate(("llm", "baseline")):
            ax.bar(x + (i - 0.5) * 0.38, [np.mean([r["final"]["nb_versions_total"] for r in groupes[(fam, c)]]) for c in cs],
                   width=0.38, label="LLM" if fam == "llm" else "Règles", color="#d1495b" if fam == "llm" else "#888888")
        ax.set_xticks(x, [LIBELLES.get(c, c) for c in cs], rotation=20, ha="right", fontsize=8)
        ax.set_ylabel("versions de la rumeur créées")
        ax.legend()
        fig.tight_layout()
        fig.savefig(sortie / "versions_llm_vs_regles.png", dpi=130)
        plt.close(fig)

    cand = [r for r in runs if not r["baseline"] and r["config"] == "sans_dementi"] or [r for r in runs if not r["baseline"]]
    if cand:
        r = max(cand, key=lambda r: len(r["versions"]))
        vs = [v for v in r["versions"] if v["famille"] == "R1"]
        if len(vs) > 1:
            fig, ax = plt.subplots(figsize=(13, max(3, 0.45 * len(vs))))
            y = {v["id"]: i for i, v in enumerate(vs)}
            for v in vs:
                if v["parent"] in y:
                    p = next(p for p in vs if p["id"] == v["parent"])
                    ax.plot([p["jour"], v["jour"]], [y[p["id"]], y[v["id"]]], color="#999", lw=1)
            sc = ax.scatter([v["jour"] for v in vs], [y[v["id"]] for v in vs], c=[v["distance_origine"] for v in vs],
                            cmap="magma_r", vmin=0, vmax=1, s=80, zorder=3)
            for v in vs:
                ax.annotate(f"{v['id']} : {v['texte'][:80]}", (v["jour"], y[v["id"]]), xytext=(8, -3),
                            textcoords="offset points", fontsize=7)
            ax.set_yticks([])
            ax.set_xlim(-0.5, max(v["jour"] for v in vs) + 7)
            ax.set_xlabel("jour d'apparition (0 = J-14)")
            ax.set_title(f"Arbre des versions de la rumeur ({r['run_id']})")
            fig.colorbar(sc, ax=ax, label="distance à la version d'origine")
            fig.tight_layout()
            fig.savefig(sortie / "arbre_versions.png", dpi=130)
            plt.close(fig)
