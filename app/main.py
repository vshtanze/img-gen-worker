"""Worker for the GPU PC.

Takes tasks from RabbitMQ one at a time, generates via the ComfyUI API, runs the NSFW check,
uploads the image to S3 via a presigned URL and publishes the result. Never touches the DB.

Pause: create paused.flag (pause.bat) and the worker stops taking new tasks after finishing
the current one. Delete the file (resume.bat) to continue.
"""
import asyncio
import io
import json
import logging
import time
from datetime import datetime, timezone

import aio_pika
import aiohttp
from aio_pika.abc import AbstractIncomingMessage
from PIL import Image

from . import topology
from .comfy import ComfyClient, ComfyError
from .config import Config, load
from .nsfw import NsfwFilter
from .workflow import Workflow

log = logging.getLogger("worker")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Worker:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.workflow = Workflow(cfg)
        self.nsfw = NsfwFilter(cfg.nsfw_model) if cfg.nsfw_enabled else None
        self.paused = False
        self.comfy_ok = False
        self.current_task: str | None = None
        self.consumer_tag: str | None = None

    async def run(self) -> None:
        cfg = self.cfg
        if self.nsfw:
            await asyncio.to_thread(self.nsfw.load)

        async with aiohttp.ClientSession() as session:
            self.session = session
            self.comfy = ComfyClient(cfg.comfy_url, session, cfg.node_output)

            connection = await aio_pika.connect_robust(
                cfg.amqp_url, client_properties={"connection_name": cfg.worker_id}
            )
            async with connection:
                channel = await connection.channel()
                await channel.set_qos(prefetch_count=1)  # strictly one task at a time
                self.exchange = await topology.declare(channel)
                self.queue = await channel.get_queue(topology.Q_TASKS)
                log.info("connected to RabbitMQ as %s", cfg.worker_id)
                await asyncio.gather(self._supervisor(), self._heartbeat_loop())

    # --- task intake control --------------------------------------------

    async def _supervisor(self) -> None:
        """Turns task intake on/off depending on the pause flag and ComfyUI availability."""
        while True:
            self.paused = self.cfg.pause_flag.exists()
            if self.current_task is None:
                self.comfy_ok = await self.comfy.health()
            want = not self.paused and self.comfy_ok

            if want and self.consumer_tag is None:
                self.consumer_tag = await self.queue.consume(self._on_message)
                log.info("accepting tasks")
            elif not want and self.consumer_tag is not None:
                await self.queue.cancel(self.consumer_tag)
                self.consumer_tag = None
                log.info("stopped accepting tasks (%s)", "paused" if self.paused else "ComfyUI unavailable")
            await asyncio.sleep(3)

    async def _heartbeat_loop(self) -> None:
        while True:
            try:
                await self._publish(topology.RK_HEARTBEAT, {
                    "worker_id": self.cfg.worker_id,
                    "gpu": self.cfg.gpu_name,
                    "paused": self.paused,
                    "comfy_ok": self.comfy_ok,
                    "current_task": self.current_task,
                    "ts": _now(),
                })
            except Exception:
                log.exception("heartbeat publish failed")
            await asyncio.sleep(self.cfg.heartbeat_sec)

    # --- publishing ----------------------------------------------------------

    async def _publish(self, routing_key: str, payload: dict) -> None:
        await self.exchange.publish(
            aio_pika.Message(
                body=json.dumps(payload, ensure_ascii=False).encode(),
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            ),
            routing_key=routing_key,
        )

    async def _status(self, task_id: str, state: str, progress: float = 0.0, attempt: int = 1, message: str = "") -> None:
        await self._publish(topology.RK_STATUS, {
            "task_id": task_id, "state": state, "progress": round(progress, 3),
            "attempt": attempt, "message": message, "ts": _now(),
        })

    async def _result(self, payload: dict) -> None:
        payload.setdefault("worker_id", self.cfg.worker_id)
        payload.setdefault("ts", _now())
        await self._publish(topology.RK_RESULT, payload)

    # --- task processing ----------------------------------------------------

    async def _on_message(self, message: AbstractIncomingMessage) -> None:
        try:
            task = json.loads(message.body)
            task_id = task["task_id"]
        except Exception:
            log.error("bad task message, sending to DLQ: %r", message.body[:200])
            await message.reject(requeue=False)
            return

        attempt = int((message.headers or {}).get("x-delivery-count", 0)) + 1
        self.current_task = task_id
        log.info("task %s started (attempt %s)", task_id, attempt)
        try:
            await self._process(task, attempt)
            await message.ack()
        except ComfyError as e:
            if e.retryable:
                log.warning("task %s retryable error: %s", task_id, e)
                await self._safe_status(task_id, "retrying", attempt, e.code)
                await message.nack(requeue=True)
            else:
                log.error("task %s failed: %s", task_id, e)
                await self._result({"task_id": task_id, "state": "failed", "error_code": e.code,
                                    "error_message": e.message, "retryable": False})
                await message.ack()
        except asyncio.TimeoutError:
            log.error("task %s timed out after %ss", task_id, self.cfg.task_timeout_sec)
            await self.comfy.interrupt()
            await self._safe_status(task_id, "retrying", attempt, "timeout")
            await message.nack(requeue=True)
        except Exception:
            log.exception("task %s unexpected error", task_id)
            await self._safe_status(task_id, "retrying", attempt, "error")
            await message.nack(requeue=True)
        finally:
            self.current_task = None

    async def _safe_status(self, task_id: str, state: str, attempt: int, msg: str) -> None:
        try:
            await self._status(task_id, state, attempt=attempt, message=msg)
        except Exception:
            log.exception("status publish failed")

    async def _process(self, task: dict, attempt: int) -> None:
        task_id = task["task_id"]
        await self._status(task_id, "processing", 0.0, attempt, "started")

        workflow, seed = self.workflow.build(task)

        async def on_progress(value: int, maximum: int) -> None:
            fraction = value / maximum if maximum else 0.0
            await self._status(task_id, "processing", fraction, attempt, f"step {value}/{maximum}")

        t0 = time.monotonic()
        image = await asyncio.wait_for(self.comfy.run(workflow, on_progress), self.cfg.task_timeout_sec)
        gen_time = round(time.monotonic() - t0, 1)

        nsfw_score = None
        if self.nsfw:
            nsfw_score = round(await asyncio.to_thread(self.nsfw.score, image), 4)
            if nsfw_score >= self.cfg.nsfw_threshold:
                log.warning("task %s blocked by NSFW filter (%.3f)", task_id, nsfw_score)
                await self._result({"task_id": task_id, "state": "failed", "error_code": "NSFW_OUTPUT_BLOCKED",
                                    "error_message": "output filtered", "nsfw_score": nsfw_score,
                                    "retryable": False})
                return

        width, height = Image.open(io.BytesIO(image)).size
        await self._upload(task["upload_url"], image)

        await self._result({
            "task_id": task_id, "state": "done", "object_key": task["object_key"],
            "width": width, "height": height, "seed": seed,
            "gen_time_sec": gen_time, "nsfw_score": nsfw_score,
        })
        log.info("task %s done in %ss", task_id, gen_time)

    async def _upload(self, url: str, data: bytes) -> None:
        async with self.session.put(url, data=data, headers={"Content-Type": "image/png"}) as r:
            if r.status >= 300:
                body = await r.text()
                raise RuntimeError(f"upload failed: {r.status} {body[:300]}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load()
    try:
        asyncio.run(Worker(cfg).run())
    except KeyboardInterrupt:
        log.info("stopped")


if __name__ == "__main__":
    main()
