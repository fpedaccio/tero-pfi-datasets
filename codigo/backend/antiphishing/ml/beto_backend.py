"""Respaldo de inferencia con BETO afinado.

Este modulo se importa de forma perezosa desde ``ml/infer.py``: si torch no esta
instalado, el ``ImportError`` se atrapa alla y la cascada sigue con el baseline.
Por eso importa torch al nivel del modulo sin protegerlo -que falle aca es
precisamente la senal que la cascada espera-.

En inferencia se usa CPU por defecto y no MPS. Es deliberado: para un solo correo
el costo de mover los tensores al acelerador supera lo que se ahorra en el
computo, y la API atiende de a un mensaje. MPS se usa en el entrenamiento, donde
los lotes si amortizan la transferencia.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from pathlib import Path

import torch
from transformers import AutoTokenizer

from antiphishing.ml.beto_model import OWN_CONFIG_FILENAME, BetoConfig, BetoMultiTask

logger = logging.getLogger(__name__)

BACKEND_NAME = "beto"


class BetoBackend:
    """Clasificador de la capa 5 basado en el checkpoint propio de BETO."""

    name = BACKEND_NAME

    def __init__(
        self,
        model: BetoMultiTask,
        tokenizer,
        config: BetoConfig,
        device: torch.device,
    ) -> None:
        self._model = model
        self._tokenizer = tokenizer
        self._config = config
        self._device = device
        self._labels = tuple(config.persuasion_labels)

    @classmethod
    def load(cls, directory: Path | str) -> BetoBackend | None:
        """Carga el checkpoint. Devuelve None si el directorio no esta completo."""
        path = Path(directory)
        config_file = path / OWN_CONFIG_FILENAME
        encoder_config = path / "config.json"
        weights_file = path / "model.pt"

        faltantes = [f.name for f in (config_file, encoder_config, weights_file) if not f.exists()]
        if faltantes:
            logger.info("beto: checkpoint incompleto en %s (falta %s)", path, faltantes)
            return None

        config = BetoConfig.from_dict(json.loads(config_file.read_text()))
        # ``load_pretrained=False`` evita bajar los pesos originales de Hugging
        # Face solo para sobrescribirlos con los afinados en el paso siguiente.
        # ``local_config_dir`` hace que la arquitectura tambien se lea del disco:
        # sin eso, la inferencia necesitaba red aunque el checkpoint estuviera
        # completo, y la demo dejaba de funcionar sin internet.
        model = BetoMultiTask(config, load_pretrained=False, local_config_dir=path)

        state = torch.load(weights_file, map_location="cpu", weights_only=True)
        missing, unexpected = model.load_state_dict(state, strict=False)
        if missing or unexpected:
            logger.warning(
                "beto: el estado no encaja del todo (faltan %s, sobran %s)",
                len(missing),
                len(unexpected),
            )
        model.eval()

        # ``local_files_only`` para que un checkpoint incompleto falle rapido y
        # visiblemente, en lugar de salir a la red a completar lo que falte.
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        return cls(model, tokenizer, config, torch.device("cpu"))

    @property
    def threshold(self) -> float:
        """Umbral calibrado sobre validacion durante el entrenamiento."""
        return self._config.threshold

    @torch.no_grad()
    def predict(self, text: str) -> tuple[float, Mapping[str, float]]:
        """Devuelve (probabilidad de phishing, dimensiones de persuasion)."""
        encoded = self._tokenizer(
            text,
            truncation=True,
            padding="max_length",
            max_length=self._config.max_length,
            return_tensors="pt",
        )
        input_ids = encoded["input_ids"].to(self._device)
        attention_mask = encoded["attention_mask"].to(self._device)

        phishing_logit, persuasion_logits = self._model(input_ids, attention_mask)
        probability = float(torch.sigmoid(phishing_logit).item())
        persuasion_values = torch.sigmoid(persuasion_logits).squeeze(0).tolist()

        persuasion = {
            label: float(value)
            for label, value in zip(self._labels, persuasion_values, strict=False)
        }
        return probability, persuasion
