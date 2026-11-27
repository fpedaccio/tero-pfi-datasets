# Metricas del prototipo

> Generado por `make eval`. No editar a mano: se reescribe en cada corrida.

- Fecha: 2026-10-24T15:52:15
- Respaldo semantico activo: `beto`
- Duracion de la evaluacion: 19.1 s

## Umbrales operativos

Se reportan dos definiciones de acierto, porque el sistema tiene dos
respuestas distintas y promediarlas oculta informacion:

- **Senalizacion** (riesgo >= sospechoso): marca el correo en la bandeja
  sin notificar. Conviene que sea sensible.
- **Alerta** (riesgo >= riesgoso): dispara notificacion. Conviene que sea
  especifica.

Un cambio de datos bancarios legitimo *debe* caer en senalizacion y no en
alerta. Con una sola metrica, ese comportamiento correcto se contaria como
error.

## Capa 5: modelo semantico sobre SpaPhish

| Modelo | F1 | Precision | Recall | ROC-AUC | FPR | Entrenamiento |
|---|---|---|---|---|---|---|
| TF-IDF + reg. logistica | 0.9484 | 0.9712 | 0.9266 | 0.9915 | 0.0303 | 0.7 min |
| BETO multi-tarea | 0.9577 | 0.9808 | 0.9358 | 0.9795 | 0.0202 | 3.2 min |

Particion de prueba, umbral calibrado sobre validacion con techo de
falsos positivos del 5 %.

### Dimensiones de persuasion — baseline

F1 macro **0.7543**, micro **0.8825**.

| Dimension | F1 | Precision | Recall | Prevalencia |
|---|---|---|---|---|
| authority | 0.962 | 0.945 | 0.979 | 0.92 |
| social_proof | 0.263 | 0.227 | 0.312 | 0.08 |
| liking_similarity_deception | 0.933 | 0.882 | 0.989 | 0.88 |
| commitment_integrity_reciprocation | 0.753 | 0.763 | 0.744 | 0.38 |
| distraction | 0.861 | 0.845 | 0.877 | 0.75 |

### Dimensiones de persuasion — BETO

F1 macro **0.7490**, micro **0.8466**.

| Dimension | F1 | Precision | Recall | Prevalencia |
|---|---|---|---|---|
| authority | 0.960 | 0.923 | 1.000 | 0.92 |
| social_proof | 0.312 | 0.188 | 0.938 | 0.08 |
| liking_similarity_deception | 0.933 | 0.875 | 1.000 | 0.88 |
| commitment_integrity_reciprocation | 0.677 | 0.564 | 0.846 | 0.38 |
| distraction | 0.862 | 0.820 | 0.910 | 0.75 |

### Acuerdo entre anotadores de SpaPhish

El informe califica al corpus de alta confiabilidad por su anotacion
triple con adjudicacion. Estas son las cifras observadas, que
contextualizan el F1 alcanzable por dimension: ninguna metrica puede
superar consistentemente el acuerdo humano.

| Dimension | Acuerdo unanime | Kappa de Fleiss | Prevalencia |
|---|---|---|---|
| authority | 0.791 | 0.352 | 0.920 |
| social_proof | 0.843 | 0.498 | 0.102 |
| liking_similarity_deception | 0.770 | 0.283 | 0.912 |
| commitment_integrity_reciprocation | 0.656 | 0.515 | 0.362 |
| distraction | 0.808 | 0.656 | 0.750 |

## Motor completo sobre el buzon sintetico

### Distribuidora Andina SA (`tenant-andina`)

| Umbral | Precision | Recall | F1 | FPR | VP | FP | VN | FN |
|---|---|---|---|---|---|---|---|---|
| Senalizacion | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 16 | 0 | 27 | 0 |
| Alerta | 1.0000 | 0.8125 | 0.8966 | 0.0000 | 13 | 0 | 27 | 3 |

Riesgo promedio: phishing **82.0**, legitimo **12.24**. Separacion entre el ataque menos riesgoso y el legitimo mas riesgoso: **9.25** puntos.

**Cobertura de capas esperadas:** 16/16 escenarios activaron todas las capas que su diseno declara (100%).

#### Latencia por capa

