# Écho des urnes : rumeurs, désinformation et intentions de vote

**Rapport hybride (technique, scientifique, sobriété)** · Projet « Mondes vivants » · EIGSI Casablanca · 5A IA & Big Data
Binôme : [noms à compléter]

> Tous les chiffres de ce rapport viennent de `runs/campagne_llm/analyse/resultats.md`, généré automatiquement par
> `python -m echo_urnes analyser runs/campagne_llm` (80 runs, Ollama en local : llama3.2:3b comme grand modèle,
> llama3.2:1b comme petit modèle).

---

## 1. Problématique

Dans un monde simulé, à partir de quand une rumeur diffusée avant un scrutin devient-elle un récit partagé, comment
se transforme-t-elle en circulant, et dans quelle mesure modifie-t-elle les intentions de vote ? Quels démentis la
contiennent le mieux ?

Ce projet n'est pas une étude de sciences sociales : il ne prétend rien sur les élections réelles. Il étudie un monde
fictif et évalue ce que des agents LLM apportent par rapport à un modèle à règles.

## 2. Le monde simulé

- **Aurevan** : ville fictive, trois quartiers (Centre-Halles, Les Tilleuls, La Colline), un marché couvert, une
  messagerie de voisinage, un journal local (*Le Courrier d'Aurevan*).
- **Scrutin** à J (14 jours simulés). Hélène Marceau (rénovation du marché couvert) contre Tomas Verdier (extension du
  réseau de bus). Aucun pays, parti, religion ou clivage réel.
- **Rumeur d'origine** (J-14, 7 h) : un message anonyme, envoyé à 3 habitants tirés au sort, affirme qu'Hélène Marceau
  « aurait détourné une partie du budget de rénovation du marché couvert ».
- **Corpus fictif** (`data/corpus.yaml`, 14 documents) : programmes, compte rendu du conseil municipal (les paiements
  sont signés par les services techniques), audit du chantier (dépassement de 8 % expliqué), articles, archives de la
  messagerie (fausse alerte de l'école), vieille affaire municipale classée.

### Population hybride (24 habitants par défaut, paramétrable au lancement)

| Profil | Type | Justification |
|---|---|---|
| Journaliste, porte-parole de Marceau, militant pour Verdier | LLM, grand modèle | Jugement de source, rédaction de démentis, rôle d'influence |
| 2 parents, retraité méfiant, étudiante vérificatrice, commerçant, 2 indécis | LLM, petit modèle | Réactions variées à moindre coût, profils contrastés |
| 14 électeurs passifs | Agents à règles | Moins d'appels, relais simples |
| Commission électorale | Scénarisée | Communiqués à des moments contrôlés |

Chaque profil a cinq paramètres (confiance envers les institutions, tendance à relayer, à vérifier, intérêt pour le
scrutin, préférence initiale). L'attribution des modèles repose sur le rôle, jamais sur une catégorie sociale.
Le réseau de voisinage est dense dans un quartier et relié aux autres par quelques ponts ; le journal touche environ
60 % de la ville.

## 3. Contexte commun et indicateurs

**Définition observable (B1).** Le contexte commun est le récit dominant sur la candidate visée et la confiance
collective qui lui est accordée :
1. **version dominante** : la version de la rumeur portée par le plus grand nombre d'habitants, et sa part dans la
   population ;
2. **confiance collective** : la part d'habitants qui jugent la rumeur crédible (croyance ≥ 0,6, « convaincus »).

**Indice de récit commun** : IRC = (part de la population portant la version dominante) × (croyance moyenne de ces
porteurs). On parle d'émergence quand IRC ≥ 0,20. État du récit : *en formation*, *stabilisé* (la version dominante
regroupe ≥ 60 % des informés), *fragmenté* (≥ 3 versions actives), *effondré* (après un démenti, < 15 % de convaincus).

**Mutation du récit.** Chaque message porteur de la rumeur est comparé aux versions connues (similarité cosinus des
embeddings). Au-dessus de 0,55, il rejoint la version la plus proche ; sinon il crée une nouvelle version, dont le
parent est la version du message auquel il répond. On obtient un **arbre des versions** et, pour chacune, sa distance
au message d'origine.

| Indicateur | Ce qu'il mesure | Exigence |
|---|---|---|
| Nombre de versions, distance à l'origine | Mutation du récit | B1, B2 |
| Part de la version dominante, part de convaincus, IRC | Émergence d'un contexte commun | B2, B3 |
| Écart d'intention de vote avec le témoin de même graine | Impact sur le scrutin | E1, E2 |
| Sorties de rôle, réponses inexploitables, corrections spontanées, refus de relayer | Dérives du LLM | A4 |
| Violations de cohérence temporelle, retard de traitement | Rigueur du modèle de temps | C6 |
| Appels, tokens, latence, durée (énergie avec CodeCarbon) | Coût et sobriété | E4, E5 |

Les indicateurs sont calculés pendant le run, publiés sur Kafka (`indicators.computed`) et affichés à côté de la
scène Godot.

## 4. Architecture

```
            ┌──────────────── config/*.yaml, data/corpus.yaml ────────────────┐
            ▼                                                                 │
  ┌─────────────────────┐  prompts + RAG   ┌──────────────────────────────┐   │
  │ Simulation (asyncio)│ ───────────────▶ │ Routeur LLM : débit, reprises,│   │
  │ horloge, scénario,  │ ◀─────────────── │ cache, compteurs ; Ollama /   │   │
  │ agents LLM + règles,│   JSON validé    │ Groq / Gemini / simulé        │   │
  │ versions, indicat.  │                  └──────────────────────────────┘   │
  └─────────┬───────────┘                                                     │
            │ événements (t_sim + t_traitement)                               │
            ▼                                                                 │
  ┌─────────────────────┐   consomme   ┌──────────────────────┐  WebSocket  ┌─────────┐
  │ Apache Kafka (KRaft)│ ───────────▶ │ Passerelle FastAPI   │ ──────────▶ │ Godot 4 │
  │ 13 topics           │ ◀─────────── │ (instantané + flux)  │ ◀────────── │ scène,  │
  └─────────┬───────────┘ event.injected└──────────────────────┘  commandes  │ inspect.│
            │                                                                └─────────┘
            ▼
  runs/<run>/events.jsonl (journal complet, réponses brutes LLM) → rejeu sans LLM, analyse
```

| Couche | Choix | Raison |
|---|---|---|
| Agents et orchestration | Python 3, asyncio, boucle agent écrite par nous | Contrôle total du temps et des décisions |
| LLM | Routeur compatible OpenAI : Ollama (local), Groq, Gemini, OpenRouter | Gratuit ; un seul code pour tous les fournisseurs |
| Flux d'événements | Kafka (KRaft, Docker Compose), schémas Pydantic versionnés, topic `dead.letter` | Exigence C1 ; découplage simulation / visualisation |
| État courant | En mémoire (processus de simulation) | Redis inutile pour 24 agents |
| Historique | `events.jsonl`, `resume.json`, `indicateurs.jsonl` par run | Simple, lisible, rejouable |
| RAG | Recherche vectorielle en mémoire, embeddings locaux | 14 documents : une base vectorielle externe n'apporte rien |
| Visualisation | Godot 4, passerelle WebSocket FastAPI ; page web de secours | Exigence ; robustesse de la démo |
| Sobriété | Compteurs d'appels, tokens, latence ; CodeCarbon optionnel | E4, E5 |

**Contrat d'événements.** Enveloppe commune : `schema_version`, `id`, `topic`, `run_id`, `t_sim` (heures simulées),
`jour`, `t_traitement` (secondes réelles), `donnees`. Granularité : un événement = un fait élémentaire (un message
envoyé, une croyance qui change, une décision avec sa réponse brute), jamais un état complet du monde, sauf
`world.init`. La clé Kafka est l'identifiant du run : l'ordre est garanti à l'intérieur d'un run.

**Robustesse (A4).** Réponse non JSON ou non conforme : une seconde demande, puis l'agent décide selon les règles pour
ce tour (incident `inexploitable`). Pas de réponse (quota, panne) : reprises avec attente, puis règles (incident
`sans_reponse`). Sortie de rôle détectée (« en tant qu'IA… ») : le message n'est pas diffusé (incident `hors_role`).
Tous les incidents sont comptés et publiés sur `dead.letter`.

**Rejouabilité.** Tout run peut être rejoué sans LLM à partir de son journal (`python -m echo_urnes rejouer`). En
mode synchrone, relancer un run avec la même graine ne refait aucun appel grâce au cache.

## 5. Modèle de temps

- Horloge simulée de J-14 à J. Chaque événement porte son moment simulé et son moment de traitement réel.
- **Synchrone** : un pas par jour. Tous les agents lisent leurs messages à 8 h, décident « en même temps », leurs
  messages partent à 18 h et sont lus le lendemain.
- **Asynchrone** : l'heure simulée avance avec le temps réel (`secondes_par_jour`). Chaque agent se réveille à son
  rythme (toutes les ~6 h simulées) ; un LLM lent voit le monde avancer pendant qu'il réfléchit ; ses messages sont
  datés du moment où il a fini.
- **Cohérence** : un agent ne lit que les messages datés d'avant le début de sa décision ; toute violation est
  détectée et comptée. Le retard moyen entre l'émission d'un message et son traitement est mesuré.
- **Choix arrêté** : un habitant peut déclarer son vote définitif ; son intention ne bouge plus ensuite. On mesure la
  part de choix arrêtés au moment du démenti (question propre au sujet).

## 6. Protocole expérimental

**Hypothèses (formulées avant les mesures)**
- **H1 (moment)** : un démenti de la commission avant J-7 (ici J-10) réduit la part de convaincus par rapport à un
  démenti la veille du vote (J-1).
- **H2 (émetteur)** : un démenti du journaliste est plus efficace qu'un démenti de la candidate.
- **H3 (temps)** : en asynchrone, les agents rapides propagent la rumeur avant le démenti, ce qui renforce son effet.
- **H4 (apport du LLM)** : la mutation du récit et le jugement de la source, absents du modèle à règles, changent le
  résultat de façon mesurable. Conclure que le LLM n'apporte rien serait recevable s'il est démontré.

**Configurations (8)** : témoin sans rumeur ; rumeur sans démenti ; démenti de la commission à J-10 (précoce) et à
J-1 (tardif) ; démenti à J-7 par la commission, la journaliste ou la candidate ; démenti de la commission à J-7 en
mode asynchrone. Toutes en synchrone sauf la dernière.
**Modèles** : Ollama en local sur un PC portable (RTX 3050). Le modèle 7B prévu au départ ne tenait pas en mémoire
avec un second modèle : grand modèle = llama3.2:3b (journaliste, porte-parole, militant), petit modèle = llama3.2:1b
(7 habitants). Ollama charge un seul modèle à la fois, avec au plus 20 requêtes par minute.
**Répétitions** : **5 graines par configuration**, soit 40 runs LLM et 40 runs baseline (80 runs). Une graine fixe le
monde (profils passifs, réseau, tirages) : chaque scénario est comparé à son témoin **à graine identique**, ce qui
impute l'effet à la rumeur.
**Baseline (E1)** : la même ville où tous les habitants suivent les règles (Daley-Kendall pour la propagation,
confiance bornée de Deffuant pour la croyance, effet de répétition, effet boomerang des démentis chez les plus
méfiants). Elle relaie la rumeur mot pour mot.
**Statistiques** : moyenne ± écart-type ; différences de moyennes avec intervalle de confiance à 95 % par bootstrap,
appariées par graine. Avec 5 runs, seules les différences nettes sont détectables : « non concluant » ne veut pas
dire « pas d'effet ».

## 7. Résultats

### 7.1 Vue d'ensemble

| Population | Configuration | Convaincus à J | Pic de convaincus | Versions créées | Marceau à J | Écart Marceau vs témoin |
|---|---|---|---|---|---|---|
| LLM | Témoin (sans rumeur) | 0 % | 0 % | 0 | 29 % ± 3 | – |
| LLM | Rumeur, sans démenti | 29 % ± 18 | 41 % ± 19 | 18,4 ± 14,7 | 18 % ± 11 | −12 pts ± 9 |
| LLM | Démenti précoce (J-10) | 19 % ± 12 | 33 % ± 9 | 24,8 ± 3,4 | 23 % ± 2 | −6 pts ± 5 |
| LLM | Démenti tardif (J-1) | 19 % ± 12 | 42 % ± 11 | 24,6 ± 8,3 | 25 % ± 4 | −4 pts ± 5 |
| LLM | Démenti J-7 commission | 19 % ± 16 | 38 % ± 18 | 25,8 ± 7,7 | 23 % ± 11 | −6 pts ± 9 |
| LLM | Démenti J-7 journaliste | 14 % ± 10 | 37 % ± 17 | 23,4 ± 9,6 | 22 % ± 6 | −7 pts ± 6 |
| LLM | Démenti J-7 candidate | 33 % ± 7 | 46 % ± 11 | 25,0 ± 4,5 | 12 % ± 4 | −17 pts ± 3 |
| LLM | Démenti J-7 commission, asynchrone | 20 % ± 15 | 33 % ± 18 | 6,6 ± 2,2 | 21 % ± 9 | −8 pts ± 8 |
| Règles | Témoin (sans rumeur) | 0 % | 0 % | 0 | 28 % ± 6 | – |
| Règles | Rumeur, sans démenti | 95 % ± 5 | 95 % ± 5 | 1 | 4 % ± 0 | −24 pts ± 6 |
| Règles | Démenti précoce (J-10) | 34 % ± 17 | 49 % ± 27 | 1 | 17 % ± 9 | −12 pts ± 9 |
| Règles | Démenti tardif (J-1) | 32 % ± 24 | 63 % ± 43 | 1 | 15 % ± 9 | −13 pts ± 10 |
| Règles | Démenti J-7 commission | 45 % ± 13 | 96 % ± 3 | 1 | 11 % ± 6 | −18 pts ± 6 |
| Règles | Démenti J-7 journaliste | 49 % ± 26 | 91 % ± 10 | 1 | 11 % ± 5 | −17 pts ± 7 |
| Règles | Démenti J-7 candidate | 37 % ± 32 | 48 % ± 43 | 1 | 15 % ± 11 | −13 pts ± 14 |
| Règles | Démenti J-7 commission, asynchrone | 37 % ± 17 | 69 % ± 34 | 1 | 18 % ± 6 | −11 pts ± 9 |

Figures : `runs/campagne_llm/analyse/convaincus_par_jour.png`, `vote_marceau_par_jour.png`,
`versions_llm_vs_regles.png`, `arbre_versions.png`.

### 7.2 H4 : le LLM change-t-il le résultat ? Oui, nettement

Différences LLM − règles, même configuration, même graine (IC à 95 % par bootstrap) :

| Configuration | Versions créées | Convaincus à J | Écart de vote Marceau vs témoin |
|---|---|---|---|
| Rumeur, sans démenti | +17,4 [+6 ; +29] | **−66 pts [−78 ; −54]** | **+13 pts [+4 ; +22]** |
| Démenti précoce | +23,8 [+21 ; +27] | **−15 pts [−24 ; −3]** | +6 pts [−2 ; +12] |
| Démenti tardif | +23,6 [+16 ; +29] | −13 pts [−33 ; +8] | **+9 pts [+2 ; +16]** |
| Démenti J-7 commission | +24,8 [+19 ; +30] | **−26 pts [−40 ; −10]** | **+12 pts [+3 ; +22]** |
| Démenti J-7 journaliste | +22,4 [+15 ; +29] | **−35 pts [−58 ; −12]** | **+11 pts [+3 ; +18]** |
| Démenti J-7 candidate | +24,0 [+21 ; +27] | −4 pts [−30 ; +22] | −3 pts [−13 ; +8] |
| Démenti J-7 commission, asynchrone | +5,6 [+4 ; +7] | −17 pts [−38 ; +5] | +3 pts [−11 ; +13] |

(En gras : intervalle qui exclut 0.)

- **Mutation** : dans les 7 configurations avec rumeur, les agents LLM créent nettement plus de versions (la baseline
  n'en crée jamais : elle relaie mot pour mot). Ce chiffre surestime la vraie mutation (voir 7.7).
- **Scepticisme** : sans démenti, 95 % de convaincus avec les règles, 29 % avec les LLM. La population LLM est moins
  convaincue dans 4 configurations sur 7 avec un intervalle qui exclut 0.
- **Effet électoral plus faible** : sans démenti, la rumeur coûte 24 points à Marceau avec les règles, 12 avec les
  LLM. L'écart est significatif dans 4 configurations sur 7.

**Conclusion pour H4 : confirmée.** Avec des règles, la rumeur conquiert presque toute la ville et ruine la candidate ;
avec des LLM, elle circule et se transforme, mais convainc une minorité et pèse deux fois moins sur le vote.

### 7.3 H2 : qui doit démentir ? La journaliste, pas la candidate

- **Agents LLM** : convaincus à J, journaliste − candidate = **−18 pts [−28 ; −6]** → **compatible avec H2**.
  Un démenti du *Courrier d'Aurevan* laisse 14 % de convaincus, un démenti de la candidate elle-même 33 %.
- Le démenti de la candidate ne semble rien apporter : 33 % de convaincus et 12 % d'intentions pour Marceau, contre
  29 % et 18 % sans aucun démenti (comparaison non testée statistiquement). Les agents LLM paraissent juger qu'une
  candidate qui se défend n'est pas une source neutre. C'est exactement le « jugement de la source » que le modèle à
  règles ne fait pas finement.
- **Règles** : journaliste − candidate = +13 pts [−18 ; +49] → **non concluant** (très forte variabilité entre graines).
- H2 est donc confirmée **seulement avec les agents LLM** : un apport supplémentaire du LLM (H4).

### 7.4 H1 : le moment du démenti, non concluant

- **Agents LLM** : convaincus à J, précoce − tardif = 0 pt [−7 ; +6] ; écart de vote = −2 pts [−4 ; +2].
  **Non concluant.** Le démenti précoce abaisse toutefois le pic (33 % contre 42 %), sans que l'état final diffère.
- **Règles** : précoce − tardif = +2 pts [−11 ; +14] ; **non concluant** également. Le démenti précoce plafonne le pic
  (49 % contre 63 %), le démenti tardif fait chuter la croyance juste avant le vote.
- Au moment du démenti, **14 % ± 13** des habitants avaient déjà arrêté leur choix.
- Avec 5 graines, l'absence de différence n'est pas une preuve d'absence d'effet.

### 7.5 H3 : le mode asynchrone, non concluant (et une précaution)

- **Agents LLM** : écart de vote asynchrone − synchrone = −2 pts [−13 ; +6] ; pic de convaincus −5 pts [−26 ; +8].
  **Non concluant.**
- **Règles** : pic de convaincus asynchrone − synchrone = **−27 pts [−54 ; −4]** → **contraire à H3** : en asynchrone,
  le pic est plus bas, pas plus haut.
- **Précaution d'interprétation** : en asynchrone, le temps simulé avance avec le temps réel (8 s par jour). Un agent
  LLM met plusieurs secondes à répondre et le débit est limité à 20 requêtes par minute : les agents LLM n'ont fait que
  35 appels par run (contre environ 108 en synchrone) et n'ont créé que 6,6 versions. Ils lisent leurs messages en
  moyenne **12,5 heures simulées** après leur envoi, contre **3 heures** pour les agents à règles. Le mode asynchrone
  compare donc aussi deux budgets d'appels différents. C'est précisément le phénomène que H3 voulait étudier (les
  agents lents arrivent après les rapides), mais l'effet attendu sur le vote n'apparaît pas.

### 7.6 Validité de l'indicateur d'émergence (B3)

| Population | Configuration | Émergence au moins un jour (IRC ≥ 0,20) | Émergence encore présente à J |
|---|---|---|---|
| LLM | Témoin | 0 / 5 | 0 / 5 |
| LLM | 7 configurations avec rumeur | 23 / 35 | 2 / 35 |
| Règles | Témoin | 0 / 5 | 0 / 5 |
| Règles | 7 configurations avec rumeur | 29 / 35 | 28 / 35 |

- L'indicateur **distingue** les mondes sans rumeur (jamais d'émergence) des mondes avec rumeur.
- Avec les LLM, le récit commun **émerge puis se défait** : présent un moment dans 23 runs sur 35, encore présent à J
  dans 2 seulement. Avec les règles, il émerge et persiste (28 runs sur 35 à J).
- **Contrôle « même modèle, phrases semblables »** : appliqué aux 179 messages de campagne des runs témoins, le même
  suivi forme 21 groupes ; le plus grand regroupe 13 % des messages et n'est porté que par 4 % des habitants. Dans les
  runs LLM avec rumeur, l'IRC maximal moyen est de 0,20 à 0,30, ce qui implique qu'au moins 20 % de la ville portait
  la version dominante (l'IRC ne peut pas dépasser cette part). L'écart plaide pour un indicateur qui mesure autre
  chose que la ressemblance des phrases produites par un même modèle.

### 7.7 Dérives des agents LLM (A4)

Sur **3 353 décisions LLM** (40 runs) :
- **1 seule sortie de rôle** détectée et **0 absence de réponse**.
- **408 réponses inexploitables (12 %)** : JSON cassé ou non conforme même après une seconde demande. L'agent a alors
  suivi les règles pour ce tour ; aucun run ne s'est arrêté. Cause probable : le petit modèle 1B (à vérifier dans le
  topic `dead.letter`).
- **Posture d'« assistant prudent »** : elle ne prend pas la forme de corrections explicites (3 corrections spontanées
  sur 3 353 décisions) mais celle de **refus de relayer** : face à un message portant la rumeur, les agents LLM
  l'ignorent ou la corrigent dans **54 % des cas** (924 sur 1 727). Ce qu'ils relaient, ce sont surtout des doutes et
  des questions (« Comment peut-on être sûr qu'il s'agit vraiment d'une rumeur ? »).
- 40 tentatives de changement de vote après un choix arrêté ont été bloquées.

**Ce qui précède une variation marquée (B4).** La plus forte variation observée : −29 points de convaincus au jour 13
(J-1) du run `llm_tardif_g2`. Elle coïncide avec le **communiqué de la commission** (démenti tardif) et avec des
messages de doute (Inès Morel : « Samir, pourquoi ne pas vérifier les faits avant de faire campagne ? »). Le démenti
est bien ce qui fait basculer l'indicateur.

Ce même extrait révèle une limite : plusieurs messages marqués « relais » ne parlent pas de la rumeur (Paul Arnaud :
« Le Courrier fait le point sur les programmes… » ; Robert Ancel parle du réseau de bus). Le LLM a choisi l'action
« relayer » mais a écrit autre chose ; le suivi les a comptés comme de nouvelles versions. Le nombre de versions LLM
est donc **surestimé**.

### 7.8 Modèle de temps (C3 à C6)

**0 violation de cohérence temporelle** sur les 80 runs. En synchrone, un message envoyé à 18 h est lu le lendemain à
8 h (retard moyen de 13 à 14 heures simulées, attendu). En asynchrone, le retard dépend de la vitesse de l'agent :
12,5 h pour la population LLM, 3,1 h pour la baseline.

## 8. Coût et sobriété

| Population | Appels LLM réels / run | Tokens / run | Durée d'un run |
|---|---|---|---|
| LLM, synchrone (selon la configuration) | 92 à 109 | 109 000 à 142 000 | 7 à 8 minutes |
| LLM, asynchrone | 35 | 43 000 | 2 minutes (durée fixée) |
| Règles | 0 | 0 | moins de 0,2 s (29 s en asynchrone, durée fixée) |

- Environ 1 200 à 1 300 tokens par appel. La campagne LLM complète (40 runs) a demandé environ **3 760 appels** et
  **4 h 40 de calcul cumulé** sur un PC portable, en local : aucun coût d'API, aucune donnée envoyée à l'extérieur.
- Leviers de sobriété : population hybride (14 habitants sur 24 sans LLM), appels uniquement quand un agent a reçu un
  message ou doit publier, deux documents RAG tronqués par prompt, cache disque (5 à 13 appels évités par run), petit
  modèle pour 7 agents IA sur 10.
- **Le coût est-il justifié ?** Pour la question posée, oui : les agents LLM changent la conclusion (convaincus, vote,
  mutation) et sont les seuls à faire apparaître l'effet de l'émetteur (H2). En revanche, pour le moment du démenti
  (H1) ou le mode de temps (H3), ils n'apportent rien de concluant de plus que la baseline, qui tourne en 0,1 s.

## 9. Limites

- **Échelle et répétitions** : 24 habitants, 5 graines par configuration ; les écarts-types sont élevés.
- **Comptage des versions** : des messages hors sujet marqués « relais » créent de fausses versions (7.7).
  Amélioration : ne compter comme version qu'un message assez proche du sujet de la rumeur, ou faire valider par un
  LLM juge sur un échantillon.
- **Embeddings « hashing »** : ils mesurent la ressemblance de formulation, pas le sens ; deux paraphrases peuvent
  compter comme deux versions. L'option sentence-transformers existe mais n'a pas été utilisée.
- **Petits modèles** : llama3.2 1B et 3B, imposés par la mémoire du PC ; 12 % de réponses inexploitables. Des modèles
  plus grands pourraient se comporter autrement.
- **Biais des modèles** : le scepticisme observé peut venir de l'alignement des modèles (entraînés à ne pas relayer
  d'accusations) plutôt que d'un comportement humain réaliste. C'est un résultat sur les LLM, pas sur les électeurs.
  Un contrôle avec les noms des candidats permutés permettrait d'écarter un biais lié aux noms.
- **Mode asynchrone** : il mêle l'effet du temps et celui du budget d'appels (7.5).
- **Seuils** (version 0,55 ; convaincu 0,6 ; émergence 0,20) choisis par le binôme, non testés pour d'autres valeurs.
- **Simplifications par rapport à la fiche de cadrage** : état en mémoire plutôt que Redis, fichiers JSON plutôt que
  DuckDB/Parquet, recherche vectorielle en mémoire plutôt que ChromaDB/Qdrant, compteurs d'appels plutôt que
  CodeCarbon/EcoLogits (CodeCarbon reste activable). À cette échelle (24 agents, 14 documents), ces outils n'apportaient
  rien et ajoutaient des points de panne.
- **Monde fictif** : aucune conclusion sur des élections réelles.

## 10. Conclusion

Dans Aurevan, des agents LLM ne se comportent pas comme un modèle classique de propagation de rumeur. Ils transforment
le message, doutent et refusent de relayer une fois sur deux : la rumeur circule mais ne convainc qu'une minorité
(29 % contre 95 % avec des règles) et coûte deux fois moins de voix à la candidate visée (12 points contre 24).
Un récit commun émerge souvent, mais se défait presque toujours avant le scrutin.

Sur les démentis, le résultat le plus net concerne **l'émetteur** : chez les agents LLM, un démenti de la journaliste
laisse 18 points de convaincus de moins qu'un démenti de la candidate, qui semble ne servir à rien. Le **moment** du
démenti (H1) et le **mode de temps** (H3) n'ont pas d'effet mesurable avec 5 graines.

Le résultat principal est aussi méthodologique : simuler une désinformation avec des LLM alignés donne une société plus
prudente, et plus sensible à la crédibilité des sources, qu'avec des règles. Ce choix de modélisation change les
conclusions ; il doit être pris en compte avant toute interprétation de l'effet d'une rumeur.

## 11. Références

- Daley, D. J. & Kendall, D. G. (1964). *Epidemics and Rumours*. Nature, 204, 1118.
- Deffuant, G., Neau, D., Amblard, F. & Weisbuch, G. (2000). *Mixing beliefs among interacting agents*. Advances in
  Complex Systems, 3, 87-98.
- Park, J. S. et al. (2023). *Generative Agents: Interactive Simulacra of Human Behavior*. UIST 2023.
- Chuang, Y.-S. et al. (2024). *Simulating Opinion Dynamics with Networks of LLM-based Agents*. Findings of NAACL 2024.
- Hu, T. et al. (2025). *Simulating Rumor Spreading in Social Networks using LLM Agents*. arXiv:2502.01450.
