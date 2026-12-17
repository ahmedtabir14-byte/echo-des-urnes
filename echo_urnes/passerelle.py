"""Passerelle WebSocket (FastAPI) entre le bus d'événements et la visualisation.

  Kafka (ou bus mémoire) ──> passerelle ──WebSocket──> Godot   (et la page web de secours)
  Godot ──commande──> passerelle ──topic event.injected──> simulation

Un client qui se connecte en cours de run reçoit d'abord un instantané (monde, état de chaque agent,
derniers indicateurs, messages récents), puis le flux en direct.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import deque
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from . import evenements as ev
from .config import RACINE

log = logging.getLogger("echo.passerelle")
COMMANDES = {"dementi", "seconde_rumeur", "debat", "rumeur"}


class Passerelle:
    def __init__(self, bus, run_id: str):
        self.bus = bus
        self.run_id = run_id
        self.clients: set[WebSocket] = set()
        self.monde: dict | None = None
        self.etats: dict[str, dict] = {}
        self.decisions: dict[str, dict] = {}
        self.versions: list[dict] = []
        self.messages: deque = deque(maxlen=80)
        self.communiques: list[dict] = []
        self.indicateurs: dict | None = None
        self.horloge: dict | None = None
        self.fin: list[dict] = []
        self.dernier_t_sim = 0.0
        self.app = self._creer_app()

    # --- état gardé pour les clients qui arrivent en retard ---------------
    def _memoriser(self, evt: dict) -> None:
        topic = evt.get("topic")
        self.dernier_t_sim = evt.get("t_sim", self.dernier_t_sim)
        if topic == ev.T_MONDE:
            self.monde, self.etats, self.decisions, self.versions = evt, {}, {}, []
            self.messages.clear()
            self.communiques, self.indicateurs, self.horloge, self.fin = [], None, None, []
        elif topic == ev.T_CROYANCE:
            self.etats[evt["donnees"]["agent"]] = evt
        elif topic == ev.T_DECISION:
            self.decisions[evt["donnees"]["agent"]] = evt
        elif topic == ev.T_VERSION:
            self.versions.append(evt)
        elif topic == ev.T_MESSAGE:
            self.messages.append(evt)
        elif topic == ev.T_COMMUNIQUE:
            self.communiques.append(evt)
        elif topic == ev.T_INDICATEURS:
            self.indicateurs = evt
        elif topic == ev.T_HORLOGE:
            self.horloge = evt
        elif topic in (ev.T_SCRUTIN, ev.T_FIN):
            self.fin.append(evt)

    def instantane(self) -> list[dict]:
        out = [self.monde] if self.monde else []
        out += list(self.etats.values()) + list(self.decisions.values()) + self.versions + list(self.messages)
        out += self.communiques
        out += [e for e in (self.horloge, self.indicateurs) if e] + self.fin
        return out

    # --- diffusion ----------------------------------------------------------
    async def diffuser(self, evt: dict) -> None:
        self._memoriser(evt)
        if not self.clients:
            return
        texte = json.dumps(evt, ensure_ascii=False)
        for ws in list(self.clients):
            try:
                await ws.send_text(texte)
            except Exception:
                self.clients.discard(ws)

    async def relayer_bus(self) -> None:
        """Consomme TOUS les topics du run sur le bus (Kafka ou mémoire) et les pousse aux clients."""
        async for evt in self.bus.ecouter(ev.TOUS_LES_TOPICS):
            await self.diffuser(evt)

    async def fermer(self) -> None:
        for ws in list(self.clients):
            try:
                await ws.close()
            except Exception:
                pass
        self.clients.clear()

    async def commande(self, d: dict) -> None:
        if d.get("commande") not in COMMANDES:
            return
        evt = ev.Evenement(id=f"cmd-{uuid.uuid4().hex[:8]}", topic=ev.T_INJECTION, run_id=self.run_id,
                           t_sim=self.dernier_t_sim, jour=int(self.dernier_t_sim // 24), t_traitement=time.time(),
                           donnees={"statut": "demande", "origine": "interface", **d}).model_dump()
        await self.bus.publier(ev.T_INJECTION, evt)

    # --- application web ----------------------------------------------------
    def _creer_app(self) -> FastAPI:
        app = FastAPI(title="Écho des urnes - passerelle")
        page = RACINE / "web" / "index.html"

        @app.get("/")
        async def accueil():
            return FileResponse(page)

        @app.get("/etat")
        async def etat():
            return JSONResponse({"run_id": self.run_id, "clients": len(self.clients),
                                 "indicateurs": self.indicateurs["donnees"] if self.indicateurs else None})

        @app.websocket("/ws")
        async def ws_point(ws: WebSocket):
            await ws.accept()
            for evt in self.instantane():
                await ws.send_text(json.dumps(evt, ensure_ascii=False))
            self.clients.add(ws)
            try:
                while True:
                    texte = await ws.receive_text()
                    try:
                        await self.commande(json.loads(texte))
                    except json.JSONDecodeError:
                        pass
            except (WebSocketDisconnect, asyncio.CancelledError):
                pass                                  # client parti, ou arrêt du serveur
            except Exception as exc:
                log.debug("WebSocket fermé : %s", exc)
            finally:
                self.clients.discard(ws)

        return app


async def servir(app: FastAPI, hote: str = "127.0.0.1", port: int = 8765):
    """Lance uvicorn dans la boucle asyncio courante. Retourne (serveur, tâche)."""
    import uvicorn

    serveur = uvicorn.Server(uvicorn.Config(app, host=hote, port=port, log_level="warning", lifespan="off"))
    tache = asyncio.create_task(serveur.serve())
    for _ in range(100):                       # attendre que le port soit ouvert
        if serveur.started:
            break
        await asyncio.sleep(0.05)
    return serveur, tache