| Capa | p50 (ms) | p95 (ms) | max (ms) |
|---|---|---|---|
| 1 · Analisis conductual del remitente | 0.28 | 0.42 | 0.85 |
| 2 · Grafo de relaciones remitente/destinatario | 0.20 | 0.62 | 5.63 |
| 3 · Dominios homograficos | 0.02 | 1.85 | 1.97 |
| 4 · Anomalias temporales | 0.16 | 0.32 | 0.47 |
| 5 · Semantica de intencion | 32.46 | 35.85 | 46.90 |

Suma de medianas: **33.1 ms** por correo.

#### Detalle por escenario

| Escenario | Verdad | Riesgo | Nivel | Esperadas | Activadas | Faltan |
|---|---|---|---|---|---|---|
| tld_swap_proveedor | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| cambio_cbu_en_hilo | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| spear_gift_cards | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| phishing_banco_masivo | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| bec_display_name_gerente | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| homoglifo_cirilico_interno | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| homografo_proveedor | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| rafaga_remitente_nuevo_3 | phishing | 82.5 | critico | [2, 4, 5] | [2, 3, 4, 5] | — |
| proveedor_fuera_de_horario | phishing | 82.0 | critico | [1, 4, 5] | [1, 4, 5] | — |
| credenciales_workspace | phishing | 78.3 | riesgoso | [2, 5] | [2, 3, 5] | — |
| cuenta_comprometida | phishing | 77.8 | riesgoso | [1, 4, 5] | [1, 4, 5] | — |
| arca_falso | phishing | 72.7 | riesgoso | [2, 3, 5] | [2, 3, 5] | — |
| rafaga_remitente_nuevo_1 | phishing | 66.0 | riesgoso | [2, 4, 5] | [2, 3, 4, 5] | — |
| reply_to_divergente | phishing | 56.6 | sospechoso | [1, 5] | [1, 5] | — |
| factura_falsa_adjunto | phishing | 56.1 | sospechoso | [2, 5] | [2, 3, 5] | — |
| rafaga_remitente_nuevo_2 | phishing | 40.1 | sospechoso | [2, 4, 5] | [2, 3, 4, 5] | — |
| legitimo_proveedor_nuevo | legitimo | 24.5 | limpio | [] | [2, 5] | — |
| legitimo_deposito_temprano | legitimo | 19.3 | limpio | [] | [1, 2, 5] | — |
| legitimo_gerente_urgente | legitimo | 12.4 | limpio | [] | [1, 5] | — |
| legitimo_arca_real | legitimo | 5.2 | limpio | [] | [4, 5] | — |
| legitimo_cambio_cbu_verificado | legitimo | 0.1 | limpio | [] | [5] | — |

### Estudio Contable Rivas (`tenant-rivas`)

| Umbral | Precision | Recall | F1 | FPR | VP | FP | VN | FN |
|---|---|---|---|---|---|---|---|---|
| Senalizacion | 0.6667 | 1.0000 | 0.8000 | 0.0435 | 2 | 1 | 22 | 0 |
| Alerta | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 2 | 0 | 23 | 0 |

Riesgo promedio: phishing **100.0**, legitimo **11.84**. Separacion entre el ataque menos riesgoso y el legitimo mas riesgoso: **63.0** puntos.

**Cobertura de capas esperadas:** 2/2 escenarios activaron todas las capas que su diseno declara (100%).

#### Latencia por capa

| Capa | p50 (ms) | p95 (ms) | max (ms) |
|---|---|---|---|
| 1 · Analisis conductual del remitente | 0.27 | 0.40 | 0.43 |
| 2 · Grafo de relaciones remitente/destinatario | 0.23 | 0.44 | 0.98 |
| 3 · Dominios homograficos | 0.01 | 0.32 | 0.52 |
| 4 · Anomalias temporales | 0.15 | 0.32 | 0.36 |
| 5 · Semantica de intencion | 32.20 | 36.29 | 37.18 |

Suma de medianas: **32.9 ms** por correo.

#### Detalle por escenario

| Escenario | Verdad | Riesgo | Nivel | Esperadas | Activadas | Faltan |
|---|---|---|---|---|---|---|
| homografo_arca_rivas | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| bec_socia_display_name | phishing | 100.0 | critico | [2, 3, 5] | [2, 3, 5] | — |
| legitimo_cliente_consulta | legitimo | 11.4 | limpio | [] | [1, 5] | — |

