from __future__ import annotations

import logging
import threading
from pathlib import Path

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

from app.core.config import settings

logger = logging.getLogger(__name__)

PROVIDER = "huggingface"
MODEL_NAME = "BAAI/bge-m3"
MODEL_VERSION = "onnx-int8"
DIMENSION = 1024

# ONNX export of BAAI/bge-m3 with int8 weights: about 570 MB instead of 2.3 GB, no PyTorch.
_REPOSITORY = "Xenova/bge-m3"
_REVISION = "4de13258303883538bd53b696b452bf8099f0858"
_MODEL_FILE = "onnx/model_int8.onnx"

ort.disable_telemetry_events()


class BgeM3Embedder:
    """bge-m3 dense embeddings on CPU. Files are downloaded once, on first use."""

    def __init__(self, model_dir: Path) -> None:
        self._directory = model_dir / "bge-m3"
        self._lock = threading.Lock()
        self._loaded: tuple[Tokenizer, ort.InferenceSession] | None = None

    def load(self) -> tuple[Tokenizer, ort.InferenceSession]:
        with self._lock:
            if self._loaded is None:
                logger.info("Loading %s (first run downloads about 590 MB)", MODEL_NAME)
                tokenizer = Tokenizer.from_file(self._download("tokenizer.json"))
                tokenizer.no_truncation()
                tokenizer.no_padding()
                options = ort.SessionOptions()
                options.enable_cpu_mem_arena = False  # Return memory between calls.
                session = ort.InferenceSession(
                    self._download(_MODEL_FILE), options, providers=["CPUExecutionProvider"]
                )
                self._loaded = tokenizer, session
                logger.info("%s is ready", MODEL_NAME)
            return self._loaded

    def token_offsets(self, text: str) -> list[tuple[int, int]]:
        tokenizer, _ = self.load()
        return tokenizer.encode(text, add_special_tokens=False).offsets

    def embed(self, text: str) -> list[float]:
        tokenizer, session = self.load()
        encoding = tokenizer.encode(text)
        hidden = session.run(
            ["last_hidden_state"],
            {
                "input_ids": np.array([encoding.ids], dtype=np.int64),
                "attention_mask": np.array([encoding.attention_mask], dtype=np.int64),
            },
        )[0]
        vector = hidden[0, 0]  # bge-m3 uses the CLS token as the dense embedding.
        return (vector / np.linalg.norm(vector)).tolist()

    def _download(self, filename: str) -> str:
        return hf_hub_download(_REPOSITORY, filename, revision=_REVISION, local_dir=self._directory)


embedder = BgeM3Embedder(settings.model_dir)
