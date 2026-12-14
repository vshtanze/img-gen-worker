"""Second moderation layer: classifies the finished image (on CPU, to keep VRAM free)."""
import io
import logging

from PIL import Image

log = logging.getLogger(__name__)


class NsfwFilter:
    def __init__(self, model_name: str):
        self.model_name = model_name
        self._pipe = None

    def load(self) -> None:
        from transformers import pipeline  # heavy import: only when the filter is enabled

        log.info("loading NSFW model %s (first run downloads it)", self.model_name)
        self._pipe = pipeline("image-classification", model=self.model_name, device=-1)

    def score(self, image_bytes: bytes) -> float:
        """Probability of the nsfw class, 0..1."""
        if self._pipe is None:
            self.load()
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        for item in self._pipe(image):
            if str(item["label"]).lower() == "nsfw":
                return float(item["score"])
        return 0.0
