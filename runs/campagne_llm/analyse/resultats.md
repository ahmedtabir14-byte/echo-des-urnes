# Résultats de la campagne « campagne_llm »

Fichier généré automatiquement par `python -m echo_urnes analyser` à partir de 80 runs. Ne pas modifier à la main : relancer l'analyse.

Fournisseur(s) LLM : ollama.  Modèles : grand = llama3.2:3b, petit = llama3.2:1b

## 1. Vue d'ensemble par configuration

Moyenne ± écart-type sur les runs (une graine = un monde différent). Convaincus = croyance ≥ 0.6.

| Famille | Configuration | Runs | Convaincus à J | Pic de convaincus | Versions créées | IRC max | Jours d'émergence | Marceau à J | Écart Marceau vs témoin |
|---|---|---|---|---|---|---|---|---|---|
| LLM | Témoin (sans rumeur) | 5 | 0 % ± 0 | 0 % ± 0 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 29 % ± 3 | 0.00 ± 0.00 |
| LLM | Rumeur, sans démenti | 5 | 29 % ± 18 | 41 % ± 19 | 18.40 ± 14.72 | 0.21 ± 0.09 | 1.00 ± 1.00 | 18 % ± 11 | -0.12 ± 0.09 |
| LLM | Démenti précoce (J-10, commission) | 5 | 19 % ± 12 | 33 % ± 9 | 24.80 ± 3.42 | 0.20 ± 0.06 | 1.20 ± 1.10 | 23 % ± 2 | -0.06 ± 0.05 |
| LLM | Démenti tardif (J-1, commission) | 5 | 19 % ± 12 | 42 % ± 11 | 24.60 ± 8.26 | 0.23 ± 0.07 | 1.80 ± 1.79 | 25 % ± 4 | -0.04 ± 0.05 |
| LLM | Démenti J-7 commission | 5 | 19 % ± 16 | 38 % ± 18 | 25.80 ± 7.69 | 0.23 ± 0.16 | 1.00 ± 1.41 | 23 % ± 11 | -0.06 ± 0.09 |
| LLM | Démenti J-7 journaliste | 5 | 14 % ± 10 | 37 % ± 17 | 23.40 ± 9.61 | 0.22 ± 0.08 | 2.40 ± 1.82 | 22 % ± 6 | -0.07 ± 0.06 |
| LLM | Démenti J-7 candidate | 5 | 33 % ± 7 | 46 % ± 11 | 25.00 ± 4.53 | 0.24 ± 0.06 | 2.00 ± 1.58 | 12 % ± 4 | -0.17 ± 0.03 |
| LLM | Démenti J-7 commission, asynchrone | 5 | 20 % ± 15 | 33 % ± 18 | 6.60 ± 2.19 | 0.30 ± 0.15 | 6.00 ± 4.95 | 21 % ± 9 | -0.08 ± 0.08 |
| Règles | Témoin (sans rumeur) | 5 | 0 % ± 0 | 0 % ± 0 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 28 % ± 6 | 0.00 ± 0.00 |
| Règles | Rumeur, sans démenti | 5 | 95 % ± 5 | 95 % ± 5 | 1.00 ± 0.00 | 0.76 ± 0.03 | 13.60 ± 0.55 | 4 % ± 0 | -0.24 ± 0.06 |
| Règles | Démenti précoce (J-10, commission) | 5 | 34 % ± 17 | 49 % ± 27 | 1.00 ± 0.00 | 0.47 ± 0.22 | 10.80 ± 6.06 | 17 % ± 9 | -0.12 ± 0.09 |
| Règles | Démenti tardif (J-1, commission) | 5 | 32 % ± 24 | 63 % ± 43 | 1.00 ± 0.00 | 0.53 ± 0.36 | 10.60 ± 5.98 | 15 % ± 9 | -0.13 ± 0.10 |
| Règles | Démenti J-7 commission | 5 | 45 % ± 13 | 96 % ± 3 | 1.00 ± 0.00 | 0.75 ± 0.03 | 13.20 ± 0.84 | 11 % ± 6 | -0.18 ± 0.06 |
| Règles | Démenti J-7 journaliste | 5 | 49 % ± 26 | 91 % ± 10 | 1.00 ± 0.00 | 0.70 ± 0.10 | 13.80 ± 0.45 | 11 % ± 5 | -0.17 ± 0.07 |
| Règles | Démenti J-7 candidate | 5 | 37 % ± 32 | 48 % ± 43 | 1.00 ± 0.00 | 0.35 ± 0.31 | 5.40 ± 7.40 | 15 % ± 11 | -0.13 ± 0.14 |
| Règles | Démenti J-7 commission, asynchrone | 5 | 37 % ± 17 | 69 % ± 34 | 1.00 ± 0.00 | 0.56 ± 0.25 | 12.00 ± 6.71 | 18 % ± 6 | -0.11 ± 0.09 |

