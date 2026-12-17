# Écho des urnes : rumeurs, désinformation et intentions de vote

Projet « Mondes vivants » · EIGSI Casablanca · 5A IA & Big Data · sujet inspiré d'ÉCHO (01).

Aurevan est une ville fictive à 14 jours d'une élection municipale entre **Hélène Marceau** (rénovation du marché couvert)
et **Tomas Verdier** (extension du réseau de bus). Un message anonyme accuse Hélène Marceau d'avoir détourné le budget
du marché. Des agents LLM autonomes, chacun avec un rôle, une mémoire et un niveau de confiance, se transmettent la
rumeur, la déforment, en doutent ou la corrigent. On mesure si un **récit commun** émerge, comment il **mute**, s'il
**change les intentions de vote**, et **quel démenti** le freine le mieux.

**Documentation du dépôt**

| Document | Contenu |
|---|---|
| `README.md` (ce fichier) | installation, lancement, paramètres (agents, mode, modèles) |
| `docs/ARCHITECTURE.md` | schéma de l'architecture : composants, flux d'événements, lieux de stockage |
| `docs/CHOIX_TECHNIQUES.md` | choix techniques : options envisagées, décision, mesures |
| `docs/CONTRAT_EVENEMENTS.md` + `docs/schemas/` | contrat d'événements : topics Kafka et schémas JSON |
| `data/corpus.yaml` | corpus fictif d'Aurevan (base de connaissances RAG) |
| `config/agents.yaml` | les personnages |
| `runs/demo/` | run enregistré, rejouable sans LLM |
| `runs/campagne_llm/analyse/` | résultats de la campagne (80 runs) et figures |
| `rapport/rapport.md` | rapport technique, scientifique et de sobriété |

---

## 1. Installation (10 minutes)

Prérequis : Python 3.10 ou plus, Godot 4.3 (ou plus récent), Docker (pour Kafka, facultatif).

```bash
cd echo-des-urnes
python -m venv .venv
# Windows : .venv\Scripts\activate      Linux / Mac : source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q          # 13 tests doivent passer
```

## 2. Démarrage rapide (sans clé API, sans Kafka)

```bash
python -m echo_urnes run --dementi 7:journaliste
```
Le fournisseur par défaut est `simule` : **ce n'est pas un LLM**, ce sont des gabarits de texte qui imitent le format
des réponses (y compris des réponses ratées). Il sert à tester toute la chaîne et de démo de secours.

## 3. Brancher un vrai LLM gratuit

**Option A : Ollama (local, gratuit, sans quota) : configuration utilisée pour nos résultats**
```bash
# installer Ollama depuis ollama.com, puis :
ollama pull llama3.2:3b      # « grand modèle » : journaliste, porte-parole, militant
ollama pull llama3.2:1b      # « petit modèle » : les 7 autres habitants IA
python -m echo_urnes run --fournisseur ollama --set llm.requetes_par_minute=20
```
Sur une carte graphique avec peu de mémoire (ex. RTX 3050 portable), demandez à Ollama de ne charger qu'un modèle à
la fois, sinon il renvoie des erreurs HTTP 500. Une seule fois, puis redémarrez Ollama :
```bash
setx OLLAMA_MAX_LOADED_MODELS 1            # Windows
export OLLAMA_MAX_LOADED_MODELS=1          # Linux / Mac (avant de lancer « ollama serve »)
```

**Option B : Groq ou Gemini (API gratuite, quotas limités)**
```bash
# Windows PowerShell : $env:GROQ_API_KEY="votre_cle"      Linux / Mac : export GROQ_API_KEY=votre_cle
python -m echo_urnes run --fournisseur groq
# Gemini : variable GEMINI_API_KEY et --fournisseur gemini
```

**Choisir les modèles.** Les noms sont dans `config/config.yaml`, section `llm.modeles`, un couple
`{petit, grand}` par fournisseur. Sans éditer le fichier :
```bash
python -m echo_urnes run --fournisseur ollama --set llm.modele_petit=llama3.2:1b --set llm.modele_grand=llama3.2:3b
```
Les catalogues gratuits des API changent souvent : vérifiez les noms sur la console du fournisseur.

Le routeur respecte un débit maximal (`llm.requetes_par_minute`), réessaie en cas d'erreur 429/5xx et met chaque
réponse en cache : relancer un run avec la même graine ne refait aucun appel.

## 4. Kafka

```bash
docker compose up -d                       # Kafka (mode KRaft, un nœud) sur localhost:9092
python -m echo_urnes run --kafka --live    # les événements transitent par Kafka
docker compose down
```
Si Kafka est injoignable, le programme le signale et bascule sur un bus en mémoire : la démo ne s'arrête jamais.
Au tout premier lancement, quelques avertissements `NotLeaderForPartition` peuvent apparaître pendant que Kafka crée
les topics : ils disparaissent au lancement suivant.

