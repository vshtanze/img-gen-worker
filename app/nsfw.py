"""Второй рубеж цензуры: классификатор готовой картинки (на CPU, чтобы не занимать видеопамять)."""
import io
import logging

from PIL import Image

log = logging.getLogger(__name__)


class NsfwFilter:
    def __init__(self, model_name: str):
        self.model_name = model_name
        self._pipe = None

    def load(self) -> None:
        from transformers import pipeline  # тяжёлый импорт — только при включённом фильтре

        log.info("loading NSFW model %s (first run downloads it)", self.model_name)
        self._pipe = pipeline("image-classification", model=self.model_name, device=-1)

    def score(self, image_bytes: bytes) -> float:
        """Вероятность класса nsfw, 0..1."""
        if self._pipe is None:
            self.load()
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        for item in self._pipe(image):
            if str(item["label"]).lower() == "nsfw":
                return float(item["score"])
        return 0.0
