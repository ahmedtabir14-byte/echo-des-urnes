extends Node2D
## Écho des urnes : visualisation Godot 4.
## Reçoit le flux d'événements de la simulation par WebSocket (passerelle FastAPI, elle-même
## alimentée par Kafka) et renvoie les commandes de l'observateur (démenti, débat, seconde rumeur).

const URL := "ws://127.0.0.1:8765/ws"
const LARGEUR_SCENE := 1100.0
const PALETTE := [Color("#e0a84f"), Color("#d1495b"), Color("#7f6fd6"), Color("#3fa7d6"), Color("#59cd90"),
	Color("#f29e4c"), Color("#ee6c9a"), Color("#9bc53d"), Color("#5bc0be"), Color("#c97b63"), Color("#a37acc"), Color("#f2c14e")]
const GRIS := Color("#555b66")
const NOMS_SPECIAUX := {"commission": "Commission électorale", "candidat": "Hélène Marceau", "anonyme": "Numéro inconnu", "debat": "Débat public"}

var ws := WebSocketPeer.new()
var connecte := false
var delai_reconnexion := 0.0

var monde: Dictionary = {}
var agents_par_id: Dictionary = {}
var etats: Dictionary = {}
var decisions: Dictionary = {}
var versions: Array = []
var couleurs: Dictionary = {}
var indic: Dictionary = {}
var flux: Array = []
var persos: Dictionary = {}        # id -> état visuel du personnage (position, cible, bulle...)
var lieux: Dictionary = {}
var routes: Array = []
var file_messages: Array = []      # messages en attente d'affichage (bulles)
var enveloppes: Array = []
var attente_bulle := 0.0
var banniere := ""
var banniere_t := 0.0
var heure_vis := 8.0
var duree_jour := 2.5
var dernier_tick := 0.0
var jour_vis := 0
var jours_total := 14
var scrutin: Dictionary = {}
var horloge_txt := "Aurevan"
var choisi := ""
var echelle := 1.0
var origine := Vector2.ZERO
var police: Font

var lbl_run: Label
var lbl_ind: RichTextLabel
var lbl_votes: RichTextLabel
var lbl_inspect: RichTextLabel
var lbl_versions: RichTextLabel
var lbl_flux: RichTextLabel
var lbl_statut: Label


func _ready() -> void:
	police = ThemeDB.fallback_font
	_construire_interface()
	_connecter()
	_mode_capture()


## Mode test (vérification automatique) : godot --path godot -- --capture=chemin.png
## sélectionne un habitant, envoie un démenti, enregistre une capture d'écran puis quitte.
func _mode_capture() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--capture="):
			var chemin := arg.substr(10)
			await get_tree().create_timer(5.0).timeout
			choisi = "robert"
			_envoyer({"commande": "dementi", "emetteur": "journaliste"})
			await get_tree().create_timer(2.2).timeout
			_rafraichir_panneau()
			await get_tree().create_timer(0.5).timeout
			print("CAPTURE agents=%d etats=%d versions=%d messages=%d indicateurs=%s" % [agents_par_id.size(), etats.size(), versions.size(), flux.size(), str(not indic.is_empty())])
			get_viewport().get_texture().get_image().save_png(chemin)
			get_tree().quit()


# ---------------------------------------------------------------- réseau
func _connecter() -> void:
	ws = WebSocketPeer.new()
	ws.inbound_buffer_size = 1 << 22
	ws.max_queued_packets = 16384
	var err := ws.connect_to_url(URL)
	if err != OK:
		delai_reconnexion = 1.5


func _process(delta: float) -> void:
	ws.poll()
	var etat := ws.get_ready_state()
	if etat == WebSocketPeer.STATE_OPEN:
		if not connecte:
			connecte = true
			lbl_statut.text = "Connecté à la simulation"
		var n := 0
		while ws.get_available_packet_count() > 0 and n < 400:
			var e = JSON.parse_string(ws.get_packet().get_string_from_utf8())
			if e is Dictionary:
				_traiter(e)
			n += 1
		if n > 0:
			_rafraichir_panneau()
	elif etat == WebSocketPeer.STATE_CLOSED:
		if connecte:
			connecte = false
		lbl_statut.text = "En attente de la simulation (%s)…" % URL
		delai_reconnexion -= delta
		if delai_reconnexion <= 0.0:
			delai_reconnexion = 1.5
			_connecter()
	_animer(delta)
	queue_redraw()


func _envoyer(commande: Dictionary) -> void:
	if ws.get_ready_state() == WebSocketPeer.STATE_OPEN:
		ws.send_text(JSON.stringify(commande))