## Ablacion por capa

Se apaga una capa por vez y se vuelve a medir. Una capa apagada no
aporta un cero al promedio: declara confianza nula y la fusion la
excluye, de modo que la caida mide el aporte de la capa y no el efecto
de meter un cero en una media ponderada.

### `tenant-andina`

Motor completo: F1 de senalizacion **1.0000**, F1 de alerta **0.8966**.

| Capa apagada | F1 senalizacion | Caida | F1 alerta | Caida | Recall senal. | FPR |
|---|---|---|---|---|---|---|
| 1 · Analisis conductual del remitente | 0.9677 | +0.0323 | 0.8148 | +0.0817 | 0.9375 | 0.0000 |
| 2 · Grafo de relaciones remitente/destinatario | 0.9677 | +0.0323 | 0.8966 | +0.0000 | 0.9375 | 0.0000 |
| 3 · Dominios homograficos | 0.8649 | +0.1351 | 0.9333 | -0.0368 | 1.0000 | 0.1852 |
| 4 · Anomalias temporales | 1.0000 | +0.0000 | 0.9677 | -0.0712 | 1.0000 | 0.0000 |
| 5 · Semantica de intencion | 0.8235 | +0.1765 | 0.6667 | +0.2299 | 0.8750 | 0.1481 |

#### Cada capa por si sola

| Unica capa activa | F1 | Precision | Recall |
|---|---|---|---|
| 1 · Analisis conductual del remitente | 0.2222 | 0.2727 | 0.1875 |
| 2 · Grafo de relaciones remitente/destinatario | 0.7222 | 0.6500 | 0.8125 |
| 3 · Dominios homograficos | 0.8571 | 1.0000 | 0.7500 |
| 4 · Anomalias temporales | 0.4545 | 0.8333 | 0.3125 |
| 5 · Semantica de intencion | 0.8235 | 0.7778 | 0.8750 |

## Limitaciones de esta evaluacion

0. **Varianza por el tamano de la muestra.** El conjunto de escenarios es
   chico: con 27 correos legitimos, un unico falso positivo desplaza el FPR
   3,7 puntos, y con 16 ataques un solo caso mueve el F1 varios puntos. Por
   eso `make seed` fija la fecha de referencia del buzon: sin fijarla, solo
   cambiar la hora de la corrida mueve el F1 de un tenant entre 0,909 y
   0,968. Las cifras de este informe corresponden a la referencia fija;
   `make seed-ahora` permite medir esa varianza a proposito. Conviene leer
   los conteos absolutos de la matriz de confusion antes que las
   proporciones.
1. El buzon es **sintetico y propio**: sus escenarios los diseno el mismo
   equipo que construyo el motor, asi que las cifras sobre el son una
   prueba de que el sistema hace lo que se propuso, no una estimacion de
   su desempeno frente a ataques reales no vistos.
2. Las cifras de SpaPhish si son sobre una particion de prueba aislada, con
   control de fuga por agrupamiento de casi-duplicados, pero miden **solo la
   capa 5**: no hay corpus publico con el contexto organizacional que
   necesitan las capas 1, 2 y 4.
3. El conjunto de escenarios es chico (decenas), asi que un solo caso mueve
   varios puntos de F1. Conviene leer los conteos absolutos, no solo las
   proporciones.
4. El sesgo de dominio no se puede estimar con un unico corpus: exige el
   conjunto propio generado por el uso de la plataforma, que el informe
   planifica y todavia no existe.
5. **Los falsos positivos de senalizacion son de cola horaria.** Los que
   quedan provienen de correos legitimos ubicados en la cola de la
   distribucion horaria de su remitente: con diez o veinte correos de
   historial, las ventanas a mas de dos desvios estan vacias, asi que la
   capa 1 informa -correctamente- que ese remitente nunca escribio a esa
   hora. Es discutible si contarlo como error: un proveedor con diez correos
   todos entre las 9 y las 18 escribiendo a las 20:30 es efectivamente
   inusual. Se cuentan como falsos positivos porque el correo es legitimo,
   y se deja constancia de que el nivel alcanzado es *sospechoso* -marca
   visual, sin notificar- y no *alerta*.
