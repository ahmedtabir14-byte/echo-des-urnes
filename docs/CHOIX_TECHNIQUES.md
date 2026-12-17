# Justification des choix techniques

Pour chaque choix : les options envisagées, la décision retenue, et les mesures qui l'appuient. Les chiffres viennent
de la campagne `runs/campagne_llm` (80 runs, 5 graines par configuration) et des essais réalisés pendant le projet.

---

## 1. Fournisseur de LLM

| | |
|---|---|
| **Options** | API gratuites (Groq, Gemini, OpenRouter) ; modèle local avec Ollama |
| **Décision** | **Ollama en local** ; le routeur reste compatible avec Groq, Gemini et OpenRouter (`--fournisseur`) |
| **Mesures** | 3 764 appels LLM pour la campagne complète, sans aucun coût d'API ni quota ; 0 absence de réponse sur 3 353 décisions LLM ; aucune donnée envoyée à l'extérieur. Les quotas gratuits des API changent souvent et auraient limité le nombre de runs. |

## 2. Modèles (deux tailles selon le rôle, exigence A5)

| | |
|---|---|
| **Options** | qwen2.5:7b (grand) + llama3.2:3b (petit) ; llama3.2:3b pour tous ; llama3.2:3b (grand) + llama3.2:1b (petit) |
| **Décision** | **grand = llama3.2:3b** (journaliste, porte-parole, militant), **petit = llama3.2:1b** (7 habitants) ; Ollama limité à un modèle chargé à la fois (`OLLAMA_MAX_LOADED_MODELS=1`) et à 20 requêtes par minute |
| **Mesures** | Sur notre PC (RTX 3050 portable), qwen2.5:7b renvoie des erreurs HTTP 500 (mémoire insuffisante). Le couple 1B + 3B chargé en même temps provoque aussi des erreurs 500 ; avec un seul modèle chargé à la fois, 0 absence de réponse. Contrepartie mesurée : 12 % de réponses inexploitables (408 sur 3 353), gérées sans arrêter aucun run. |

## 3. Population hybride (exigence A6)

| | |
|---|---|
| **Options** | 24 agents LLM ; agents LLM + agents à règles |
| **Décision** | **10 agents LLM + 14 agents à règles** (nombre d'agents à règles paramétrable : `--agents-regles`) |
| **Mesures** | 92 à 109 appels LLM et 7 à 8 minutes par run synchrone. Les agents LLM n'appellent le modèle que lorsqu'ils ont reçu un message ou doivent publier. Avec 24 agents LLM, le nombre d'appels aurait été environ multiplié par 2,4 (estimation proportionnelle au nombre d'agents LLM, non mesurée). |

## 4. Flux d'événements

| | |
|---|---|
| **Options** | appels directs entre modules ; file en mémoire ; Apache Kafka |
| **Décision** | **Kafka (KRaft, un nœud, Docker Compose)**, imposé par le sujet ; un bus mémoire de même interface sert de secours si Kafka est arrêté |
| **Mesures** | Testé sur notre PC : au premier lancement, erreurs transitoires `NotLeaderForPartition` pendant la création des topics ; au second lancement, aucune erreur. La simulation et la visualisation ne se connaissent pas : Godot ne lit que Kafka (via la passerelle). |

## 5. Granularité des topics

| | |
|---|---|
| **Options** | un topic unique avec un champ « type » ; un topic par type d'événement |
| **Décision** | **un topic par type d'événement (13 topics)**, clé = `run_id`, enveloppe commune versionnée (`schema_version`) |
| **Mesures** | L'ordre des événements est garanti à l'intérieur d'un run (une clé = une partition). 0 violation de cohérence temporelle sur 80 runs. Voir `docs/CONTRAT_EVENEMENTS.md`. |

## 6. État courant et historique

| | |
|---|---|
| **Options envisagées dans la fiche de cadrage** | Redis (état courant) ; DuckDB ou PostgreSQL + Parquet (historique) |
| **Décision** | **état en mémoire du processus ; historique en fichiers JSON / JSON Lines** (`runs/<run>/`) |
| **Mesures** | 24 agents : l'état tient dans la mémoire d'un seul processus. Un run produit environ un millier d'événements, lisibles directement avec Python ou pandas. L'analyse des 80 runs se fait en une seule commande. Redis et une base de données auraient ajouté deux services à installer et à faire tourner, sans gain à cette échelle. |