# ---------------------------------------------------------------- événements
func _traiter(e: Dictionary) -> void:
	var d: Dictionary = e.get("donnees", {})
	match e.get("topic", ""):
		"world.init":
			monde = d
			agents_par_id.clear()
			for a in monde.get("agents", []):
				agents_par_id[a["id"]] = a
			etats.clear(); decisions.clear(); versions.clear(); couleurs.clear(); flux.clear()
			indic = {}; scrutin = {}
			jours_total = int(d.get("jours", 14))
			_construire_monde()
			lbl_run.text = "%s · %s · %s" % [d.get("run_id", ""), d.get("mode", ""), "baseline à règles" if d.get("baseline", false) else "LLM " + str(d.get("fournisseur", ""))]
		"belief.updated":
			etats[d["agent"]] = d
		"agent.decision":
			decisions[d["agent"]] = d
		"rumor.version.assigned":
			if d.get("nouvelle", false):
				versions.append(d)
			_couleur(d.get("version"))
		"indicators.computed":
			indic = d
		"clock.tick":
			horloge_txt = d.get("libelle", "")
			_nouveau_jour(int(d.get("jour", 0)))
		"election.result":
			scrutin = d
			banniere = "Jour du scrutin : %s l'emporte" % ("Hélène Marceau" if d.get("gagnant") == "Marceau" else ("Tomas Verdier" if d.get("gagnant") == "Verdier" else "égalité"))
			banniere_t = 8.0
		"message.sent":
			flux.push_front(d)
			if flux.size() > 40:
				flux.resize(40)
			file_messages.append(d)
		"official.statement":
			flux.push_front({"emetteur": d.get("emetteur", ""), "texte": "📣 " + str(d.get("texte", "")), "type": "communiqué"})
			var qui: String = {"commission": "Commission électorale", "journaliste": "Le Courrier d'Aurevan", "candidat": "Hélène Marceau", "debat": "Débat public", "anonyme": "Message anonyme"}.get(str(d.get("emetteur", "")), "Communiqué")
			banniere = "📣 %s : %s" % [qui, str(d.get("texte", ""))]
			banniere_t = 7.0


func _couleur(v) -> Color:
	if v == null or str(v) == "":
		return GRIS
	if not couleurs.has(v):
		couleurs[v] = PALETTE[couleurs.size() % PALETTE.size()]
	return couleurs[v]


func _nom(id: String) -> String:
	if agents_par_id.has(id):
		return agents_par_id[id]["nom"]
	return NOMS_SPECIAUX.get(id, id)


# ---------------------------------------------------------------- le monde (décor + personnages)
func _construire_monde() -> void:
	## Lieux de la ville, placés à partir des centres de quartiers envoyés par la simulation.
	var centres := {"Centre-Halles": Vector2(500, 360), "Les Tilleuls": Vector2(240, 520), "La Colline": Vector2(760, 200)}
	for q in monde.get("quartiers", []):
		centres[q["nom"]] = Vector2(q["x"], q["y"])
	var c: Vector2 = centres["Centre-Halles"]
	var t: Vector2 = centres["Les Tilleuls"]
	var h: Vector2 = centres["La Colline"]
	lieux = {
		"marche": {"nom": "Marché couvert", "pos": c, "taille": Vector2(96, 54), "mur": Color("#c97b63"), "toit": Color("#8c3b2e")},
		"mairie": {"nom": "Mairie", "pos": c.lerp(h, 0.5) + Vector2(0, 18), "taille": Vector2(70, 50), "mur": Color("#e8dcc4"), "toit": Color("#4a5a7a")},
		"courrier": {"nom": "Le Courrier", "pos": c.lerp(t, 0.5) + Vector2(10, -24), "taille": Vector2(60, 40), "mur": Color("#d9d2c5"), "toit": Color("#3d3d3d")},
		"ecole": {"nom": "École des Tilleuls", "pos": t, "taille": Vector2(74, 44), "mur": Color("#f2c14e"), "toit": Color("#a0522d")},
		"bus": {"nom": "Arrêt de bus", "pos": h, "taille": Vector2(44, 22), "mur": Color("#3fa7d6"), "toit": Color("#1f5f80")},
		"salle": {"nom": "Salle des fêtes", "pos": c.lerp(t, 0.35) + Vector2(60, 200), "taille": Vector2(80, 46), "mur": Color("#b5a4d6"), "toit": Color("#5a3f8a")},
	}
	routes = [["marche", "mairie"], ["mairie", "bus"], ["marche", "courrier"], ["courrier", "ecole"], ["marche", "salle"], ["salle", "ecole"], ["bus", "salle"]]
	persos.clear()
	var peaux := [Color("#f1c27d"), Color("#e0ac69"), Color("#c68642"), Color("#8d5524"), Color("#ffdbac")]
	var cheveux := [Color("#2b1d14"), Color("#111111"), Color("#d9b26f"), Color("#7a3b1d"), Color("#5a4632")]
	var rng := RandomNumberGenerator.new()
	for a in monde.get("agents", []):
		var id: String = a["id"]
		rng.seed = hash(id)
		var maison := Vector2(a["x"], a["y"])
		var echelle_perso := 0.9
		if a["type"] == "llm":
			echelle_perso = 1.25 if a.get("modele") == "grand" else 1.1
		var cheveu: Color = cheveux[rng.randi() % cheveux.size()]
		if id == "robert":
			cheveu = Color("#cfcfcf")
		persos[id] = {"pos": maison + Vector2(rng.randf_range(-8, 8), 14), "cible": maison + Vector2(0, 14), "maison": maison,
			"peau": peaux[rng.randi() % peaux.size()], "cheveux": cheveu, "echelle": echelle_perso,
			"prochain": rng.randf_range(0.2, 2.0), "bulle": "", "bulle_t": 0.0, "bulle_c": Color.WHITE, "phase": rng.randf() * TAU,
			"quartier": a["quartier"]}


