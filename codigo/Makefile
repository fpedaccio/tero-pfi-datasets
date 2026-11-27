.DEFAULT_GOAL := help
SHELL := /bin/bash

PY := uv run python
API_PORT ?= 8000
WEB_PORT ?= 3000

.PHONY: help setup setup-beto setup-gmail dataset seed train train-baseline train-beto \
        eval api web dev test lint gmail-auth gmail-sync outlook-sync outlook-estado purgar demo clean reset \
        loybox-api loybox-alta loybox-sync loybox-estado

help: ## Muestra esta ayuda
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

setup: ## Crea el entorno e instala dependencias base (sin torch)
	uv sync
	@mkdir -p data/raw data/synthetic models docs
	@test -f .env || (cp .env.example .env && echo "-> .env creado desde .env.example")

setup-beto: ## Agrega torch + transformers para la capa 5 con BETO
	uv sync --extra beto

setup-gmail: ## Agrega las librerias del conector Gmail
	uv sync --extra gmail

dataset: ## Descarga el corpus SpaPhish desde Mendeley (verifica SHA-256)
	$(PY) -m antiphishing.ml.download_spaphish

dataset-info: ## Muestra el saneamiento, las particiones y el analisis de sesgos
	$(PY) -m antiphishing.ml.dataset

# Fecha de referencia del buzon publicado.
#
# Se fija para que las metricas de docs/metricas.md sean reproducibles. Sin
# fijarla, el buzon se ancla al reloj de la corrida, y solo cambiar la hora mueve
# el F1 de un tenant entre 0,909 y 0,968: con 27 negativos, un unico falso
# positivo desplaza el FPR 3,7 puntos. Un jurado que corra 'make seed && make
# eval' otro dia obtendria otro numero que el del informe.
#
# Para explorar la varianza a proposito: make seed-ahora
SEED_REFERENCE ?= 2026-08-19T15:00:00

seed: ## Genera el buzon sintetico reproducible (fecha de referencia fija)
	$(PY) -m antiphishing.seed.generator --reference $(SEED_REFERENCE) --reset

seed-ahora: ## Siembra anclado al reloj actual (para medir la varianza temporal)
	$(PY) -m antiphishing.seed.generator --reset

train-baseline: ## Entrena el baseline TF-IDF + LogReg sobre SpaPhish (~2 min)
	$(PY) -m antiphishing.ml.train_baseline

train-beto: ## Fine-tunea BETO multi-task sobre SpaPhish (MPS, ~15 min)
	$(PY) -m antiphishing.ml.train_beto

train: train-baseline train-beto ## Entrena baseline y luego BETO

eval: ## Corre la evaluacion completa y escribe docs/metricas.md
	$(PY) -m antiphishing.eval.evaluate

api: ## Levanta solo la API en :8000
	uv run uvicorn antiphishing.main:app --reload --port $(API_PORT) --app-dir backend

web: ## Levanta solo el frontend en :3000
	cd frontend && npm run dev

dev: ## Levanta API + frontend juntos
	@echo "API  -> http://localhost:$(API_PORT)/docs"
	@echo "Web  -> http://localhost:$(WEB_PORT)"
	@trap 'kill 0' EXIT INT TERM; \
	uv run uvicorn antiphishing.main:app --reload --port $(API_PORT) --app-dir backend & \
	(cd frontend && npm run dev) & \
	wait

test: ## Corre los tests
	uv run pytest -q

lint: ## Formatea y corrige con ruff
	uv run ruff format backend tests
	uv run ruff check --fix backend tests

gmail-auth: ## OAuth de Gmail por terminal (alternativa al boton del panel)
	$(PY) -m antiphishing.ingest.gmail auth

gmail-sync: ## Ingiere correos reales desde Gmail (no escribe nada en la casilla)
	$(PY) -m antiphishing.ingest.gmail sync

outlook-sync: ## Ingiere correos de Outlook / Microsoft 365 (se autoriza desde Ajustes)
	$(PY) -m antiphishing.ingest.graph sync

outlook-estado: ## Estado del conector de Outlook
	$(PY) -m antiphishing.ingest.graph status

purgar: ## Aplica la politica de conservacion (agregar DRY=1 para simular)
	$(PY) -m antiphishing.cli purgar $(if $(DRY),--dry-run,)

# --- Entorno real (correo de una empresa, no el buzon sembrado) --------------- #
#
# Vive en su propia base y con su propia clave maestra: el correo real no se
# mezcla con los datos de la tesis, y las metricas del informe siguen siendo
# reproducibles sobre el buzon sintetico. Ver .env.loybox (no versionado).

loybox-api: ## Levanta la API contra la base real de Loybox
	@test -f .env.loybox || (echo "Falta .env.loybox"; exit 1)
	set -a && . ./.env.loybox && set +a && \
		$(PY) -m uvicorn antiphishing.main:app --port $(API_PORT) --app-dir backend

loybox-alta: ## Crea la empresa Loybox en su base y devuelve el link de acceso
	@test -f .env.loybox || (echo "Falta .env.loybox"; exit 1)
	set -a && . ./.env.loybox && set +a && $(PY) -m antiphishing.provisionar

loybox-sync: ## Ingesta incremental de Gmail contra la base real
	@test -f .env.loybox || (echo "Falta .env.loybox"; exit 1)
	set -a && . ./.env.loybox && set +a && $(PY) -m antiphishing.ingest.gmail sync

loybox-estado: ## Estado del conector y conteo de correos de Loybox
	@test -f .env.loybox || (echo "Falta .env.loybox"; exit 1)
	set -a && . ./.env.loybox && set +a && $(PY) -m antiphishing.ingest.gmail status

demo: ## Guion de demo por CLI, sin frontend (red de seguridad)
	$(PY) -m antiphishing.cli demo

clean: ## Borra caches
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache

reset: ## Borra la base y el buzon sembrado (los modelos quedan)
	rm -f data/antiphishing.db
	rm -rf data/synthetic
	@echo "-> base y buzon borrados. Correr 'make seed'."