## 7. Base de connaissances (RAG)

| | |
|---|---|
| **Options** | ChromaDB ; Qdrant ; recherche vectorielle en mémoire |
| **Décision** | **recherche vectorielle en mémoire** (produit scalaire de vecteurs normés), 2 documents retenus par décision |
| **Mesures** | 14 documents : une base vectorielle externe n'apporte rien. Chaque recherche est tracée (titre + score) dans `agent.decision` et visible dans Godot. Prompt compact : environ 1 200 à 1 300 tokens par appel. |

## 8. Embeddings (suivi des versions et RAG)

| | |
|---|---|
| **Options** | modèle sémantique (sentence-transformers) ; n-grammes de caractères hachés |
| **Décision** | **n-grammes hachés par défaut** (100 % local, sans téléchargement, déterministe) ; sentence-transformers disponible en option |
| **Mesures** | Le témoin donne 0 émergence sur 5 runs ; le contrôle placebo (messages de campagne des témoins) ne forme pas de récit dominant (plus grand groupe : 4 % des habitants). Limite mesurée : des messages hors sujet marqués « relais » créent de fausses versions, le nombre de versions est surestimé. |

## 9. Modèle de temps

| | |
|---|---|
| **Options** | pas de temps commun (synchrone) ; chaque agent à son rythme (asynchrone) |
| **Décision** | **les deux**, choisis au lancement (`--mode synchrone` ou `--mode asynchrone`) ; synchrone par défaut pour la reproductibilité |
| **Mesures** | 0 violation de cohérence temporelle sur 80 runs. En asynchrone, les agents LLM lisent leurs messages en moyenne 12,5 heures simulées après leur envoi, contre 3,1 heures pour les agents à règles, et font 35 appels par run au lieu d'environ 108 : la lenteur du LLM devient visible. |

## 10. Robustesse aux dérives du LLM (exigence A4)

| | |
|---|---|
| **Options** | arrêter le run en cas d'erreur ; ignorer la réponse ; valider, redemander, puis appliquer les règles |
| **Décision** | **validation Pydantic, une seconde demande, puis décision à règles pour ce tour** ; incident compté et publié sur `dead.letter` ; message hors rôle non diffusé |
| **Mesures** | 408 réponses inexploitables, 1 sortie de rôle, 0 absence de réponse sur 3 353 décisions : aucun run interrompu sur 80. |

## 11. Cache et rejouabilité

| | |
|---|---|
| **Options** | pas de cache ; cache des réponses LLM sur disque |
| **Décision** | **cache disque** (empreinte du prompt) + journal complet `events.jsonl` |
| **Mesures** | 5 à 13 appels évités par run. Un run peut être rejoué sans LLM ni Kafka : `python -m echo_urnes rejouer runs/demo/<run>`. |

## 12. Visualisation

| | |
|---|---|
| **Options** | Godot relié directement à Kafka ; Godot relié par une passerelle WebSocket |
| **Décision** | **passerelle FastAPI + WebSocket** (Godot n'a pas de client Kafka natif) ; monde animé avec personnages ; page web de secours avec le même flux |
| **Mesures** | Testé avec Godot 4.3 et 4.8. Un client qui se connecte en cours de run reçoit un instantané puis le flux. Les commandes de l'observateur (démentis, débat, seconde rumeur) repassent par Kafka (`event.injected`). |

## 13. Sobriété

| | |
|---|---|
| **Options** | CodeCarbon / EcoLogits ; compteurs internes |
| **Décision** | **compteurs internes** (appels, tokens, latence, durée) ; CodeCarbon activable (`--set sortie.codecarbon=true`) |
| **Mesures** | Coût par run et par configuration dans `resultats.md` (section 6). La baseline à règles coûte 0 appel et moins de 0,2 seconde : c'est la référence de coût face à laquelle on juge l'apport du LLM. |