func _nouveau_jour(jour: int) -> void:
	var maintenant := Time.get_ticks_msec() / 1000.0
	if dernier_tick > 0.0:
		duree_jour = clamp(maintenant - dernier_tick, 0.6, 30.0)
	dernier_tick = maintenant
	jour_vis = jour
	heure_vis = 7.0


func _animer(dt: float) -> void:
	if monde.is_empty():
		return
	# heure visuelle : de 7 h à 23 h sur la durée réelle d'une journée simulée
	heure_vis = min(heure_vis + dt * 16.0 / max(duree_jour, 0.6), 23.5)
	banniere_t = max(0.0, banniere_t - dt)
	# messages : on les fait apparaître un par un pour qu'on puisse les lire
	attente_bulle -= dt
	if not file_messages.is_empty() and attente_bulle <= 0.0:
		var m: Dictionary = file_messages.pop_front()
		_montrer_message(m)
		attente_bulle = clamp(duree_jour * 0.7 / float(file_messages.size() + 1), 0.12, 0.8)
	# enveloppes en vol
	var restantes: Array = []
	for env in enveloppes:
		env["t"] += dt / 0.9
		if env["t"] < 1.0:
			restantes.append(env)
	enveloppes = restantes
	# déplacements
	var nuit := heure_vis >= 21.0 or heure_vis < 7.5
	for id in persos:
		var p: Dictionary = persos[id]
		p["bulle_t"] = max(0.0, p["bulle_t"] - dt)
		p["prochain"] -= dt
		if p["prochain"] <= 0.0:
			p["prochain"] = randf_range(1.0, 3.0) * max(duree_jour, 1.0) / 2.5
			p["cible"] = _choisir_cible(id, p, nuit)
		var vers: Vector2 = p["cible"] - p["pos"]
		var vitesse: float = 55.0 * clampf(2.5 / maxf(duree_jour, 0.6), 0.6, 3.0)
		if vers.length() > 1.5:
			p["pos"] += vers.normalized() * min(vers.length(), vitesse * dt)
			p["phase"] += dt * 12.0
			p["marche"] = true
		else:
			p["marche"] = false


func _choisir_cible(id: String, p: Dictionary, nuit: bool) -> Vector2:
	var maison: Vector2 = p["maison"] + Vector2(0, 14)
	if nuit:
		return maison
	var r := randf()
	var bruit := Vector2(randf_range(-55, 55), randf_range(12, 42))
	if r < 0.45:
		return maison + Vector2(randf_range(-14, 14), randf_range(-4, 6))
	if r < 0.62:
		return lieux["marche"]["pos"] + bruit
	if r < 0.76:
		var proche := "bus" if p["quartier"] == "La Colline" else ("ecole" if p["quartier"] == "Les Tilleuls" else "mairie")
		return lieux[proche]["pos"] + bruit
	var voisins: Array = agents_par_id[id].get("voisins", [])
	if voisins.is_empty():
		return maison
	var v: String = voisins[randi() % voisins.size()]
	return persos[v]["maison"] + Vector2(16, 16) if persos.has(v) else maison


func _montrer_message(m: Dictionary) -> void:
	var de := str(m.get("emetteur", ""))
	var c := _couleur(m.get("version"))
	var typ := str(m.get("type", ""))
	if typ in ["correction", "dementi", "debat"]:
		c = Color("#59cd90")
	elif typ in ["campagne", "article", "conversation"]:
		c = Color("#9aa1ad")
	var dests: Array = m.get("destinataires", [])
	var depart := Vector2.ZERO
	if persos.has(de):
		# au plus 3 bulles à la fois : la plus ancienne disparaît
		var actives: Array = []
		for k in persos:
			if persos[k]["bulle_t"] > 0.0:
				actives.append(k)
		if actives.size() >= 3:
			actives.sort_custom(func(x, y): return persos[x]["bulle_t"] < persos[y]["bulle_t"])
			persos[actives[0]]["bulle_t"] = 0.0
		var p: Dictionary = persos[de]
		var texte := str(m.get("texte", ""))
		p["bulle"] = texte if texte.length() <= 110 else texte.substr(0, 107) + "…"
		p["bulle_t"] = clampf(duree_jour * 0.9, 2.2, 4.0)
		p["bulle_c"] = c
		depart = p["pos"]
		# l'émetteur va voir le premier destinataire
		if not dests.is_empty() and persos.has(dests[0]):
			p["cible"] = persos[dests[0]]["pos"] + Vector2(18, 0)
			p["prochain"] = 2.0
	elif de == "lina" or de == "commission" or de == "debat" or de == "candidat":
		depart = lieux["courrier"]["pos"] if de != "commission" else lieux["mairie"]["pos"]
	elif lieux.has("marche"):
		depart = lieux["marche"]["pos"]
	for i in range(min(dests.size(), 12)):
		if persos.has(dests[i]):
			enveloppes.append({"de": depart, "a": str(dests[i]), "t": -0.08 * i, "c": c})


