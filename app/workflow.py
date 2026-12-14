"""Fills task parameters into the ComfyUI API workflow.
ComfyUI itself is not reconfigured: only a copy of the JSON is changed before sending."""
import copy
import json
import random

from .config import Config


class Workflow:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.template: dict = json.loads(cfg.workflow_path.read_text(encoding="utf-8"))
        for node_id in (
            cfg.node_positive, cfg.node_negative, cfg.node_sampler, cfg.node_latent, cfg.node_output,
        ):
            if node_id not in self.template:
                raise ValueError(f"Node {node_id} not found in {cfg.workflow_path.name}")

    def build(self, task: dict) -> tuple[dict, int]:
        """Returns (workflow for POST /prompt, seed used)."""
        cfg = self.cfg
        wf = copy.deepcopy(self.template)
        params = task.get("params") or {}

        wf[cfg.node_positive]["inputs"]["text"] = task["prompt"]
        negative = task.get("negative_prompt")
        if negative:
            wf[cfg.node_negative]["inputs"]["text"] = negative

        sampler = wf[cfg.node_sampler]["inputs"]
        seed = params.get("seed")
        if seed is None:
            seed = random.randint(0, 2**50)
        sampler["seed"] = int(seed)
        for src, dst in (("steps", "steps"), ("cfg", "cfg"), ("sampler", "sampler_name"), ("scheduler", "scheduler")):
            if params.get(src) is not None:
                sampler[dst] = params[src]

        latent = wf[cfg.node_latent]["inputs"]
        for key in ("width", "height"):
            if params.get(key):
                latent[key] = int(params[key])

        out = wf[cfg.node_output]
        if cfg.output_as_preview:
            # PreviewImage writes to ComfyUI's temp folder instead of piling files up in output/
            out["class_type"] = "PreviewImage"
            out["inputs"] = {"images": out["inputs"]["images"]}
        else:
            out["inputs"]["filename_prefix"] = f"tgbot/{task['task_id']}"

        return wf, int(seed)
