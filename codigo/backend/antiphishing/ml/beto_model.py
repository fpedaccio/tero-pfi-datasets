"""Arquitectura multi-tarea sobre BETO.

Un unico codificador BETO (``dccuchile/bert-base-spanish-wwm-cased``) con dos
cabezas:

    cabeza A -> phishing / legitimo            (1 salida, BCE)
    cabeza B -> 5 dimensiones de persuasion    (5 salidas, BCE multi-etiqueta)

Se eligio multi-tarea y no dos modelos separados por tres razones.

La primera es de datos: 1.394 correos son pocos para fine-tunear un modelo de 110
millones de parametros. Las dos tareas comparten la senal util -un correo que
invoca autoridad y fabrica urgencia es, casi siempre, phishing- y aprenderlas
juntas actua como regularizacion. Cada cabeza ve las etiquetas de la otra a traves
del codificador compartido.

La segunda es de producto: la Seccion 3.3 exige explicar cada deteccion en lenguaje
claro. Un modelo binario dice "82 % phishing" y no hay como redactar un motivo con
eso. Con las dimensiones de persuasion la alerta puede decir *por que* funciona el
engano -apela a la autoridad de un superior y fabrica urgencia-, que es la
diferencia entre un puntaje y una explicacion.

La tercera es de costo: una sola pasada del codificador produce las dos salidas.
Dos modelos separados duplicarian la latencia de inferencia, que en un flujo que
evalua correo entrante importa.

El archivo define la arquitectura y nada mas: lo comparten el entrenamiento
(``train_beto.py``) y la inferencia (``beto_backend.py``), para que no puedan
divergir.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import torch
from torch import nn
from transformers import AutoConfig, AutoModel

BETO_CHECKPOINT = "dccuchile/bert-base-spanish-wwm-cased"

# Nombre del archivo con la configuracion propia del proyecto.
#
# NO puede llamarse config.json: ese nombre lo reserva transformers para la
# configuracion del codificador, y si se lo ocupa, ``AutoConfig.from_pretrained``
# sobre el directorio del checkpoint lee la configuracion equivocada.
OWN_CONFIG_FILENAME = "antiphishing.json"


@dataclass
class BetoConfig:
    """Configuracion que se guarda junto al checkpoint.

    Se persiste para que la inferencia reconstruya exactamente la arquitectura
    que se entreno, sin que haya que mantener sincronizados dos lugares.
    """

    base_model: str = BETO_CHECKPOINT
    num_persuasion: int = 5
    max_length: int = 256
    dropout: float = 0.15
    persuasion_labels: tuple[str, ...] = ()
    # Umbral binario calibrado sobre validacion.
    threshold: float = 0.5
    version: str = "0.1.0"

    def as_dict(self) -> dict:
        payload = asdict(self)
        payload["persuasion_labels"] = list(self.persuasion_labels)
        return payload

    @classmethod
    def from_dict(cls, payload: dict) -> BetoConfig:
        data = dict(payload)
        data["persuasion_labels"] = tuple(data.get("persuasion_labels") or ())
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


class BetoMultiTask(nn.Module):
    """BETO con cabeza binaria y cabeza multi-etiqueta de persuasion."""

    def __init__(
        self,
        config: BetoConfig,
        load_pretrained: bool = True,
        local_config_dir: Path | str | None = None,
    ) -> None:
        super().__init__()
        self.config = config

        if load_pretrained:
            self.encoder = AutoModel.from_pretrained(config.base_model)
        else:
            # Al cargar un checkpoint propio no hay que bajar los pesos
            # preentrenados: se sobrescriben enseguida con los afinados.
            #
            # ``local_config_dir`` evita una llamada de red al cargar. Sin el, la
            # configuracion del codificador se resolvia por el identificador del
            # modelo en Hugging Face, asi que la inferencia necesitaba internet
            # aunque el checkpoint estuviera completo en disco. Eso rompia la
            # propiedad de que la demo funciona sin red, que es justamente lo que
            # hay que garantizar el dia de una exposicion.
            source = str(local_config_dir) if local_config_dir else config.base_model
            self.encoder = AutoModel.from_config(
                AutoConfig.from_pretrained(source, local_files_only=bool(local_config_dir))
            )

        hidden = self.encoder.config.hidden_size
        self.dropout = nn.Dropout(config.dropout)
        self.phishing_head = nn.Linear(hidden, 1)
        self.persuasion_head = nn.Linear(hidden, config.num_persuasion)

    def forward(
        self, input_ids: torch.Tensor, attention_mask: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Devuelve (logit de phishing, logits de persuasion)."""
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)

        # Se agrupa por promedio enmascarado en lugar de tomar el token [CLS].
        # Con un corpus chico el [CLS] no llega a especializarse durante el
        # fine-tune, y el promedio sobre los tokens reales -excluyendo el
        # relleno- resulta mas estable.
        hidden_states = outputs.last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden_states.dtype)
        summed = (hidden_states * mask).sum(dim=1)
        counts = mask.sum(dim=1).clamp(min=1e-9)
        pooled = self.dropout(summed / counts)

        return self.phishing_head(pooled).squeeze(-1), self.persuasion_head(pooled)


def device_for_training() -> torch.device:
    """Elige el mejor dispositivo disponible.

    En Apple Silicon usa MPS, que hace del fine-tune un trabajo de minutos en
    lugar de horas y es lo que vuelve viable entrenar el modelo propio en la
    maquina de desarrollo, sin nube ni presupuesto de GPU.
    """
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")
