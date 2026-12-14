import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _req(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Не задана переменная {name} (см. .env.example)")
    return value


def _path(name: str, default: str) -> Path:
    p = Path(os.environ.get(name, default))
    return p if p.is_absolute() else BASE_DIR / p


@dataclass(frozen=True)
class Config:
    amqp_url: str
    comfy_url: str
    worker_id: str
    gpu_name: str
    workflow_path: Path
    node_positive: str
    node_negative: str
    node_sampler: str
    node_latent: str
    node_output: str
    output_as_preview: bool
    task_timeout_sec: int
    heartbeat_sec: int
    nsfw_enabled: bool
    nsfw_model: str
    nsfw_threshold: float
    pause_flag: Path


def load() -> Config:
    return Config(
        amqp_url=_req("AMQP_URL"),
        comfy_url=os.environ.get("COMFY_URL", "http://127.0.0.1:8000").rstrip("/"),
        worker_id=os.environ.get("WORKER_ID", "pc-3080-01"),
        gpu_name=os.environ.get("GPU_NAME", "RTX 3080"),
        workflow_path=_path("WORKFLOW_PATH", "workflow/qwen_image_api.json"),
        node_positive=os.environ.get("NODE_POSITIVE", "67"),
        node_negative=os.environ.get("NODE_NEGATIVE", "71"),
        node_sampler=os.environ.get("NODE_SAMPLER", "70"),
        node_latent=os.environ.get("NODE_LATENT", "68"),
        node_output=os.environ.get("NODE_OUTPUT", "75"),
        output_as_preview=os.environ.get("OUTPUT_AS_PREVIEW", "1") == "1",
        task_timeout_sec=int(os.environ.get("TASK_TIMEOUT_SEC", "600")),
        heartbeat_sec=int(os.environ.get("HEARTBEAT_SEC", "10")),
        nsfw_enabled=os.environ.get("NSFW_ENABLED", "1") == "1",
        nsfw_model=os.environ.get("NSFW_MODEL", "Falconsai/nsfw_image_detection"),
        nsfw_threshold=float(os.environ.get("NSFW_THRESHOLD", "0.7")),
        pause_flag=_path("PAUSE_FLAG", "paused.flag"),
    )
