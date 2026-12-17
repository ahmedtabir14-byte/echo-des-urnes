"""Bus d'événements.

- BusKafka   : les événements transitent par Apache Kafka (exigence C1).
- BusMemoire : même interface, sans Kafka (tests, démo de secours si Kafka est arrêté).

Les deux exposent :
    await bus.demarrer() / await bus.arreter()
    await bus.publier(topic, evenement_dict)
    async for evt in bus.ecouter([topics]) : ...
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import AsyncIterator, Optional

log = logging.getLogger("echo.bus")


class BusMemoire:
    nom = "memoire"

    def __init__(self, run_id: str = ""):
        self.run_id = run_id
        self._abonnes: list[tuple[Optional[set], asyncio.Queue]] = []

    async def demarrer(self) -> None:
        return None

    async def arreter(self) -> None:
        for _, q in list(self._abonnes):
            q.put_nowait(None)

    async def publier(self, topic: str, evt: dict) -> None:
        for topics, q in list(self._abonnes):
            if topics is None or topic in topics:
                q.put_nowait(evt)

    async def ecouter(self, topics: Optional[list[str]] = None) -> AsyncIterator[dict]:
        q: asyncio.Queue = asyncio.Queue()
        entree = (set(topics) if topics else None, q)
        self._abonnes.append(entree)
        try:
            while True:
                evt = await q.get()
                if evt is None:
                    return
                yield evt
        finally:
            if entree in self._abonnes:
                self._abonnes.remove(entree)


class BusKafka:
    """Publication et consommation via Kafka (aiokafka).

    Chaque événement a pour clé le run_id : tous les événements d'un run restent ordonnés dans
    une même partition. Les consommateurs filtrent sur le run_id, ce qui permet de faire tourner
    plusieurs runs sur le même cluster.
    """
    nom = "kafka"

    def __init__(self, run_id: str, bootstrap: str = "localhost:9092", topics: Optional[list[str]] = None):
        self.run_id = run_id
        self.bootstrap = bootstrap
        self.topics = topics or []
        self._producteur = None
        self._consommateurs: list = []

    async def demarrer(self) -> None:
        from aiokafka import AIOKafkaProducer  # import tardif : Kafka est optionnel

        await self._creer_topics()
        self._producteur = AIOKafkaProducer(
            bootstrap_servers=self.bootstrap,
            value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
            key_serializer=lambda k: k.encode("utf-8"),
            request_timeout_ms=10000,
        )
        await asyncio.wait_for(self._producteur.start(), timeout=15)

    async def _creer_topics(self) -> None:
        try:
            from aiokafka.admin import AIOKafkaAdminClient, NewTopic

            admin = AIOKafkaAdminClient(bootstrap_servers=self.bootstrap, request_timeout_ms=10000)
            await asyncio.wait_for(admin.start(), timeout=15)
            try:
                existants = set(await admin.list_topics())
                nouveaux = [NewTopic(t, num_partitions=1, replication_factor=1)
                            for t in self.topics if t not in existants]
                if nouveaux:
                    await admin.create_topics(nouveaux)
            finally:
                await admin.close()
        except asyncio.TimeoutError:
            raise ConnectionError(f"Kafka injoignable sur {self.bootstrap}")
        except Exception as exc:  # topics déjà créés, droits... : l'auto-création prendra le relais
            if "Unable to bootstrap" in str(exc) or "KafkaConnectionError" in type(exc).__name__:
                raise ConnectionError(f"Kafka injoignable sur {self.bootstrap}") from exc
            log.debug("Création des topics ignorée : %s", exc)

    async def arreter(self) -> None:
        for c in self._consommateurs:
            try:
                await c.stop()
            except Exception:
                pass
        if self._producteur is not None:
            await self._producteur.stop()

    async def publier(self, topic: str, evt: dict) -> None:
        await self._producteur.send(topic, evt, key=self.run_id)

    async def ecouter(self, topics: Optional[list[str]] = None) -> AsyncIterator[dict]:
        from aiokafka import AIOKafkaConsumer

        consommateur = AIOKafkaConsumer(
            *(topics or self.topics),
            bootstrap_servers=self.bootstrap,
            group_id=f"echo-{uuid.uuid4().hex[:8]}",
            auto_offset_reset="earliest",       # on lit tout, puis on filtre sur le run_id
            value_deserializer=lambda b: json.loads(b.decode("utf-8")),
        )
        await consommateur.start()
        self._consommateurs.append(consommateur)
        try:
            async for rec in consommateur:
                evt = rec.value
                if isinstance(evt, dict) and evt.get("run_id") == self.run_id:
                    yield evt
        finally:
            await consommateur.stop()


async def creer_bus(cfg: dict, run_id: str, topics: list[str]):
    """Crée le bus demandé. Si Kafka est demandé mais injoignable, bascule sur le bus mémoire
    (et le signale), pour qu'une démo ne s'effondre jamais."""
    sortie = cfg.get("sortie", {})
    if sortie.get("kafka"):
        bus = BusKafka(run_id, sortie.get("kafka_bootstrap", "localhost:9092"), topics)
        try:
            await bus.demarrer()
            log.info("Bus : Kafka (%s)", bus.bootstrap)
            return bus
        except Exception as exc:
            log.warning("Kafka indisponible (%s) : bascule sur le bus mémoire.", exc)
            try:
                await bus.arreter()
            except Exception:
                pass
    bus = BusMemoire(run_id)
    await bus.demarrer()
    return bus
