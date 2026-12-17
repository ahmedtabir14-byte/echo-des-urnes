# Architecture

## 1. Schéma

```mermaid
flowchart LR
    subgraph Entrees["Données d'entrée"]
        CFG["config/config.yaml<br/>config/agents.yaml"]
        CORPUS["data/corpus.yaml<br/>(14 documents fictifs)"]
    end

    subgraph SIM["Simulation (Python, asyncio)"]
        HOR["Horloge<br/>synchrone / asynchrone"]
        AG["24 agents<br/>10 LLM + 14 à règles"]
        RAG["RAG + mémoire<br/>de chaque agent"]
        VER["Suivi des versions<br/>de la rumeur"]
        IND["Indicateurs<br/>(IRC, convaincus, votes)"]
    end

    ROUT["Routeur LLM<br/>débit, reprises, cache"]
    OLL["Ollama (local)<br/>llama3.2:3b / llama3.2:1b"]
    KAF[("Apache Kafka<br/>13 topics")]
    PAS["Passerelle<br/>FastAPI + WebSocket"]
    GOD["Godot 4<br/>monde, inspection, boutons"]
    WEB["Page web de secours"]

    subgraph STOCK["Stockage"]
        JOURNAL[("runs/RUN/events.jsonl<br/>resume.json, indicateurs.jsonl")]
        CACHE[(".cache_llm/<br/>réponses LLM")]
        ANA[("runs/CAMPAGNE/analyse/<br/>resultats.md + figures")]
    end

    CFG --> SIM
    CORPUS --> RAG
    AG -- prompt --> ROUT
    ROUT -- requête HTTP --> OLL
    OLL -- JSON --> ROUT
    ROUT <--> CACHE
    ROUT -- décision validée --> AG
    SIM -- événements --> KAF
    SIM -- événements --> JOURNAL
    KAF -- tous les topics --> PAS
    PAS -- WebSocket --> GOD
    PAS -- WebSocket --> WEB
    GOD -- commande --> PAS
    PAS -- event.injected --> KAF
    KAF -- event.injected --> SIM
    JOURNAL -- analyse --> ANA
    JOURNAL -- rejeu sans LLM --> PAS
```

