"""Descarga del corpus SpaPhish desde Mendeley Data.

SpaPhish (Bustio-Martinez et al., 2026, DOI 10.17632/hz2d6gz7pc.4, licencia
CC BY 4.0) es el corpus con el que se entrena la capa semantica: 1.395 correos en
espanol -731 phishing y 664 legitimos- anotados por tres expertos con adjudicacion
de un cuarto, con las cinco dimensiones de persuasion de Ferreira, Coventry y
Lenzini (2015) por separado para cada anotador.

La descarga es un modulo del proyecto y no un paso manual del README a proposito:
la reproducibilidad que la Seccion 4 del informe declara sobre los conjuntos de
datos incluye poder rehacer la obtencion, no solo el procesamiento.

    make dataset      # descarga a data/raw/
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import requests

from antiphishing.config import get_settings

DATASET_ID = "hz2d6gz7pc"
DATASET_VERSION = 4
DATASET_DOI = f"10.17632/{DATASET_ID}.{DATASET_VERSION}"
DATASET_CITATION = (
    "BUSTIO-MARTINEZ, Lazaro, et al. SpaPhish: A Spanish Dataset for Phishing and "
    "Psychological Pattern Detection. Mendeley Data, v4, 2026. "
    f"DOI {DATASET_DOI}. Licencia CC BY 4.0."
)

_FILES_ENDPOINT = (
    "https://data.mendeley.com/public-api/datasets/{dataset}/files?folder_id=root&version={version}"
)
_TIMEOUT = 60

# Archivos que el proyecto necesita. El resto del deposito -el reporte HTML de 38
# MB y el PDF del esquema- no se descarga: son documentacion para leer, no insumos
# del pipeline.
#
# El corpus se identifica por ser el unico CSV del deposito y no por su nombre
# exacto. La suposicion inicial fue "SpaPhish dataset-DiB.csv" y el nombre
# publicado es "Spaphish dataset - DiB.csv": distinta capitalizacion y distintos
# espacios. Emparejar por tipo de archivo evita que un renombre del deposito, o
# una diferencia de mayusculas, rompa la descarga en silencio.
AUX_FILES = ("dataset_schema.json", "README.txt")


def is_corpus(filename: str) -> bool:
    return filename.lower().endswith(".csv")


def is_wanted(filename: str) -> bool:
    return is_corpus(filename) or filename in AUX_FILES


def list_files() -> list[dict]:
    """Lista los archivos publicados de la version fijada del dataset."""
    url = _FILES_ENDPOINT.format(dataset=DATASET_ID, version=DATASET_VERSION)
    response = requests.get(url, timeout=_TIMEOUT)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise RuntimeError(f"respuesta inesperada de Mendeley: {type(payload)}")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(destination: Path, only_wanted: bool = True, force: bool = False) -> list[Path]:
    """Descarga los archivos del dataset y verifica su hash SHA-256.

    Mendeley publica el hash de cada archivo, asi que se compara: una descarga
    truncada que pase inadvertida contaminaria el entrenamiento de una forma
    dificil de diagnosticar despues.
    """
    destination.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for entry in list_files():
        name = entry.get("filename", "")
        if only_wanted and not is_wanted(name):
            continue

        details = entry.get("content_details") or {}
        url = details.get("download_url")
        expected_hash = details.get("sha256_hash", "")
        expected_size = int(details.get("size") or 0)
        if not url:
            print(f"  ! {name}: sin URL de descarga, se omite")
            continue

        target = destination / name
        if target.exists() and not force:
            if expected_hash and _sha256(target) == expected_hash:
                print(f"  = {name} ya presente y verificado ({expected_size:,} bytes)")
                written.append(target)
                continue
            print(f"  ~ {name} presente pero con hash distinto: se vuelve a descargar")

        print(f"  > {name} ({expected_size:,} bytes)")
        response = requests.get(url, timeout=_TIMEOUT, stream=True)
        response.raise_for_status()
        with target.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 16):
                handle.write(chunk)

        if expected_hash:
            actual = _sha256(target)
            if actual != expected_hash:
                target.unlink(missing_ok=True)
                raise RuntimeError(
                    f"{name}: el hash no coincide.\n  esperado {expected_hash}\n  obtenido {actual}"
                )
            print("    hash SHA-256 verificado")
        written.append(target)

    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Descarga el corpus SpaPhish")
    parser.add_argument("--all", action="store_true", help="Descarga todos los archivos")
    parser.add_argument("--force", action="store_true", help="Vuelve a descargar")
    args = parser.parse_args(argv)

    settings = get_settings()
    destination = settings.resolve(settings.data_dir / "raw")

    print(f"\nSpaPhish v{DATASET_VERSION} — DOI {DATASET_DOI}")
    print(f"destino: {destination}\n")

    try:
        written = download(destination, only_wanted=not args.all, force=args.force)
    except requests.RequestException as exc:
        print(f"\nERROR de red: {exc}", file=sys.stderr)
        print(
            "El dataset se puede bajar a mano desde "
            f"https://data.mendeley.com/datasets/{DATASET_ID}/{DATASET_VERSION} "
            f"y dejar el CSV en {destination}.",
            file=sys.stderr,
        )
        return 1
    except RuntimeError as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1

    print(f"\n{len(written)} archivo(s) listos.")
    corpus = next((p for p in written if is_corpus(p.name)), None)
    if corpus is not None:
        print(f"corpus: {corpus}")
        print("\nSiguiente paso: make train-baseline")
    else:
        print("ATENCION: no se encontro el CSV del corpus en el deposito.", file=sys.stderr)
    print(f"\nCitar como:\n  {DATASET_CITATION}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