# ---------------------------------------------------------------- dessin
func _ecran(p: Vector2) -> Vector2:
	return origine + p * echelle


func _pos(id: String) -> Vector2:
	if persos.has(id):
		return _ecran(persos[id]["pos"])
	return Vector2(-1000, -1000)


func _ellipse(c: Vector2, rx: float, ry: float, col: Color) -> void:
	var pts := PackedVector2Array()
	for i in 18:
		var a := TAU * i / 18.0
		pts.append(c + Vector2(cos(a) * rx, sin(a) * ry))
	draw_colored_polygon(pts, col)


func _batiment(l: Dictionary, s: float) -> void:
	var p := _ecran(l["pos"])
	var t: Vector2 = l["taille"] * s
	_ellipse(p + Vector2(0, t.y * 0.5), t.x * 0.6, t.y * 0.18, Color(0, 0, 0, 0.18))
	draw_rect(Rect2(p - Vector2(t.x / 2, t.y / 2), t), l["mur"])
	draw_rect(Rect2(p - Vector2(t.x / 2, t.y / 2), t), Color(0, 0, 0, 0.35), false, 1.5)
	var toit := PackedVector2Array([p + Vector2(-t.x / 2 - 6 * s, -t.y / 2), p + Vector2(t.x / 2 + 6 * s, -t.y / 2), p + Vector2(0, -t.y / 2 - t.y * 0.55)])
	draw_colored_polygon(toit, l["toit"])
	draw_rect(Rect2(p + Vector2(-5 * s, t.y / 2 - 14 * s), Vector2(10 * s, 14 * s)), Color("#4b3621"))
	for k in [-1, 1]:
		draw_rect(Rect2(p + Vector2(k * t.x * 0.28 - 5 * s, -t.y * 0.15), Vector2(10 * s, 8 * s)), Color("#ffe9a8") if (heure_vis > 19.0 or heure_vis < 7.5) else Color("#8fb3c9"))
	draw_string_outline(police, p + Vector2(-80, t.y / 2 + 16 * s), l["nom"], HORIZONTAL_ALIGNMENT_CENTER, 160, int(13 * s), 4, Color(0, 0, 0, 0.7))
	draw_string(police, p + Vector2(-80, t.y / 2 + 16 * s), l["nom"], HORIZONTAL_ALIGNMENT_CENTER, 160, int(13 * s), Color("#fff6d5"))


func _maison(pos: Vector2, quartier: String, s: float) -> void:
	var p := _ecran(pos)
	var mur: Color = {"Centre-Halles": Color("#e6d5b8"), "Les Tilleuls": Color("#f0e0c0"), "La Colline": Color("#d8c8b0")}.get(quartier, Color("#e0d0b0"))
	var toit: Color = {"Centre-Halles": Color("#b5523b"), "Les Tilleuls": Color("#6a8d4e"), "La Colline": Color("#5b6c8f")}.get(quartier, Color("#a0522d"))
	draw_rect(Rect2(p + Vector2(-11, -10) * s, Vector2(22, 16) * s), mur)
	draw_colored_polygon(PackedVector2Array([p + Vector2(-14, -10) * s, p + Vector2(14, -10) * s, p + Vector2(0, -22) * s]), toit)
	draw_rect(Rect2(p + Vector2(-3, -1) * s, Vector2(6, 7) * s), Color("#6b4a2b"))