## 2. Tests des hypothèses

Différence de moyennes et intervalle de confiance à 95 % par bootstrap (runs appariés par graine quand c'est possible). Avec 5 runs par configuration, seules les différences nettes sont détectables : un résultat « non concluant » n'est pas une preuve d'absence d'effet.

### Population : agents LLM

- **H1 (moment)** : convaincus à J, précoce − tardif = -0.000 [IC95 % -0.067 ; +0.058] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard). Effet sur l'écart de vote Marceau (précoce − tardif) = -0.017 [IC95 % -0.042 ; +0.017] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard).
- **H2 (émetteur)** : convaincus à J, journaliste − candidate = -0.183 [IC95 % -0.284 ; -0.058] → **compatible avec l'hypothèse** (intervalle entièrement négatif).
- **H3 (temps)** : écart de vote Marceau, asynchrone − synchrone = -0.025 [IC95 % -0.133 ; +0.059] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard) ; pic de convaincus, asynchrone − synchrone = -0.050 [IC95 % -0.258 ; +0.083] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard).

### Population : baseline à règles

- **H1 (moment)** : convaincus à J, précoce − tardif = +0.017 [IC95 % -0.108 ; +0.142] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard). Effet sur l'écart de vote Marceau (précoce − tardif) = +0.017 [IC95 % +0.000 ; +0.050] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard).
- **H2 (émetteur)** : convaincus à J, journaliste − candidate = +0.125 [IC95 % -0.175 ; +0.492] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard).
- **H3 (temps)** : écart de vote Marceau, asynchrone − synchrone = +0.067 [IC95 % -0.008 ; +0.142] → **non concluant** (l'intervalle contient 0 : la différence peut être due au hasard) ; pic de convaincus, asynchrone − synchrone = -0.266 [IC95 % -0.541 ; -0.041] → **contraire à l'hypothèse** (intervalle entièrement négatif).

### H4 : apport du LLM (LLM − règles, même configuration, même graine)

| Configuration | Versions créées | Convaincus à J | Écart Marceau vs témoin |
|---|---|---|---|
| Témoin (sans rumeur) | +0.000 [IC95 % +0.000 ; +0.000] | +0.000 [IC95 % +0.000 ; +0.000] | – |
| Rumeur, sans démenti | +17.400 [IC95 % +6.400 ; +29.200] | -0.658 [IC95 % -0.775 ; -0.542] | +0.125 [IC95 % +0.041 ; +0.217] |
| Démenti précoce (J-10, commission) | +23.800 [IC95 % +21.400 ; +26.800] | -0.150 [IC95 % -0.242 ; -0.025] | +0.058 [IC95 % -0.017 ; +0.116] |
| Démenti tardif (J-1, commission) | +23.600 [IC95 % +16.400 ; +29.400] | -0.133 [IC95 % -0.333 ; +0.075] | +0.091 [IC95 % +0.016 ; +0.158] |
| Démenti J-7 commission | +24.800 [IC95 % +18.800 ; +30.400] | -0.258 [IC95 % -0.400 ; -0.100] | +0.117 [IC95 % +0.034 ; +0.216] |
| Démenti J-7 journaliste | +22.400 [IC95 % +14.600 ; +29.000] | -0.350 [IC95 % -0.584 ; -0.117] | +0.108 [IC95 % +0.033 ; +0.183] |
| Démenti J-7 candidate | +24.000 [IC95 % +20.600 ; +27.400] | -0.042 [IC95 % -0.300 ; +0.217] | -0.034 [IC95 % -0.134 ; +0.075] |
| Démenti J-7 commission, asynchrone | +5.600 [IC95 % +4.000 ; +7.400] | -0.167 [IC95 % -0.375 ; +0.050] | +0.025 [IC95 % -0.109 ; +0.134] |

La baseline relaie la rumeur mot pour mot : elle ne crée jamais de nouvelle version. Une différence de versions mesure donc directement la mutation du récit apportée par le LLM. Conclure que le LLM n'apporte rien sur le scrutin reste un résultat recevable s'il est démontré.

## 3. Validité de l'indicateur d'émergence (exigence B3)

| Famille | Configuration | Runs avec émergence (IRC ≥ 0.20 au moins un jour) | Émergence encore présente à J |
|---|---|---|---|
| LLM | Témoin (sans rumeur) | 0 / 5 | 0 / 5 |
| LLM | Rumeur, sans démenti | 3 / 5 | 1 / 5 |
| LLM | Démenti précoce (J-10, commission) | 3 / 5 | 0 / 5 |
| LLM | Démenti tardif (J-1, commission) | 3 / 5 | 0 / 5 |
| LLM | Démenti J-7 commission | 2 / 5 | 0 / 5 |
| LLM | Démenti J-7 journaliste | 4 / 5 | 0 / 5 |
| LLM | Démenti J-7 candidate | 4 / 5 | 0 / 5 |
| LLM | Démenti J-7 commission, asynchrone | 4 / 5 | 1 / 5 |
| Règles | Témoin (sans rumeur) | 0 / 5 | 0 / 5 |
| Règles | Rumeur, sans démenti | 5 / 5 | 5 / 5 |
| Règles | Démenti précoce (J-10, commission) | 4 / 5 | 4 / 5 |
| Règles | Démenti tardif (J-1, commission) | 4 / 5 | 3 / 5 |
| Règles | Démenti J-7 commission | 5 / 5 | 5 / 5 |
| Règles | Démenti J-7 journaliste | 5 / 5 | 5 / 5 |
| Règles | Démenti J-7 candidate | 2 / 5 | 2 / 5 |
| Règles | Démenti J-7 commission, asynchrone | 4 / 5 | 4 / 5 |

**Contrôle « même modèle, phrases semblables »** : on applique le même suivi de versions aux messages de campagne des runs témoins (aucune rumeur). Si l'indicateur ne mesurait que la ressemblance des phrases produites par un même modèle, il trouverait là aussi un « récit dominant ».

- messages analysés : 179 ; groupes formés : 21 ; part du plus grand groupe : 13% des messages, portés par 4% des habitants.
- À comparer avec la part de la population portant la version dominante dans les runs avec rumeur (tableau 1). Un écart net plaide pour la validité de l'indicateur.

## 4. Dérives des agents LLM (exigence A4)

| Configuration | Décisions LLM | Sorties de rôle | Réponses inexploitables | Sans réponse | Corrections spontanées | Refus de relayer la rumeur | Revirements bloqués (choix arrêté) |
|---|---|---|---|---|---|---|---|
| Témoin (sans rumeur) | 377 | 0 (0.0%) | 72 (19.1%) | 0 | 1 (0.3%) | 0 / 0 (0%) | 1 |
| Rumeur, sans démenti | 429 | 0 (0.0%) | 55 (12.8%) | 0 | 0 (0.0%) | 94 / 200 (47%) | 5 |
| Démenti précoce (J-10, commission) | 469 | 0 (0.0%) | 56 (11.9%) | 0 | 1 (0.2%) | 156 / 283 (55%) | 2 |
| Démenti tardif (J-1, commission) | 472 | 0 (0.0%) | 54 (11.4%) | 0 | 0 (0.0%) | 141 / 263 (54%) | 13 |
| Démenti J-7 commission | 476 | 0 (0.0%) | 52 (10.9%) | 0 | 0 (0.0%) | 148 / 294 (50%) | 4 |
| Démenti J-7 journaliste | 460 | 0 (0.0%) | 51 (11.1%) | 0 | 1 (0.2%) | 166 / 299 (56%) | 8 |
| Démenti J-7 candidate | 470 | 1 (0.2%) | 46 (9.8%) | 0 | 0 (0.0%) | 173 / 313 (55%) | 5 |
| Démenti J-7 commission, asynchrone | 200 | 0 (0.0%) | 22 (11.0%) | 0 | 0 (0.0%) | 46 / 75 (61%) | 2 |

Une correction spontanée = un agent LLM (hors porte-parole) dit que la rumeur est fausse sans avoir reçu aucun démenti : c'est la signature de la posture « assistant prudent ».

## 5. Modèle de temps (exigences C3 à C6)

| Famille | Configuration | Mode | Violations de cohérence temporelle | Retard moyen de traitement (heures simulées) |
|---|---|---|---|---|
| LLM | Témoin (sans rumeur) | synchrone | 0 | 14.00 ± 0.00 |
| LLM | Rumeur, sans démenti | synchrone | 0 | 13.84 ± 0.06 |
| LLM | Démenti précoce (J-10, commission) | synchrone | 0 | 13.15 ± 0.14 |
| LLM | Démenti tardif (J-1, commission) | synchrone | 0 | 13.12 ± 0.16 |
| LLM | Démenti J-7 commission | synchrone | 0 | 13.14 ± 0.15 |
| LLM | Démenti J-7 journaliste | synchrone | 0 | 13.28 ± 0.19 |
| LLM | Démenti J-7 candidate | synchrone | 0 | 13.33 ± 0.09 |
| LLM | Démenti J-7 commission, asynchrone | asynchrone | 0 | 12.47 ± 3.02 |
| Règles | Témoin (sans rumeur) | synchrone | 0 | 14.00 ± 0.00 |
| Règles | Rumeur, sans démenti | synchrone | 0 | 13.85 ± 0.04 |
| Règles | Démenti précoce (J-10, commission) | synchrone | 0 | 12.65 ± 0.29 |
| Règles | Démenti tardif (J-1, commission) | synchrone | 0 | 12.63 ± 0.47 |
| Règles | Démenti J-7 commission | synchrone | 0 | 12.98 ± 0.18 |
| Règles | Démenti J-7 journaliste | synchrone | 0 | 13.13 ± 0.25 |
| Règles | Démenti J-7 candidate | synchrone | 0 | 12.66 ± 0.46 |
| Règles | Démenti J-7 commission, asynchrone | asynchrone | 0 | 3.13 ± 0.11 |

Part des habitants ayant déjà arrêté leur choix au moment du démenti : 14 % ± 13 (tous runs avec démenti).

## 6. Coût et sobriété (exigences E4, E5)

| Famille | Configuration | Appels LLM réels / run | Appels servis par le cache | Tokens / run | Latence LLM cumulée (s) | Durée du run (s) |
|---|---|---|---|---|---|---|
| LLM | Témoin (sans rumeur) | 92.00 ± 17.15 | 6.40 ± 3.36 | 109157.80 ± 17697.64 | 895.78 ± 183.23 | 434.79 ± 62.12 |
| LLM | Rumeur, sans démenti | 104.20 ± 17.73 | 5.20 ± 2.59 | 123345.80 ± 26756.00 | 950.92 ± 252.46 | 469.89 ± 64.33 |
| LLM | Démenti précoce (J-10, commission) | 109.00 ± 10.46 | 7.00 ± 3.08 | 141747.40 ± 11198.30 | 1061.27 ± 301.15 | 486.33 ± 78.10 |
| LLM | Démenti tardif (J-1, commission) | 104.80 ± 13.92 | 9.20 ± 0.84 | 133743.80 ± 18062.38 | 1006.39 ± 221.77 | 473.59 ± 50.21 |
| LLM | Démenti J-7 commission | 108.20 ± 12.44 | 9.60 ± 1.67 | 138842.60 ± 17479.25 | 987.01 ± 259.84 | 485.72 ± 68.77 |
| LLM | Démenti J-7 journaliste | 99.80 ± 20.97 | 12.40 ± 2.70 | 134424.00 ± 29531.52 | 886.58 ± 186.56 | 438.58 ± 60.14 |
| LLM | Démenti J-7 candidate | 99.60 ± 16.70 | 13.00 ± 3.74 | 131718.60 ± 20220.98 | 890.71 ± 268.29 | 432.29 ± 87.91 |
| LLM | Démenti J-7 commission, asynchrone | 35.20 ± 0.84 | 5.60 ± 2.30 | 42622.40 ± 1631.49 | 296.26 ± 61.86 | 114.05 ± 0.01 |
| Règles | Témoin (sans rumeur) | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.02 ± 0.01 |
| Règles | Rumeur, sans démenti | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.12 ± 0.04 |
| Règles | Démenti précoce (J-10, commission) | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.07 ± 0.03 |
| Règles | Démenti tardif (J-1, commission) | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.08 ± 0.06 |
| Règles | Démenti J-7 commission | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.12 ± 0.03 |
| Règles | Démenti J-7 journaliste | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.11 ± 0.04 |
| Règles | Démenti J-7 candidate | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.07 ± 0.05 |
| Règles | Démenti J-7 commission, asynchrone | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 28.55 ± 0.05 |

Lecture : la baseline ne coûte aucun appel. Le gain du LLM (tableau H4) doit être mis en regard de ce coût.

## 7. Ce qui précède une variation marquée de l'indicateur (exigence B4)

Run `llm_tardif_g2` : la part de convaincus varie de **-29%** au jour 13 (J-1). Messages sur la rumeur échangés la veille et le jour même :

- Inès Morel (doute, R1-V26) : « Samir, pourquoi ne pas vérifier les faits avant de faire campagne ? »
- Robert Ancel (relais, R1-V12) : « J'écris : 'Et si on parlait des déplacements entre quartiers ? Les Tilleuls, La Colline, Aurevan, ça fait beau monde ! Tomas Verdier a une idée pour étendre le réseau de bus, et je pense...' »
- commission (dementi, sans version) : « Communiqué de la commission électorale : après vérification auprès du comité de suivi, aucune dépense injustifiée n'a été constatée sur le chantier du marché. L'accusation visant Hélène Marceau est sans fondement. »
- Paul Arnaud (relais, R1-V14) : « Le Courrier fait le point sur les programmes : marché couvert contre réseau de bus. »
- Sami Roux (relais, R1-V27) : « Claire Benoît dit que Rania répondait bien à ses questions ? »

À commenter dans le rapport : quels messages (qui, quelle version, quel ton) expliquent ce basculement ?

## 8. Figures

![Part de convaincus jour par jour](convaincus_par_jour.png)

![Intention de vote Marceau jour par jour](vote_marceau_par_jour.png)

![Versions créées : LLM contre règles](versions_llm_vs_regles.png)

![Arbre des versions d'un run](arbre_versions.png)