Version texte (si le schéma ne s'affiche pas) :

```
            ┌──────────────── config/*.yaml, data/corpus.yaml ────────────────┐
            ▼                                                                 │
  ┌─────────────────────┐  prompts + RAG   ┌──────────────────────────────┐   │
  │ Simulation (asyncio)│ ───────────────▶ │ Routeur LLM : débit, reprises,│ ◀─▶ .cache_llm/
  │ horloge, scénario,  │ ◀─────────────── │ cache, compteurs ; Ollama     │
  │ agents LLM + règles,│   JSON validé    └──────────────────────────────┘
  │ versions, indicat.  │
  └─────────┬───────────┘
            │ événements (t_sim + t_traitement)
            ├──────────────────────────────▶ runs/<run>/events.jsonl (journal complet)
            ▼
  ┌─────────────────────┐   consomme   ┌──────────────────────┐  WebSocket  ┌─────────┐
  │ Apache Kafka (KRaft)│ ───────────▶ │ Passerelle FastAPI   │ ──────────▶ │ Godot 4 │
  │ 13 topics           │ ◀─────────── │ (instantané + flux)  │ ◀────────── │         │
  └─────────────────────┘ event.injected└──────────────────────┘  commandes  └─────────┘
```

## 2. Composants

| Composant | Fichier(s) | Rôle |
|---|---|---|
| Point d'entrée | `echo_urnes/__main__.py` | commandes `run`, `rejouer`, `campagne`, `analyser` |
| Moteur | `echo_urnes/simulation.py` | horloge, scénario (rumeur, démentis), décisions, envoi des messages, journal |
| Horloge | `echo_urnes/horloge.py` | temps simulé J-14 → J ; synchrone (pas commun) ou asynchrone (temps réel) |
| Agents | `echo_urnes/agents.py`, `config/agents.yaml` | état, prompts de rôle, validation des réponses, décision à règles |
| Monde | `echo_urnes/monde.py` | population, quartiers, réseau de voisinage |
| Routeur LLM | `echo_urnes/llm.py` | appels compatibles OpenAI (Ollama, Groq, Gemini…), débit, reprises, cache, compteurs |
| Faux LLM | `echo_urnes/llm_simule.py` | gabarits pour tester sans LLM |
| RAG et mémoire | `echo_urnes/rag.py`, `echo_urnes/embeddings.py` | recherche dans le corpus, rappel des souvenirs |
| Versions | `echo_urnes/versions.py` | rattachement d'un message à une version, arbre des versions |
| Indicateurs | `echo_urnes/indicateurs.py` | IRC, convaincus, votes, incidents |
| Bus | `echo_urnes/bus.py` | Kafka (aiokafka) ou bus mémoire de secours |
| Contrat | `echo_urnes/evenements.py`, `docs/CONTRAT_EVENEMENTS.md` | topics et schémas |
| Passerelle | `echo_urnes/passerelle.py` | Kafka → WebSocket → Godot ; commandes Godot → Kafka |
| Visualisation | `godot/`, `web/index.html` | monde animé, panneau d'indicateurs, inspection, boutons |
| Rejeu | `echo_urnes/rejeu.py` | relit `events.jsonl` sans LLM ni Kafka |
| Expériences | `echo_urnes/campagne.py`, `echo_urnes/analyse.py` | campagnes de runs, tests d'hypothèses, figures |

## 3. Flux d'événements (une journée simulée en mode synchrone)

1. **8 h** : `clock.tick`. Les messages de la veille arrivent dans les boîtes de réception ; les événements prévus
   (rumeur, démenti) et les commandes Godot (`event.injected`) sont appliqués → `official.statement`, `message.sent`.
2. **Décision** : chaque habitant qui a reçu un message décide. Agent LLM : RAG + mémoire + prompt de rôle → routeur
   → Ollama → JSON validé. Agent à règles : Daley-Kendall + confiance bornée.
3. **Validation** : réponse inexploitable, absente ou hors rôle → `dead.letter`, et l'agent applique les règles.
4. **18 h** : `agent.decision`, `belief.updated`, `vote.intention.updated`, puis `message.sent` ; chaque message
   porteur de rumeur → `rumor.version.assigned`.
5. **23 h** : `indicators.computed`.
6. **À J** : `election.result`, puis `run.finished`.

En mode asynchrone, chaque agent a sa propre boucle ; l'heure simulée avance avec le temps réel ; un agent ne lit que
les messages datés d'avant le début de sa décision.

## 4. Lieux de stockage

| Donnée | Où | Format | Durée de vie |
|---|---|---|---|
| État courant des agents (croyances, mémoire, boîte de réception) | mémoire du processus de simulation | objets Python | le temps du run |
| Flux d'événements | Kafka, 13 topics (Docker, `docker-compose.yml`) | JSON, clé = run_id | rétention Kafka |
| Journal complet d'un run | `runs/<run>/events.jsonl` | JSON Lines | permanent |
| Résumé d'un run | `runs/<run>/resume.json` | JSON | permanent |
| Indicateurs jour par jour | `runs/<run>/indicateurs.jsonl` | JSON Lines | permanent |
| Configuration utilisée | `runs/<run>/config_utilisee.json` | JSON | permanent |
| Réponses LLM | `.cache_llm/<fournisseur>/<empreinte>.json` | JSON | permanent (rejouabilité) |
| Résultats d'une campagne | `runs/<campagne>/analyse/resultats.md` + PNG | Markdown, images | permanent |
| Corpus du monde | `data/corpus.yaml` | YAML | versionné dans Git |