func _personnage(id: String, p: Dictionary) -> void:
	var a: Dictionary = agents_par_id[id]
	var e: Dictionary = etats.get(id, {})
	var croy: Dictionary = e.get("croyance", {})
	var vp: Dictionary = e.get("version_portee", {})
	var habit := GRIS
	if croy.has("R1"):
		habit = _couleur(vp.get("R1")) if vp.has("R1") else Color("#b8bfcc")
	var s: float = p["echelle"] * clamp(echelle * 1.15, 0.8, 1.4)
	var pied := _ecran(p["pos"])
	var balance: float = sin(p["phase"]) * 3.0 * s if p.get("marche", false) else 0.0
	if id == choisi:
		_ellipse(pied, 13 * s, 5 * s, Color("#e0a84f"))
	_ellipse(pied, 8 * s, 3 * s, Color(0, 0, 0, 0.3))
	# jambes
	draw_line(pied + Vector2(-3 * s, -9 * s), pied + Vector2(-3 * s + balance, 0), Color("#2d2d3a"), 2.5 * s)
	draw_line(pied + Vector2(3 * s, -9 * s), pied + Vector2(3 * s - balance, 0), Color("#2d2d3a"), 2.5 * s)
	# corps (vêtement = version de la rumeur)
	draw_rect(Rect2(pied + Vector2(-6, -21) * s, Vector2(12, 13) * s), habit)
	draw_line(pied + Vector2(-6, -19) * s, pied + Vector2(-9, -12) * s + Vector2(0, -balance * 0.5), habit.darkened(0.25), 2.5 * s)
	draw_line(pied + Vector2(6, -19) * s, pied + Vector2(9, -12) * s + Vector2(0, balance * 0.5), habit.darkened(0.25), 2.5 * s)
	if a["type"] == "llm" and a.get("modele") == "grand":
		draw_rect(Rect2(pied + Vector2(-6, -21) * s, Vector2(12, 3) * s), Color("#f5f5f5"))   # col blanc : grand modèle
	# tête
	var tete := pied + Vector2(0, -27) * s
	draw_circle(tete + Vector2(0, -1.5) * s, 6.5 * s, p["cheveux"])
	draw_circle(tete + Vector2(0, 1.0) * s, 5.3 * s, p["peau"])
	draw_circle(tete + Vector2(-2, 0.5) * s, 0.9 * s, Color("#222"))
	draw_circle(tete + Vector2(2, 0.5) * s, 0.9 * s, Color("#222"))
	# intention de vote (pastille) et croyance (barre)
	var intention: String = e.get("intention", a.get("intention", "indecis"))
	var ci := Color("#e0a84f") if intention == "Marceau" else (Color("#3fa7d6") if intention == "Verdier" else Color("#8a8a8a"))
	draw_circle(tete + Vector2(8.5, -6) * s, 3 * s, ci)
	if croy.has("R1"):
		var b := tete + Vector2(-9, -15) * s
		draw_rect(Rect2(b, Vector2(18, 3) * s), Color(0, 0, 0, 0.5))
		draw_rect(Rect2(b, Vector2(18 * clamp(float(croy["R1"]), 0.0, 1.0), 3) * s), Color("#e04848"))
		var signe := ""
		if e.get("convaincu", false):
			signe = "!"
		elif str(e.get("derniere_action", "")) == "douter":
			signe = "?"
		elif str(e.get("derniere_action", "")) == "corriger":
			signe = "✓"
		if signe != "":
			draw_string_outline(police, tete + Vector2(11, -12) * s, signe, HORIZONTAL_ALIGNMENT_LEFT, -1, int(15 * s), 4, Color.BLACK)
			draw_string(police, tete + Vector2(11, -12) * s, signe, HORIZONTAL_ALIGNMENT_LEFT, -1, int(15 * s), Color("#ffdd55") if signe == "!" else Color.WHITE)
	if a["type"] == "llm":
		# badge « IA » : cet habitant est piloté par un LLM
		var badge := Rect2(tete + Vector2(-9, -28) * s, Vector2(18, 11) * s)
		var style_badge := StyleBoxFlat.new()
		style_badge.bg_color = Color("#6c4ad6") if a.get("modele") != "grand" else Color("#3b1f9e")
		style_badge.border_color = Color.WHITE
		style_badge.set_border_width_all(1)
		style_badge.set_corner_radius_all(3)
		draw_style_box(style_badge, badge)
		draw_string(police, badge.position + Vector2(0, 9 * s), "IA", HORIZONTAL_ALIGNMENT_CENTER, badge.size.x, int(9 * s), Color.WHITE)
	var prenom := str(a["nom"]).split(" ")[0]
	draw_string_outline(police, pied + Vector2(-30, 13 * s), prenom, HORIZONTAL_ALIGNMENT_CENTER, 60, int(11 * s), 3, Color(0, 0, 0, 0.7))
	draw_string(police, pied + Vector2(-30, 13 * s), prenom, HORIZONTAL_ALIGNMENT_CENTER, 60, int(11 * s), Color.WHITE)


func _bulle(id: String, p: Dictionary) -> void:
	var s: float = p["echelle"] * clamp(echelle * 1.15, 0.8, 1.4)
	var tete := _ecran(p["pos"]) + Vector2(0, -27) * s
	var largeur := 190.0
	var taille := police.get_multiline_string_size(p["bulle"], HORIZONTAL_ALIGNMENT_LEFT, largeur - 14, 12, 5)
	var hauteur := taille.y + 12
	var coin := tete + Vector2(-largeur / 2, -hauteur - 26 * s)
	coin.x = clamp(coin.x, 6.0, LARGEUR_SCENE - largeur - 6)
	coin.y = max(coin.y, 56.0)
	var alpha: float = clamp(p["bulle_t"] / 0.4, 0.0, 1.0)
	var boite := StyleBoxFlat.new()
	boite.bg_color = Color(1, 1, 1, 0.94 * alpha)
	boite.border_color = Color(p["bulle_c"], alpha)
	boite.set_border_width_all(2)
	boite.set_corner_radius_all(7)
	draw_colored_polygon(PackedVector2Array([coin + Vector2(largeur / 2 - 6, hauteur - 1), coin + Vector2(largeur / 2 + 6, hauteur - 1), tete + Vector2(0, -12 * s)]), Color(1, 1, 1, 0.94 * alpha))
	draw_style_box(boite, Rect2(coin, Vector2(largeur, hauteur)))
	draw_multiline_string(police, coin + Vector2(7, 16), p["bulle"], HORIZONTAL_ALIGNMENT_LEFT, largeur - 14, 12, 5, Color(0.12, 0.12, 0.15, alpha))