Vérifier que les messages sont bien dans Kafka :
```bash
docker exec echo-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list
docker exec echo-kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic message.sent --from-beginning --max-messages 3
```

Topics : `world.init`, `message.sent`, `rumor.version.assigned`, `belief.updated`, `vote.intention.updated`,
`official.statement`, `event.injected`, `indicators.computed`, `clock.tick`, `agent.decision`, `election.result`,
`dead.letter`, `run.finished`. Clé de message = identifiant du run (ordre garanti dans un run).

## 5. Visualisation Godot en direct (la démo)

1. Terminal : `python -m echo_urnes run --live --attendre 60 --dementi 10:commission`
   (ajoutez `--fournisseur ollama` ou `groq` pour un vrai LLM, `--kafka` si Kafka tourne)
2. Godot : *Importer* → choisir `godot/project.godot` → *Lancer* (F5).
   La simulation démarre dès que Godot est connecté.
3. Pendant le run : cliquez sur un habitant (mémoire, documents retrouvés, justification, réponse brute du modèle),
   et utilisez les boutons *Démenti commission / journaliste / candidate*, *Débat public*, *Seconde rumeur*.

Sans Godot : ouvrez http://127.0.0.1:8765 dans un navigateur (même contenu, page web de secours).

Lecture de la scène : une ville vue du dessus (quartiers, routes, Marché couvert, Mairie, Le Courrier, École des
Tilleuls, Arrêt de bus, Salle des fêtes, une maison par habitant). Chaque habitant est un personnage qui se déplace
au fil de la journée et rentre chez lui la nuit. Couleur des vêtements = version de la rumeur portée (gris : rien
entendu) ; barre rouge au-dessus de la tête = croyance ; « ! » convaincu, « ? » doute, « ✓ » corrige ; pastille =
intention de vote (orange Marceau, bleu Verdier) ; col blanc = agent « grand modèle ». Les messages apparaissent dans
des bulles (le texte écrit par le LLM) et une enveloppe vole vers les destinataires ; les communiqués s'affichent en
bandeau. Le ciel s'assombrit le soir. Pour une démo plus lente : `--pause 4` (secondes par jour simulé).

## 6. Rejouer un run sans LLM (démo de secours)

```bash
python -m echo_urnes rejouer runs/demo/run_llm_ollama_g2 --secondes-par-jour 3
```
Le journal `events.jsonl` contient tous les événements, y compris les réponses brutes des LLM.
`runs/demo/run_llm_ollama_g2` est un vrai run avec Ollama (llama3.2 3B + 1B) ; `runs/demo/llm_j7_journaliste_g2` a été
produit avec le faux LLM (`simule`) et ne sert qu'à tester la chaîne.

## 7. Campagne d'expériences et analyse

```bash
# H1 + validité : témoin, sans démenti, démenti précoce (J-10), démenti tardif (J-1) ; 5 graines ; LLM + baseline
python -m echo_urnes campagne --nom campagne_ollama --fournisseur ollama --configs essentiel --runs 5
# H2 (émetteur) et H3 (temps) :
python -m echo_urnes campagne --nom campagne_ollama --fournisseur ollama --configs emetteur,temps --runs 5
python -m echo_urnes analyser runs/campagne_ollama
```
→ `runs/campagne_ollama/analyse/resultats.md` + figures. Une campagne interrompue reprend où elle s'était arrêtée.
La même graine donne le même monde dans toutes les configurations : chaque scénario est comparé à son témoin.

Mesuré avec Ollama (llama3.2 3B + 1B, 20 requêtes par minute) : 92 à 109 appels LLM et 7 à 8 minutes par run
synchrone. La campagne complète (`--configs complet --runs 5`, 80 runs dont 40 LLM) a demandé environ 4 h 40.
Pour réduire : `--runs 3`, ou `--agents-regles 10`.

## 8. Paramètres de lancement

**Nombre d'agents**
- Agents à règles (électeurs passifs) : `--agents-regles 20` (défaut 14 ; population totale = 10 + ce nombre, de 20
  à 40 recommandé).
- Agents LLM : les 10 personnages de `config/agents.yaml`. Pour en retirer ou en ajouter, éditez ce fichier (chaque
  entrée : rôle, personnalité, `modele: grand` ou `petit`, profil).

**Mode d'exécution**
- `--mode synchrone` (défaut) : tous les agents agissent au même pas, une fois par jour simulé ; reproductible.
- `--mode asynchrone` : chaque agent vit à son rythme ; durée d'un jour simulé : `--set temps.secondes_par_jour=8`.

