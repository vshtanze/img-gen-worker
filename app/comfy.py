"""ComfyUI API client: POST /prompt, progress over WebSocket, image via /history + /view."""
import json
import logging
import uuid
from collections.abc import Awaitable, Callable

import aiohttp

log = logging.getLogger(__name__)

ProgressCb = Callable[[int, int], Awaitable[None]]


class ComfyError(Exception):
    def __init__(self, code: str, message: str, retryable: bool):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retryable = retryable


class ComfyClient:
    def __init__(self, base_url: str, session: aiohttp.ClientSession, output_node: str):
        self.base = base_url
        self.session = session
        self.output_node = output_node

    async def health(self) -> bool:
        try:
            async with self.session.get(
                f"{self.base}/system_stats", timeout=aiohttp.ClientTimeout(total=5)
            ) as r:
                return r.status == 200
        except (aiohttp.ClientError, TimeoutError):
            return False

    async def interrupt(self) -> None:
        try:
            async with self.session.post(f"{self.base}/interrupt", timeout=aiohttp.ClientTimeout(total=5)):
                pass
        except (aiohttp.ClientError, TimeoutError):
            log.warning("interrupt request failed")

    async def run(self, workflow: dict, on_progress: ProgressCb) -> bytes:
        client_id = uuid.uuid4().hex
        ws_url = self.base.replace("http", "ws", 1) + f"/ws?clientId={client_id}"

        async with self.session.ws_connect(ws_url, heartbeat=30, max_msg_size=0) as ws:
            async with self.session.post(
                f"{self.base}/prompt", json={"prompt": workflow, "client_id": client_id}
            ) as r:
                body = await r.text()
                if r.status != 200:
                    # 400 = broken workflow (nodes, models): retrying will not help
                    raise ComfyError("COMFY_BAD_WORKFLOW", body[:500], retryable=False)
                prompt_id = json.loads(body)["prompt_id"]

            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.BINARY:
                    continue  # preview frames, not needed
                if msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    raise ComfyError("COMFY_WS_CLOSED", "websocket closed", retryable=True)
                if msg.type != aiohttp.WSMsgType.TEXT:
                    continue

                event = json.loads(msg.data)
                etype, data = event.get("type"), event.get("data") or {}
                if data.get("prompt_id") not in (None, prompt_id):
                    continue

                if etype == "progress":
                    await on_progress(int(data.get("value", 0)), int(data.get("max", 0)))
                elif etype == "execution_error":
                    raise ComfyError(
                        "COMFY_EXECUTION_ERROR",
                        f"{data.get('exception_type')}: {data.get('exception_message')}",
                        retryable=True,
                    )
                elif etype == "execution_interrupted":
                    raise ComfyError("COMFY_INTERRUPTED", "interrupted", retryable=True)
                elif etype == "execution_success":
                    break
                elif etype == "executing" and data.get("node") is None and data.get("prompt_id") == prompt_id:
                    break

        return await self._fetch_image(prompt_id)

    async def _fetch_image(self, prompt_id: str) -> bytes:
        async with self.session.get(f"{self.base}/history/{prompt_id}") as r:
            history = await r.json()
        try:
            image = history[prompt_id]["outputs"][self.output_node]["images"][0]
        except (KeyError, IndexError) as e:
            raise ComfyError("COMFY_NO_OUTPUT", f"no image in history: {e!r}", retryable=True) from e

        params = {"filename": image["filename"], "subfolder": image.get("subfolder", ""), "type": image.get("type", "output")}
        async with self.session.get(f"{self.base}/view", params=params) as r:
            if r.status != 200:
                raise ComfyError("COMFY_VIEW_FAILED", f"/view -> {r.status}", retryable=True)
            return await r.read()