func _draw() -> void:
	var vue := get_viewport_rect().size
	draw_rect(Rect2(Vector2.ZERO, Vector2(LARGEUR_SCENE, vue.y)), Color("#5f8f4e"))   # herbe
	if monde.is_empty():
		draw_string(police, Vector2(40, 80), "Aurevan : en attente de la simulation…", HORIZONTAL_ALIGNMENT_LEFT, -1, 26, Color.WHITE)
		return
	var zone := Vector2(LARGEUR_SCENE, vue.y)
	echelle = min(zone.x / float(monde["largeur"]), (zone.y - 90) / float(monde["hauteur"])) * 0.95
	origine = Vector2((zone.x - float(monde["largeur"]) * echelle) / 2.0, 60 + (zone.y - 90 - float(monde["hauteur"]) * echelle) / 2.0)
	# quartiers (pelouses plus claires) et routes
	for q in monde.get("quartiers", []):
		var c := _ecran(Vector2(q["x"], q["y"]))
		_ellipse(c, 175 * echelle, 150 * echelle, Color("#6fa05c"))
		draw_string_outline(police, c + Vector2(-80, -158 * echelle), str(q["nom"]).to_upper(), HORIZONTAL_ALIGNMENT_CENTER, 160, 14, 4, Color(0, 0, 0, 0.35))
		draw_string(police, c + Vector2(-80, -158 * echelle), str(q["nom"]).to_upper(), HORIZONTAL_ALIGNMENT_CENTER, 160, 14, Color("#f4f1de"))
	for r in routes:
		var a := _ecran(lieux[r[0]]["pos"])
		var b := _ecran(lieux[r[1]]["pos"])
		draw_line(a, b, Color("#c9b98f"), 16 * echelle, true)
	for r in routes:
		draw_line(_ecran(lieux[r[0]]["pos"]), _ecran(lieux[r[1]]["pos"]), Color("#e2d6b5"), 11 * echelle, true)
	# arbres décoratifs
	var rng := RandomNumberGenerator.new()
	rng.seed = 7
	for i in 40:
		var pt := _ecran(Vector2(rng.randf_range(20, 980), rng.randf_range(20, 690)))
		var occupe := false
		for id in persos:
			if _ecran(persos[id]["maison"]).distance_to(pt) < 30 * echelle:
				occupe = true
				break
		for l in lieux.values():
			if _ecran(l["pos"]).distance_to(pt) < 60 * echelle:
				occupe = true
		if not occupe:
			draw_circle(pt + Vector2(0, 3), 9 * echelle, Color("#2f5a2a"))
			draw_circle(pt, 8 * echelle, Color("#3f7a35"))
	# éléments triés par profondeur (y) : maisons, bâtiments, personnages
	var elements: Array = []
	for id in persos:
		elements.append([float(persos[id]["maison"].y), "maison", id])
		elements.append([float(persos[id]["pos"].y) + 0.5, "perso", id])
	for k in lieux:
		elements.append([float(lieux[k]["pos"].y), "lieu", k])
	elements.sort_custom(func(x, y): return x[0] < y[0])
	for el in elements:
		if el[1] == "maison":
			_maison(persos[el[2]]["maison"], persos[el[2]]["quartier"], clamp(echelle * 1.1, 0.7, 1.3))
		elif el[1] == "lieu":
			_batiment(lieux[el[2]], clamp(echelle * 1.05, 0.7, 1.3))
		else:
			_personnage(el[2], persos[el[2]])
	# enveloppes qui volent
	for env in enveloppes:
		var t: float = env["t"]
		if t < 0.0 or not persos.has(env["a"]):
			continue
		var de := _ecran(env["de"])
		var vers := _pos(env["a"]) + Vector2(0, -20)
		var pt := de.lerp(vers, t) + Vector2(0, -sin(t * PI) * 40)
		draw_rect(Rect2(pt - Vector2(5, 3.5), Vector2(10, 7)), Color.WHITE)
		draw_rect(Rect2(pt - Vector2(5, 3.5), Vector2(10, 7)), env["c"], false, 1.5)
		draw_line(pt - Vector2(5, 3.5), pt + Vector2(0, 0.5), env["c"], 1.0)
		draw_line(pt + Vector2(5, -3.5), pt + Vector2(0, 0.5), env["c"], 1.0)
	# nuit
	var nuit := 0.0
	if heure_vis < 8.0:
		nuit = (8.0 - heure_vis) / 8.0 * 0.5
	elif heure_vis > 19.0:
		nuit = min((heure_vis - 19.0) / 4.0, 1.0) * 0.5
	if nuit > 0.0:
		draw_rect(Rect2(Vector2.ZERO, Vector2(LARGEUR_SCENE, vue.y)), Color(0.05, 0.07, 0.2, nuit))
	# bulles par-dessus tout
	for id in persos:
		if persos[id]["bulle_t"] > 0.0 and persos[id]["bulle"] != "":
			_bulle(id, persos[id])
	# bandeau du haut : horloge
	draw_rect(Rect2(Vector2.ZERO, Vector2(LARGEUR_SCENE, 46)), Color(0.08, 0.09, 0.11, 0.85))
	var reste := jours_total - jour_vis
	var titre := ("J-%d" % reste if reste > 0 else "J (scrutin)") + " · %02dh" % int(heure_vis)
	if not scrutin.is_empty():
		titre = "J · scrutin"
	draw_string(police, Vector2(16, 32), titre, HORIZONTAL_ALIGNMENT_LEFT, -1, 24, Color.WHITE)
	draw_string(police, Vector2(220, 30), "Aurevan · municipales : Hélène Marceau contre Tomas Verdier", HORIZONTAL_ALIGNMENT_LEFT, -1, 15, Color("#c9ced8"))
	# bandeau des communiqués
	if banniere_t > 0.0:
		var a2: float = clamp(banniere_t / 0.6, 0.0, 1.0)
		var boite := StyleBoxFlat.new()
		boite.bg_color = Color(0.1, 0.35, 0.22, 0.92 * a2)
		boite.set_corner_radius_all(8)
		var taille := police.get_multiline_string_size(banniere, HORIZONTAL_ALIGNMENT_LEFT, LARGEUR_SCENE - 120, 15, 3)
		draw_style_box(boite, Rect2(Vector2(40, 54), Vector2(LARGEUR_SCENE - 80, taille.y + 16)))
		draw_multiline_string(police, Vector2(58, 74), banniere, HORIZONTAL_ALIGNMENT_LEFT, LARGEUR_SCENE - 120, 15, 3, Color(1, 1, 1, a2))
	# légende
	draw_rect(Rect2(Vector2(0, vue.y - 30), Vector2(LARGEUR_SCENE, 30)), Color(0.08, 0.09, 0.11, 0.85))
	draw_string(police, Vector2(14, vue.y - 10), "Vêtements = version de la rumeur (gris : rien entendu) · barre rouge = croyance · ! convaincu · ? doute · ✓ corrige · pastille = vote (orange Marceau, bleu Verdier) · badge IA = agent LLM (foncé + col blanc : grand modèle)", HORIZONTAL_ALIGNMENT_LEFT, LARGEUR_SCENE - 20, 12, Color("#c9ced8"))


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var meilleur := ""
		var dmin := 1e9
		for id in persos:
			var d := (_pos(id) + Vector2(0, -15)).distance_to(event.position)
			if d < dmin:
				dmin = d
				meilleur = id
		if dmin < 28:
			choisi = meilleur
			_rafraichir_panneau()