**Modèles** : `--fournisseur simule | ollama | groq | gemini | openrouter | openai_compatible`, et
`--set llm.modele_petit=...` / `--set llm.modele_grand=...` (voir section 3).

| Autres options | Effet |
|---|---|
| `--dementi 4:commission` | démenti le jour 4 (J-10) ; émetteurs : commission, journaliste, candidat, anonyme |
| `--sans-rumeur` | scénario témoin |
| `--baseline` | tous les habitants à règles (Daley-Kendall + confiance bornée), aucun LLM |
| `--graine 3` | autre monde (autres profils passifs, autre réseau) |
| `--kafka` | publier les événements sur Kafka |
| `--live` | visualisation Godot / navigateur en direct (`--pause 4` : secondes par jour simulé) |
| `--set section.cle=valeur` | n'importe quel paramètre de `config/config.yaml` |
| `--set rumeur.seconde_rumeur=true` | rumeur concurrente sur Tomas Verdier |
| `--set embeddings.backend=sentence-transformers` | embeddings sémantiques (après `pip install sentence-transformers`) |
| `--set sortie.codecarbon=true` | mesure d'énergie (après `pip install codecarbon`) |

Exemple complet (démo de soutenance) :
```bash
python -m echo_urnes run --kafka --live --attendre 120 --graine 2 --dementi 7:journaliste --pause 4 --fournisseur ollama --mode synchrone --agents-regles 14
```

## 9. Où se trouve quoi

```
config/config.yaml        paramètres d'un run (monde, rumeur, démenti, temps, LLM, embeddings)
config/agents.yaml        les 10 profils LLM + prénoms des électeurs passifs
data/corpus.yaml          base de connaissances fictive (RAG) écrite pour Aurevan
echo_urnes/
  simulation.py           moteur : horloge, scénario, décisions, messages, indicateurs, journal
  agents.py               état d'un agent, décision à règles, prompts, validation des réponses LLM
  llm.py / llm_simule.py  routeur LLM (débit, reprises, cache, compteurs) / faux LLM de test
  rag.py                  base de connaissances + mémoire propre de chaque agent
  versions.py             arbre des versions de la rumeur (mutation du récit)
  indicateurs.py          indicateurs d'émergence calculés pendant le run
  bus.py                  bus Kafka (aiokafka) ou mémoire
  passerelle.py           FastAPI + WebSocket vers Godot, commandes vers la simulation
  campagne.py / analyse.py campagnes d'expériences / tableaux, tests d'hypothèses, figures
godot/                    projet Godot 4 (visualisation, inspection, injection)
web/index.html            visualisation web de secours
tests/                    tests automatiques
docs/                     architecture, choix techniques, contrat d'événements, schémas JSON
rapport/                  rapport hybride
runs/                     résultats (un dossier par run : events.jsonl, resume.json, indicateurs.jsonl)
```

## 10. Correspondance avec les exigences

| Exigence | Où |
|---|---|
| A1 mémoire propre, souvenirs anciens | `rag.py` (Memoire.rappeler), test `test_memoire_rappelle_un_souvenir_ancien` |
| A2 échanges en langage naturel qui modifient les croyances | `simulation.py` (_appliquer), `agents.py` |
| A3 profils différents, décisions différentes | `config/agents.yaml`, inspection Godot, réponses brutes dans `events.jsonl` |
| A4 robustesse aux dérives, incidents comptés | `agents.py` (interpreter_reponse), topic `dead.letter`, section 4 de l'analyse |
| A5 deux tailles de modèle selon le rôle | `config/agents.yaml` (modele: grand/petit), `llm.modeles` |
| A6 agents à règles + LLM | `monde.py`, `agents.py` (decider_regles) |
| B1 définition observable du contexte commun | `indicateurs.py` (en-tête) |
| B2 indicateur pendant le run, affiché à côté de la scène | topic `indicators.computed`, panneau Godot |
| B3 l'indicateur distingue émergence / pas d'émergence | section 3 de l'analyse (+ contrôle placebo) |
| B4 échanges qui précèdent une variation | section 7 de l'analyse |
| C1 Kafka, granularité justifiée | `bus.py`, `evenements.py`, `docker-compose.yml` |
| C2 nombre d'agents au lancement | `--agents-regles`, test `test_nombre_agents_parametrable` |
| C3-C6 temps simulé, synchrone / asynchrone, cohérence | `horloge.py`, `simulation.py`, section 5 de l'analyse |
| E1 baseline sans LLM, témoin à graine identique | `--baseline`, `campagne.py` |
| E2 runs répétés, hypothèses | `campagne.py`, `analyse.py` |
| E4-E5 coût, sobriété | compteurs du routeur, section 6 de l'analyse, CodeCarbon optionnel |
| F rejouabilité sans LLM | `events.jsonl`, `rejeu.py`, cache LLM |
