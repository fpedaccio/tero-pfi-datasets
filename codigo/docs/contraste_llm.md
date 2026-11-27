# Contraste del modelo propio con un LLM de Google

- Fecha: 2026-10-23T11:35:44 · mensajes: 208 (respuestas validas del LLM: 208)
- Particion de prueba de SpaPhish, texto anonimizado.

| Modelo | F1 | Precision | Recall | FPR |
|---|---|---|---|---|
| BETO propio | 0.9577 | 0.9808 | 0.9358 | 0.0202 |
| gemini-2.5-flash | 0.9273 | 0.9189 | 0.9358 | 0.0909 |

Acuerdo entre ambos: 0.918 (kappa de Cohen 0.837).

Casos inciertos para el modelo propio (margen < 0.45): 3; acierto propio 0.3333333333333333, acierto LLM 1.0.
