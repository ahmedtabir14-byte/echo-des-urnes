# Contrat d'événements

Tous les événements de la simulation transitent par Apache Kafka (ou par le bus mémoire de secours, avec exactement le
même format) et sont aussi écrits dans `runs/<run_id>/events.jsonl`. Le code de référence est
`echo_urnes/evenements.py` (modèles Pydantic) ; les schémas JSON exportés sont dans `docs/schemas/`.

## 1. Règles générales

- **Un topic par type d'événement.** Un consommateur (Godot, analyse) ne lit que ce dont il a besoin.
- **Granularité : un événement = un fait élémentaire** (un message envoyé, une croyance qui change, une décision),
  jamais l'état complet du monde, sauf `world.init` au démarrage.
- **Clé Kafka = `run_id`** : tous les événements d'un run vont dans la même partition, l'ordre est garanti à
  l'intérieur d'un run. Plusieurs runs peuvent partager le même cluster (les consommateurs filtrent sur `run_id`).
- **Valeur** : JSON encodé en UTF-8.
- **Versionnement** : champ `schema_version` (actuellement 1). Tout changement incompatible incrémente ce numéro.
- **Deux temps sur chaque événement** : `t_sim` (heures simulées depuis J-14 à 0 h) et `t_traitement` (secondes
  réelles depuis le début du run). Leur écart mesure le retard de traitement (exigences C3 à C6).
- **Erreurs** : toute réponse LLM inexploitable, absente ou hors rôle est publiée sur `dead.letter`.

## 2. Enveloppe commune (schéma : `docs/schemas/evenement.schema.json`)

| Champ | Type | Description |
|---|---|---|
| `schema_version` | entier | version du contrat (1) |
| `id` | texte | identifiant unique de l'événement dans le run (`e1`, `e2`…) |
| `topic` | texte | nom du topic |
| `run_id` | texte | identifiant du run (clé Kafka) |
| `t_sim` | réel | heures simulées depuis J-14 à 0 h (J = 336) |
| `jour` | entier | jour simulé (0 = J-14, 14 = J) |
| `t_traitement` | réel | secondes réelles depuis le début du run |
| `donnees` | objet | contenu propre au topic (ci-dessous) |

## 3. Les topics

| Topic | Producteur | Consommateurs | Quand |
|---|---|---|---|
| `world.init` | simulation | Godot, rejeu | une fois, au démarrage |
| `clock.tick` | simulation | Godot | à chaque nouveau jour simulé |
| `message.sent` | simulation | Godot, analyse | un habitant, le journal ou la commission envoie un message |
| `rumor.version.assigned` | simulation | Godot, analyse | un message porteur de rumeur est rattaché à une version |
| `belief.updated` | simulation | Godot (inspection) | l'état d'un habitant change |
| `vote.intention.updated` | simulation | analyse | l'intention de vote d'un habitant change |
| `agent.decision` | simulation | Godot (inspection), rejeu | un agent a décidé (avec la réponse brute du LLM) |
| `official.statement` | simulation | Godot | un démenti ou un compte rendu de débat est publié |
| `event.injected` | passerelle (Godot) → simulation | simulation | l'observateur clique sur un bouton (statut `demande`), puis la simulation confirme (statut `appliquee`) |
| `indicators.computed` | simulation | Godot, analyse | fin de chaque jour (synchrone) ou toutes les 3 h simulées (asynchrone) |
| `election.result` | simulation | Godot, analyse | à J |
| `dead.letter` | simulation | analyse | réponse LLM inexploitable, absente ou hors rôle |
| `run.finished` | simulation | Godot | fin du run |

## 4. Contenu de `donnees` par topic

### `message.sent` (schéma : `docs/schemas/message.schema.json`)

| Champ | Type | Description |
|---|---|---|
| `id` | texte | identifiant du message (`m33`) |
| `t_sim`, `jour` | réel, entier | moment d'envoi |
| `emetteur` | texte | id d'agent, ou `commission`, `candidat`, `anonyme`, `debat` |
| `destinataires` | liste de textes | ids des habitants qui le reçoivent |
| `texte` | texte | contenu (écrit par le LLM pour les agents IA) |
| `type` | texte | `rumeur`, `relais`, `doute`, `correction`, `dementi`, `campagne`, `article`, `debat`, `conversation` |
| `famille` | texte ou null | `R1` (rumeur principale), `R2` (seconde rumeur) |
| `version` | texte ou null | version de la rumeur portée (`R1-V3`) |
| `parent_id` | texte ou null | message auquel celui-ci répond (arbre de transmission) |
| `croyance_emetteur` | réel ou null | croyance de l'émetteur au moment d'envoyer |

