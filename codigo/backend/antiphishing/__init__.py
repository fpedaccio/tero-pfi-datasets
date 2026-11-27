"""Plataforma antiphishing con arquitectura de IA multicapa para PyMEs.

Proyecto Final de Ingenieria — Pedaccio, F. y Prados, I. — UADE.

El paquete se organiza siguiendo la Figura 1 del informe (arquitectura logica):

    ingest/      conectores de correo (Gmail, buzon sintetico, .eml)
    preprocess/  normalizacion MIME y anonimizacion de PII
    engine/      motor multicapa (capas 1 a 5), fusion y explicacion
    ml/          entrenamiento e inferencia de la capa semantica
    api/         API HTTP que alimenta el panel y la bandeja
    seed/        generador del buzon sintetico determinista
    eval/        metricas, ablacion por capa y latencias
"""

__version__ = "0.1.0"