# ---------------------------------------------------------------- interface
func _construire_interface() -> void:
	var couche := CanvasLayer.new()
	add_child(couche)
	var fond := PanelContainer.new()
	fond.position = Vector2(LARGEUR_SCENE, 0)
	fond.size = Vector2(1600 - LARGEUR_SCENE, 900)
	var style := StyleBoxFlat.new()
	style.bg_color = Color("#1d2027")
	style.content_margin_left = 14; style.content_margin_right = 14; style.content_margin_top = 10
	fond.add_theme_stylebox_override("panel", style)
	couche.add_child(fond)
	var defil := ScrollContainer.new()
	defil.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	fond.add_child(defil)
	var col := VBoxContainer.new()
	col.custom_minimum_size = Vector2(1600 - LARGEUR_SCENE - 40, 0)
	defil.add_child(col)

	var titre := Label.new()
	titre.text = "Écho des urnes"
	titre.add_theme_font_size_override("font_size", 20)
	col.add_child(titre)
	lbl_run = Label.new(); lbl_run.add_theme_color_override("font_color", Color("#9aa1ad")); col.add_child(lbl_run)
	lbl_statut = Label.new(); lbl_statut.add_theme_color_override("font_color", Color("#9aa1ad")); col.add_child(lbl_statut)

	col.add_child(_titre("CONTEXTE COMMUN"))
	lbl_ind = _texte(); col.add_child(lbl_ind)
	col.add_child(_titre("INTENTIONS DE VOTE"))
	lbl_votes = _texte(); col.add_child(lbl_votes)
	col.add_child(_titre("BOUSCULER LA SITUATION"))
	var grille := GridContainer.new()
	grille.columns = 2
	col.add_child(grille)
	for b in [["Démenti commission", {"commande": "dementi", "emetteur": "commission"}],
			["Démenti journaliste", {"commande": "dementi", "emetteur": "journaliste"}],
			["Démenti candidate", {"commande": "dementi", "emetteur": "candidat"}],
			["Débat public", {"commande": "debat"}],
			["Seconde rumeur", {"commande": "seconde_rumeur"}]]:
		var bouton := Button.new()
		bouton.text = b[0]
		var cmd: Dictionary = b[1]
		bouton.pressed.connect(func(): _envoyer(cmd))
		grille.add_child(bouton)
	col.add_child(_titre("HABITANT INSPECTÉ (cliquez sur un habitant)"))
	lbl_inspect = _texte(); col.add_child(lbl_inspect)
	col.add_child(_titre("VERSIONS DE LA RUMEUR"))
	lbl_versions = _texte(); col.add_child(lbl_versions)
	col.add_child(_titre("MESSAGES"))
	lbl_flux = _texte(); col.add_child(lbl_flux)