```json
{"schema_version": 1, "id": "e37", "topic": "message.sent", "run_id": "llm_j7_journaliste_g2", "t_sim": 18.0, "jour": 0,
 "t_traitement": 0.14, "donnees": {"id": "m33", "t_sim": 18.0, "jour": 0, "emetteur": "p04",
 "destinataires": ["ines", "p07", "p10", "p13"], "texte": "Message anonyme : Hélène Marceau aurait détourné une partie du budget de rénovation du marché couvert.",
 "type": "relais", "famille": "R1", "version": "R1-V0", "parent_id": "m26", "croyance_emetteur": 0.676}}
```

### `rumor.version.assigned`

`message_id`, `version`, `famille`, `nouvelle` (booléen : version créée par ce message), `parent` (version parente),
`texte` (texte de référence de la version), `similarite` (avec la version retenue), `distance_origine` (0 à 1).

### `belief.updated`

`agent`, `croyance` (famille → 0..1), `version_portee` (famille → version), `appris_de` (famille → nom),
`convaincu` (croyance ≥ 0,6), `intention` (`Marceau`, `Verdier`, `indecis`), `choix_definitif`, `connait_dementi`,
`derniere_action`, `justification`, `documents` (documents RAG retrouvés, avec score), `souvenirs` (6 derniers).

### `vote.intention.updated`

`agent`, `avant`, `apres`, `definitif`.

### `agent.decision`

`agent`, `source` (`llm`, `regles`, `repli` = LLM en échec, règles appliquées), `modele`, `action`, `incident`,
`en_reponse_a`, `message_id`, `justification`, `reponse_brute` (texte renvoyé par le LLM, pour le rejeu),
`documents`, `souvenirs`, `tokens`, `latence_s`, `t_debut`, `t_fin`, `messages_lus`, `correction_spontanee`.

Réponse attendue du LLM (schéma : `docs/schemas/decision_llm.schema.json`) :
```json
{"action": "relayer | douter | corriger | ignorer | campagne", "en_reponse_a": "m12 ou null",
 "message": "texte", "credibilite_rumeur": 0.0, "credibilite_rumeur2": null,
 "intention_vote": "Marceau | Verdier | indecis", "choix_definitif": false, "justification": "texte"}
```

### `official.statement`

`emetteur` (`commission`, `journaliste`, `candidat`, `anonyme`, `debat`), `texte`, `message_id`, `portee` (nombre de
destinataires), `part_choix_arretes` (part des habitants ayant déjà arrêté leur vote).

### `event.injected`

`statut` (`demande` ou `appliquee`), `origine` (`interface`), `commande` (`dementi`, `debat`, `seconde_rumeur`,
`rumeur`), `emetteur` (pour un démenti).

### `indicators.computed`

`jour`, `t_sim`, `libelle`, `part_informes`, `part_convaincus`, `croyance_moyenne`, `version_dominante`,
`part_version_dominante`, `part_dominante_parmi_informes`, `irc`, `nb_versions_actives`, `nb_versions_total`,
`distance_moyenne`, `distance_max` (et les mêmes préfixés `r2_` pour la seconde rumeur), `emergence`, `etat_recit`,
`vote_marceau`, `vote_verdier`, `vote_indecis`, `part_choix_arretes`, `decisions_llm`, `incidents_hors_role`,
`incidents_inexploitables`, `incidents_sans_reponse`, `corrections_spontanees`, `taux_hors_role`,
`taux_correction_spontanee`, `violations_temporelles`, `messages`, `appels_llm`, `appels_cache`, `tokens`.

### `world.init`

`largeur`, `hauteur`, `quartiers` (nom, x, y), `candidats`, `agents` (id, nom, rôle, type `llm`/`regles`, modèle
`grand`/`petit`, quartier, x, y, voisins, intention), `run_id`, `mode`, `baseline`, `fournisseur`, `jours`, `etiquette`.

### `clock.tick`

`jour`, `libelle` (ex. « J-14 · 08h »).

### `election.result`

`intentions` (part Marceau, Verdier, indécis), `gagnant`, `part_marceau_exprimes`.

### `dead.letter`

`agent`, `nature` (`inexploitable`, `sans_reponse`, `hors_role`), `reponse_brute`.

### `run.finished`

`resume` : `scrutin`, `max_part_convaincus`, `max_irc`, `emergence_pendant_run`.