func _titre(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.add_theme_color_override("font_color", Color("#9aa1ad"))
	l.add_theme_font_size_override("font_size", 12)
	return l


func _texte() -> RichTextLabel:
	var r := RichTextLabel.new()
	r.bbcode_enabled = true
	r.fit_content = true
	r.scroll_active = false
	r.custom_minimum_size = Vector2(1600 - LARGEUR_SCENE - 44, 10)
	r.add_theme_font_size_override("normal_font_size", 13)
	r.add_theme_font_size_override("bold_font_size", 13)
	return r


func _pct(x) -> String:
	return "%d %%" % int(round(100.0 * float(x if x != null else 0.0)))


func _esc(t) -> String:
	return str(t).replace("[", "(").replace("]", ")")


func _rafraichir_panneau() -> void:
	if not indic.is_empty():
		var i := indic
		var vd = i.get("version_dominante")
		lbl_ind.text = ("Habitants informés : [b]%s[/b]\nConvaincus (confiance collective) : [b]%s[/b]\n" % [_pct(i["part_informes"]), _pct(i["part_convaincus"])]
			+ "Version dominante : [b][color=#%s]%s[/color][/b] portée par %s de la ville\n" % [_couleur(vd).to_html(false), str(vd) if vd != null else "–", _pct(i["part_version_dominante"])]
			+ "Indice de récit commun : [b]%.2f[/b]%s\n" % [float(i["irc"]), "  (émergé)" if i.get("emergence", false) else ""]
			+ "Versions actives / total : [b]%d / %d[/b] · distance moyenne à l'origine [b]%.2f[/b]\n" % [int(i["nb_versions_actives"]), int(i["nb_versions_total"]), float(i["distance_moyenne"])]
			+ "État du récit : [b]%s[/b]\n" % i["etat_recit"]
			+ "[color=#9aa1ad]Sorties de rôle %d · réponses inexploitables %d · corrections spontanées %d · appels LLM %d · tokens %d[/color]" % [int(i["incidents_hors_role"]), int(i["incidents_inexploitables"]), int(i["corrections_spontanees"]), int(i.get("appels_llm", 0)), int(i.get("tokens", 0))])
		lbl_votes.text = ("[color=#e0a84f]Hélène Marceau[/color] : [b]%s[/b]    [color=#3fa7d6]Tomas Verdier[/color] : [b]%s[/b]    Indécis : [b]%s[/b]" % [_pct(i["vote_marceau"]), _pct(i["vote_verdier"]), _pct(i["vote_indecis"])]
			+ ("\nScrutin : [b]%s[/b]" % scrutin.get("gagnant", "") if not scrutin.is_empty() else ""))
	var tv := ""
	for v in versions:
		tv += "[b][color=#%s]%s[/color][/b] ← %s · distance %.2f\n%s\n" % [_couleur(v["version"]).to_html(false), v["version"], str(v.get("parent")) if v.get("parent") != null else "origine", float(v["distance_origine"]), _esc(v["texte"])]
	lbl_versions.text = tv
	var tf := ""
	for m in flux.slice(0, 15):
		tf += "[b]%s[/b] [color=#%s](%s)[/color] %s\n" % [_nom(str(m.get("emetteur", ""))), _couleur(m.get("version")).to_html(false), m.get("type", ""), _esc(m.get("texte", ""))]
	lbl_flux.text = tf
	if choisi != "" and agents_par_id.has(choisi):
		var a: Dictionary = agents_par_id[choisi]
		var e: Dictionary = etats.get(choisi, {})
		var d: Dictionary = decisions.get(choisi, {})
		var croy: Dictionary = e.get("croyance", {})
		var t := "[b]%s[/b] · %s\n%s · %s\n" % [a["nom"], _esc(a["role"]), ("Agent LLM (%s modèle)" % a.get("modele")) if a["type"] == "llm" else "Agent à règles", a["quartier"]]
		t += "Croyance dans la rumeur : [b]%s[/b]" % ("%.2f" % float(croy["R1"]) if croy.has("R1") else "n'a rien entendu")
		var vp: Dictionary = e.get("version_portee", {})
		var ad: Dictionary = e.get("appris_de", {})
		if vp.has("R1"):
			t += " · version %s" % vp["R1"]
		if ad.has("R1"):
			t += " · apprise de %s" % ad["R1"]
		t += "\nIntention : [b]%s[/b]%s · dernière action : %s\n" % [e.get("intention", a.get("intention", "")), " (arrêtée)" if e.get("choix_definitif", false) else "", e.get("derniere_action", "–")]
		if str(e.get("justification", "")) != "":
			t += "[i]%s[/i]\n" % _esc(e["justification"])
		var docs: Array = e.get("documents", [])
		if docs.size() > 0:
			t += "Documents retrouvés : %s\n" % _esc(", ".join(PackedStringArray(docs)))
		t += "[color=#9aa1ad]Mémoire :\n%s[/color]\n" % _esc("\n".join(PackedStringArray(e.get("souvenirs", []))))
		if str(d.get("reponse_brute", "")) != "":
			t += "[color=#9aa1ad]Réponse brute du modèle :\n%s[/color]" % _esc(d["reponse_brute"])
		lbl_inspect.text = t
