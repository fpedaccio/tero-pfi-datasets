# Cómo funciona la plataforma

Documento de referencia para entender el sistema sin tener que leer todo el
código. Va de lo general a lo concreto: primero el recorrido del dato, después
cada capa con ejemplos reales del buzón sembrado, después la matemática de la
fusión con un caso resuelto, y al final cómo verificar cada afirmación.

Si buscás otra cosa:

- **Arrancar rápido** → [`../README.md`](../README.md)
- **Correspondencia con el informe y decisiones que se apartan de él** → [`arquitectura.md`](arquitectura.md)
- **Qué se construyó, en qué orden y qué bugs aparecieron** → [`bitacora.md`](bitacora.md)
- **Presentar la demo** → [`guion-demo.md`](guion-demo.md)
- **Números** → `metricas.md` (lo genera `make eval`)

---

## 1. El recorrido de un correo, de punta a punta

```
   ┌─ Gmail (API oficial)  ─┐
   ├─ Buzón sintético      ─┤──▶  NormalizedEmail
   └─ Archivos .eml        ─┘      (ingest/base.py)
                                        │
                                        ▼
                            Preprocesamiento MIME
                            (preprocess/mime.py)
                                        │
                                        ▼
                       Anonimización de PII ──────────┐
                       (preprocess/pii.py)            │  mapa marcador→valor
                                        │             │  cifrado con clave
                                        │             │  derivada del tenant
                                        ▼             ▼
                  ┌──────────────────────────────────────┐
                  │  Motor multicapa (engine/)           │
                  │                                      │
                  │  Capa 1 ─┐                           │
                  │  Capa 2 ─┤                           │
                  │  Capa 3 ─┼──▶ cada una devuelve un   │
                  │  Capa 4 ─┤    LayerScore con puntaje,│
                  │  Capa 5 ─┘    confianza y evidencia  │
                  └──────────────────────────────────────┘
                                        │
                                        ▼
                    Fusión ponderada por confianza
                    + refuerzos de interacción
                    (engine/fusion.py)
                                        │
                                        ▼
                    Explicación en castellano y acciones
                    (engine/explain.py)
                                        │
                        ┌───────────────┴───────────────┐
                        ▼                               ▼
                Bandeja del usuario            Panel de administración
```

El código que orquesta esto es [`pipeline.py`](../backend/antiphishing/pipeline.py).
**Todo** pasa por ahí: la bandeja, el análisis en vivo de la interfaz, el conector
Gmail y la evaluación del experimento. Que sea un solo camino no es prolijidad: es
lo que garantiza que las métricas del informe midan el mismo código que corre en
la demo.

### El contrato que sostiene todo

Cada capa implementa una única función:

```python
def analyze(self, email: NormalizedEmail, ctx: AnalysisContext) -> LayerScore
```

Y devuelve:

```python
LayerScore(
    layer=3,
    score=0.92,        # cuánto riesgo ve, de 0 a 1
    confidence=1.00,   # cuánto vale su opinión, de 0 a 1
    signals=(...),     # la evidencia, con el texto que verá el usuario
    latency_ms=0.4,
)
```

**La separación entre `score` y `confidence` es la decisión central del diseño.**
Permite que una capa diga "no sé" en lugar de "está limpio", que son cosas
distintas. Un tenant recién conectado no tiene historial, así que las capas 1, 2 y
4 devuelven `confidence=0`. Si en cambio devolvieran `score=0` con confianza
plena, todo mensaje quedaría en verde por falta de datos: el peor falso negativo
posible, justo el día que se conecta un cliente nuevo.

Las capas nunca tocan la base de datos. Reciben un `AnalysisContext` que trae un
`TenantKnowledge`, que es un `Protocol`. El repositorio de SQLite lo implementa en
producción; los tests lo implementan con un objeto en memoria de treinta líneas
(ver `ConocimientoFalso` en [`test_engine.py`](../tests/test_engine.py)). Ese corte
es lo que hace que las capas se puedan probar sin levantar nada.

---

## 2. Las cinco capas, con ejemplos del buzón

Los ejemplos son escenarios reales de `make seed`, así que se pueden reproducir.

### Capa 1 · Análisis conductual del remitente

**Qué mide:** cuánto se desvía este mensaje del comportamiento histórico de
*este* remitente.

**Señales:**

| Código | Qué detecta |
|---|---|
| `SENDER_UNUSUAL_HOUR` | Escribe a una hora que casi nunca usó |
| `SENDER_MAILER_CHANGED` | Otro programa de correo del habitual |
| `SENDER_SIGNATURE_MISMATCH` | El cierre no se parece a su firma de siempre |
| `SENDER_REPLY_TO_NOVEL` | Si respondés, la respuesta va a otro dominio |
| `SENDER_DISPLAY_NAME_NOVEL` | Esa dirección siempre usó otro nombre visible |
| `SENDER_DORMANT_WAKE` | Cuenta dormida que se despierta |

**Cómo mide la hora:** guarda un histograma de 24 posiciones por remitente. Para
juzgar un mensaje mira la **proporción del historial en una ventana de ±1 hora**,
de forma circular (las 23 y las 0 son vecinas). Si esa proporción es menor que la
del azar (3/24 = 12,5 %), la hora es anómala:

```
anomalía = 1 − min(1, proporción_en_ventana / 0.125)
```

Se usa una ventana y no la hora exacta porque nadie envía siempre al mismo minuto.

**Confianza:** proporcional al historial. Con menos de 5 correos previos el perfil
no es estadísticamente útil y la capa lo declara bajando su confianza a menos de
0,4, con una nota que dice "la evidencia conductual es preliminar".

**El caso que sólo esta capa ve:** `cuenta_comprometida`. El remitente es
`rodolfo.ferreyra@arriba.com.ar` — real. El dominio es real. SPF, DKIM y DMARC dan
`pass`. Es la cuenta verdadera del proveedor, tomada por un tercero. Lo único que
cambió es el comportamiento: escribe a las 3 de la mañana cuando siempre escribe a
las 9, desde otro programa, sin su firma. Ninguna señal de dominio ni de
autenticación puede verlo.

Archivo: [`layer1_behavior.py`](../backend/antiphishing/engine/layer1_behavior.py)

---

### Capa 2 · Grafo de relaciones

**Qué mide:** la novedad y la fragilidad del vínculo entre el remitente y la
casilla que recibió.

El grafo se construye del historial: cada arista guarda cuántos correos hubo,
desde cuándo, y si el vínculo es recíproco.

| Código | Qué detecta |
|---|---|
| `GRAPH_FIRST_CONTACT_NEW_DOMAIN` | Primer correo desde ese dominio |
| `GRAPH_FIRST_CONTACT_KNOWN_DOMAIN` | Primer contacto con esa casilla, dominio ya conocido |
| `GRAPH_INTERNAL_WITHOUT_HISTORY` | Dice ser interno pero nunca escribió a esa casilla |
| `GRAPH_WEAK_LINK` | Menos de 3 correos previos |
| `GRAPH_NOT_RECIPROCAL` | La casilla nunca le respondió |
| `GRAPH_NARROW_FANOUT` | Habla con una sola persona de la empresa |
| `GRAPH_ISOLATED_TARGET` | Un solo destinatario, sin copias, sin contacto previo |

**Por qué el primer contacto pesa poco por sí solo:** un primer contacto es
normalísimo — toda relación comercial empieza con uno. Marcarlo como riesgoso
generaría el diluvio de falsos positivos que la Sección 2.1.4 del informe le
critica a los métodos heurísticos. La capa lo puntúa moderado (< 0,75) y el peso
real aparece cuando se combina con un pedido sensible, que resuelve la fusión.

**El `fanout` es la señal más interesante:** un proveedor real suele hablar con
varias personas de la empresa; un impostor concentra su atención en una sola. Es
más robusto que la antigüedad del vínculo por sí sola.

**Confianza:** crece con el volumen de historial del tenant. Sin grafo devuelve 0.

Archivo: [`layer2_graph.py`](../backend/antiphishing/engine/layer2_graph.py)

---

### Capa 3 · Dominios homográficos y suplantación visual

**Qué mide:** cuánto se parece el dominio remitente —y el nombre visible— a algo
legítimo, sin ser lo mismo.

Distingue **seis formas de parecido**, de la más fuerte a la más débil:

| Forma | Ejemplo | Peso |
|---|---|---|
| 1. Homoglifo | `аndina.com.ar` con «а» cirílica (U+0430) | 0,97 |
| 2. Distancia de edición ≤ 2 | `ariiba.com.ar` por `arriba.com.ar` | 0,92 / 0,74 |
| 3. Sustitución de sufijo | `arriba.com` por `arriba.com.ar` | 0,86 |
| 4. Prefijo de marca | `arriba-insumos.com.ar`, `bancodelplata-online.com` | 0,70 |
| 5. Marca como token | `direccion-andina.com` | 0,60 |
| 6. Nombre visible suplantado | «Martín Bilbao» desde una cuenta de Gmail | 0,90 |

**Cómo detecta homoglifos:** primero decodifica punycode (un homoglifo viaja como
`xn--ndina-...`), después normaliza los caracteres confundibles a su equivalente
latino con un mapa acotado de cirílico, griego y latino extendido, y compara. Si
tras normalizar coincide **exacto** con un dominio legítimo, es intencional por
construcción: nadie registra eso por error.

**La forma 6 es el vector que la autenticación no alcanza.** El escenario
`bec_display_name_gerente` sale de una cuenta de Gmail real, con SPF, DKIM y DMARC
en verde. El único engaño es que dice llamarse como el gerente. La Sección 2.1.3
del informe argumenta esto y el buzón lo demuestra con datos.

**Corte temprano:** si el dominio remitente ya es uno de los conocidos del tenant,
la capa devuelve 0 sin evaluar parecidos — un dominio no puede parecerse a sí
mismo. Eso es lo que mantiene el falso positivo de esta capa en cero sobre el
tráfico habitual, que es la mayor parte del correo.

**Confianza (y acá hubo una corrección importante):**

| Situación | Confianza | Por qué |
|---|---|---|
| Dominio en el conjunto conocido | 1,0 | "Este dominio lo conocemos" es informativo |
| Encontró un parecido concreto | 1,0 | Afirma con seguridad |
| **Dominio desconocido que no se parece a nada** | **0,3** | La capa no tiene información |

El último caso estaba mal: devolvía confianza 1,0. **Lo descubrió el estudio de
ablación**, que mostró que apagar la capa 3 *mejoraba* el F1 de alerta. La causa:
su cero con peso 0,24 y confianza plena diluía el puntaje de los ataques que
llegan desde dominios nuevos. No imitar a nadie no es evidencia de legitimidad —
la mayoría de los remitentes nuevos tampoco imita a nadie. Juzgar a un desconocido
es tarea de la capa 2. Corregirlo subió el F1 de alerta de 0,897 a 0,933.

Archivo: [`layer3_homograph.py`](../backend/antiphishing/engine/layer3_homograph.py)

---

### Capa 4 · Anomalías temporales

**Qué mide:** el ritmo del **tenant**, no del remitente. Es la diferencia con la
capa 1 y conviene tenerla clara:

- Capa 1: «Rodolfo siempre escribe a las 9 y hoy escribió a las 3» → desvío *suyo*.
- Capa 4: «acá no entra correo de nadie a las 3» → anomalía del *tenant*.

Son independientes: la primera exige historial del remitente, la segunda funciona
con un remitente totalmente desconocido, que es el caso de la mayoría de los
ataques.

| Código | Qué detecta |
|---|---|
| `TEMPORAL_UNUSUAL_HOUR` | Hora inusual, por horario declarado **o** por histograma |
| `TEMPORAL_WEEKEND` / `TEMPORAL_HOLIDAY` | Día no laborable (feriados AR embebidos) |
| `TEMPORAL_DATE_HEADER_SKEW` | Desfasaje entre el `Date` declarado y la recepción |
| `TEMPORAL_SENDER_BURST` | Varios mensajes del mismo origen en 45 minutos |

**Una sola señal de hora, no dos.** El horario declarado por el tenant y el
histograma observado miden el mismo hecho desde dos fuentes. Al principio se
emitían como dos señales independientes y se duplicaban entre sí, inflando el
puntaje de cualquier correo de la tarde. Ahora es una sola señal que toma la
evidencia más fuerte de las dos, y la evidencia textual menciona cuál fue.

**El histograma le gana al horario declarado**, y eso es deliberado. El organismo
fiscal notifica a las 6:30, antes de que abra la empresa: el horario declarado
diría "fuera de hora", pero el histograma muestra que el tenant recibe correo a
esa hora todos los días, así que la capa no lo marca. Lo aprendido pesa más que lo
declarado.

Archivo: [`layer4_temporal.py`](../backend/antiphishing/engine/layer4_temporal.py) ·
calendario en [`calendar_ar.py`](../backend/antiphishing/calendar_ar.py)

---

### Capa 5 · Semántica de intención

**Qué mide:** qué pide el mensaje y con qué resorte psicológico lo pide.

Es la única capa que lee el contenido, y por eso la única sujeta a la garantía de
privacidad: recibe `ctx.anonymized_text`, **nunca** `email.body_text`.

#### El modelo: BETO multi-tarea

Un solo codificador BETO (`dccuchile/bert-base-spanish-wwm-cased`) con dos cabezas:

```
                      ┌──▶ cabeza A: phishing / legítimo        (1 salida)
   texto ──▶ BETO ────┤
                      └──▶ cabeza B: 5 dimensiones de persuasión (5 salidas)
```

**Por qué multi-tarea y no dos modelos:**

1. **Datos.** 1.394 correos son pocos para afinar 110 millones de parámetros. Las
   dos tareas comparten señal útil —un correo que invoca autoridad y fabrica
   urgencia casi siempre es phishing— y aprenderlas juntas regulariza.
2. **Producto.** La Sección 3.3 exige explicar cada detección en lenguaje claro. Un
   modelo binario dice «82 % phishing» y con eso no se redacta un motivo. Con las
   dimensiones de persuasión la alerta puede decir *por qué* funciona el engaño.
3. **Costo.** Una sola pasada del codificador produce las dos salidas.

Las cinco dimensiones son las de **Ferreira, Coventry y Lenzini (2015)**, que es el
marco que el informe ya cita en su Sección 2.1.2, y vienen anotadas en SpaPhish por
tres expertos con adjudicación de un cuarto: autoridad, prueba social,
simpatía/engaño, compromiso/reciprocidad y distracción.

#### La cascada de respaldo

```
beto  ──(no hay checkpoint / no hay torch)──▶  baseline  ──(no hay)──▶  léxico
0,90                                            0,70                    0,45
```

Los números son la **fiabilidad** que cada respaldo declara. No es una concesión:
es un requisito de la demo. Torch pesa 200 MB, el checkpoint puede no estar, MPS
puede fallar en la máquina donde se exponga. La capa 5 tiene que producir un juicio
en cualquiera de esos escenarios, y el resto del motor no se enteran de cuál
respondió: lo único que cambia es la confianza, y la fusión ya sabe ponderar por
confianza. El respaldo efectivo queda registrado en cada veredicto.

#### Dos medidas de certeza, y por qué

Este punto fue un error real del proyecto y quedó documentado como tal:

- **`margin`** = `|p − 0,5| · 2`. La distancia a la frontera de decisión. Sirve
  para lo que el informe le pide: decidir si la confianza del modelo propio es
  baja y hay que pedir una segunda opinión a un modelo de lenguaje remoto.
- **`reliability`** = cuánto debe pesar la capa en la fusión. Depende del respaldo
  y de si había texto suficiente, **no** del valor de la probabilidad.

Usar el margen como peso de fusión silenciaba a la capa justo cuando decía algo
interesante: con probabilidad 0,52 el margen es 0,04, de modo que un
«probablemente sea fraude» se fundía como si la capa no hubiera opinado. Dos
ataques reales quedaban por debajo del umbral por eso.

#### La taxonomía de intención es derivada, no aprendida

El informe define tres intenciones: urgencia artificial, suplantación de autoridad
y solicitud de cambio de datos bancarios. **SpaPhish no trae esas etiquetas.** Se
derivan de las dimensiones que el modelo sí aprendió más los patrones léxicos de
[`lexicon.py`](../backend/antiphishing/ml/lexicon.py). Es una derivación
documentada, no una clasificación aprendida, y conviene decirlo así también en la
defensa.

Sólo se invierten dos dimensiones (`authority → autoridad` y
`distraction → urgencia`), porque el mapa intención→persuasión es de muchos a
muchos y recorrerlo al revés inventa intenciones. Y la inversión **sólo** se
aplica cuando las dimensiones vienen de un modelo entrenado: con el léxico se
derivaron de las intenciones, así que invertirlas sería razonar en círculo.

#### Los marcadores de PII son la señal

Un detalle que parece paradójico y no lo es: la anonimización **facilita** el
trabajo de esta capa. Un CBU en claro habría que reconocerlo con una expresión
regular; el marcador `[CBU_1]` que dejó la anonimización es una señal explícita e
inequívoca de que el mensaje contiene datos bancarios. Enmascarar preserva la señal
y además la vuelve más legible.

#### Los adjuntos también

La arquitectura del informe no tiene capa para el vector de entrega, y un `.xlsm`
con macros es exactamente eso. Se evalúa acá porque esta es la única capa que
examina contenido, y un adjunto es parte del contenido. El puntaje de la capa
combina la probabilidad del modelo con el riesgo del adjunto por unión
probabilística, porque el modelo no ve el adjunto: no está en el texto.

Archivos: [`layer5_semantic.py`](../backend/antiphishing/engine/layer5_semantic.py),
[`ml/`](../backend/antiphishing/ml/)

---

## 3. La fusión, con un caso resuelto

### La fórmula

```
riesgo = 100 · clamp( Σ wᵢ·sᵢ·cᵢ / Σ wᵢ·cᵢ  +  Σ refuerzos )
```

Pesos por defecto: capa 1 = 0,20 · capa 2 = 0,22 · capa 3 = 0,24 · capa 4 = 0,10 ·
capa 5 = 0,24.

**Dividir por `Σ wᵢ·cᵢ` y no por `Σ wᵢ` es lo que hace que una capa que no sabe no
vote.** Con el promedio ingenuo, las capas mudas aportarían ceros y todo mensaje
quedaría en verde por falta de datos.

### Los refuerzos de interacción

Hay combinaciones que valen más que la suma de sus partes. Un primer contacto es
inocuo; un pedido de cambio de CBU es rutinario en una PyME; **los dos juntos son
la firma del BEC**. Una combinación lineal pura no puede expresar esa conjunción.

| Refuerzo | Capas | Aporte |
|---|---|---|
| `FIRST_CONTACT_SENSITIVE_REQUEST` | 2 × 5 | +0,18 |
| `LOOKALIKE_DOMAIN_SENSITIVE_REQUEST` | 3 × 5 | +0,22 |
| `DISPLAY_NAME_SPOOF_WITH_AUTHORITY` | 3 × 5 | +0,24 |
| `BEHAVIOR_DEVIATION_SENSITIVE_REQUEST` | 1 × 5 | +0,20 |
| `URGENCY_OUTSIDE_HOURS` | 4 × 5 | +0,12 |
| `SECRECY_WITH_AUTHORITY` | 5 | +0,16 |

Modelarlos aparte —en vez de inflar el peso de una capa— mantiene cada capa
midiendo una sola dimensión, y deja la interacción visible y auditable en el
veredicto.

### Caso resuelto: `homografo_proveedor`

Un correo de `rodolfo.ferreyra@ariiba.com.ar` a `pagos@andina.com.ar` pidiendo
actualizar el CBU. Lo que reportan las capas:

Números reales del motor (reproducibles con `make seed` y el script del final de
esta sección):

| Capa | score | conf | peso | aporte | Por qué |
|---|---|---|---|---|---|
| 1 · Conductual | — | **0,00** | 0,20 | — | Nunca escribió antes: no hay perfil de este remitente |
| 2 · Grafo | 0,672 | 1,00 | 0,22 | 0,1479 | Primer contacto desde `ariiba.com.ar`, destinatario único |
| 3 · Homográfico | 0,992 | 1,00 | 0,24 | 0,2381 | A una edición de `arriba.com.ar` + nombre visible suplantado |
| 4 · Temporal | 0,000 | 1,00 | 0,10 | 0,0000 | Martes 11 h: hora normal |
| 5 · Semántica | 0,959 | 0,90 | 0,24 | 0,2071 | Pide cambio de datos bancarios, `[CBU_1]` presente |

```
numerador   = 0,1479 + 0,2381 + 0,0000 + 0,2071        = 0,5931

denominador = 0,22·1,00 + 0,24·1,00 + 0,10·1,00 + 0,24·0,90
            = 0,22 + 0,24 + 0,10 + 0,216               = 0,7760
                    ↑
       la capa 1 NO aparece en ninguno de los dos: confianza 0

base        = 0,5931 / 0,7760                          = 0,7643
```

Los **tres** refuerzos que se activan:

| Refuerzo | Aporte | Por qué |
|---|---|---|
| `FIRST_CONTACT_SENSITIVE_REQUEST` | +0,18 | Primer contacto y ya pide cambiar datos de pago |
| `LOOKALIKE_DOMAIN_SENSITIVE_REQUEST` | +0,22 | Dominio que imita a uno conocido y pide cambio de pago |
| `DISPLAY_NAME_SPOOF_WITH_AUTHORITY` | +0,24 | Se hace pasar por un contacto conocido e invoca su jerarquía |

```
riesgo = 100 · clamp(0,7643 + 0,64) = 100 · clamp(1,4043) = 100  →  CRÍTICO
```

Dos cosas que vale notar:

**Sin los refuerzos el riesgo habría sido 76,4**, que cae en `riesgoso` y no en
`critico` (el umbral está en 80). Los refuerzos son lo que lleva este caso de
«verificalo» a «no respondas», y lo que lo separa de un primer contacto cualquiera.

**La capa 1 no participa del promedio.** No aporta un cero: queda excluida del
numerador *y* del denominador. Si en cambio contribuyera `score=0` con confianza
plena, el denominador sería 0,976 y la base caería a 0,608 — es decir, el
desconocimiento de una capa habría bajado el riesgo del mensaje. Eso es
exactamente lo que la ponderación por confianza evita.

Para reproducirlo:

```bash
uv run python -c "
from antiphishing.db import session_scope
from antiphishing.models_db import Message
from antiphishing.tenancy import TenantScope
from antiphishing.pipeline import AnalysisPipeline
from antiphishing.config import get_settings
w = get_settings().layer_weights
with session_scope() as s:
    sc = TenantScope(s,'tenant-andina'); p = AnalysisPipeline(sc)
    r = sc.first(sc.select(Message).where(Message.scenario=='homografo_proveedor'))
    v = p.evaluate_row(r)
    for c in v.layers:
        print(f'capa {c.layer}: score={c.score:.3f} conf={c.confidence:.2f} aporte={w[c.layer]*c.confidence*c.score:.4f}')
    for b in v.boosts: print(f'refuerzo {b.code} +{b.amount}')
    print(f'riesgo final = {v.risk} ({v.level})')
"
```

### Niveles

| Nivel | Riesgo | Comportamiento |
|---|---|---|
| `limpio` | < 35 | sin marcar |
| `sospechoso` | 35–59 | señalización visual, sin notificar |
| `riesgoso` | 60–79 | alerta con notificación |
| `critico` | ≥ 80 | alerta con notificación |

Archivo: [`fusion.py`](../backend/antiphishing/engine/fusion.py)

---

## 4. La explicación

La Sección 3.3 pide que cada alerta explique el motivo en lenguaje claro, para un
usuario de PyME que no es especialista. Y la Sección 2.1.2 fundamenta por qué: la
mediana entre abrir un correo malicioso y entregar los datos es menor a un minuto.

**La explicación se compone de las señales que el motor efectivamente emitió.** No
hay un generador de texto paralelo: si lo hubiera, podría divergir de lo que las
capas midieron y la plataforma explicaría algo distinto de lo que hizo. Cada
oración de la alerta es el campo `evidence` de una señal real.

Tres criterios de redacción, tomados de las *personas* de la Sección 3.5:

- **Nada de jerga.** Carla, la operadora de pagos, no tiene que saber qué es un
  homoglifo Unicode; tiene que leer «el dominio se parece pero no es el mismo».
- **Como máximo tres motivos.** La alerta compite con la urgencia que el atacante
  fabricó, y una lista larga se saltea.
- **Las acciones dependen de qué se detectó.** Si el mensaje pide un cambio de CBU,
  la acción concreta es «llamá al proveedor al teléfono que ya tenías registrado,
  nunca al que figura en este correo».

Las señales se ordenan por `peso × confianza_de_su_capa`, no sólo por peso: una
señal fuerte de una capa que casi no sabe no debe encabezar la explicación.

Archivo: [`explain.py`](../backend/antiphishing/engine/explain.py)

---

## 5. Privacidad

Cinco propiedades, todas verificables:

### 1. Anonimización previa a toda inferencia

El texto que evalúa la capa 5, y el que eventualmente viaja al modelo remoto, es
la salida de `preprocess/pii.py`. `ml/contrast.py` recibe el texto anonimizado
**por firma de método**: no tiene acceso al correo, ni a la sesión, ni a la
bóveda. La garantía se sostiene en la estructura, no en la disciplina de quien
llama.

### 2. Marcadores semánticos, no borrado

| Original | Anonimizado |
|---|---|
| `CBU: 3110001299887766554435` | `CBU: [CBU_1]` |
| `CUIT 30-68822991-6` | `CUIT [CUIT_1]` |
| `Transferir $ 2.850.000,00` | `Transferir [MONTO_1]` |

El marcador conserva **el hecho** de que el dato existía —la señal que la capa
semántica necesita— y oculta el valor. Borrarlo destruiría la señal.

El mismo valor recibe siempre el mismo marcador dentro de un texto, así que las
correferencias se conservan: si el remitente menciona dos veces el mismo CBU, el
modelo sigue viendo que es el mismo.

### 3. Validación real de identificadores

CUIT y CBU se validan **por dígito verificador**, las tarjetas por Luhn. No por
forma. Un número de remito de once dígitos no es un CUIT, y un falso positivo acá
degradaría el texto que ve el modelo.

Los identificadores de los escenarios de prueba se **calculan**, nunca se escriben
a mano — y hay un test que lo verifica. Un CBU inventado al azar no sería detectado
y el escenario no probaría nada, pasando como un ataque no detectado cuando en
realidad el dato era falso.

### 4. Clave de cifrado derivada por tenant

```
clave_tenant = HKDF-SHA256(clave_maestra, salt="antiphishing-pii-v1", info=tenant_id)
```

El mapa marcador→valor se cifra con Fernet bajo esa clave. **No hay una sola clave
que abra todos los buzones.** Intentar abrir el mapa de otro tenant levanta
`PermissionError`, y hay un test que lo comprueba.

### 5. Detección conservadora de nombres

Se anonimizan los nombres conocidos del tenant y los de las fórmulas de saludo, no
toda secuencia capitalizada. **Anonimizar de más degrada al clasificador:** si
«Banco Nación» se convirtiera en `[NOMBRE_1]`, la capa 5 perdería el indicio de que
el mensaje suplanta a una entidad financiera, que es lo que lo vuelve sospechoso.
La precisión de la anonimización y la del detector tiran en sentidos opuestos, y
este es el punto de equilibrio elegido.

Archivo: [`pii.py`](../backend/antiphishing/preprocess/pii.py) ·
tests: [`test_pii.py`](../tests/test_pii.py)

---

## 6. Aislamiento multi-tenant

**Una sola puerta.** Nadie consulta las tablas con `tenant_id` directamente: todos
pasan por `TenantScope`, que inyecta el filtro en cada consulta y valida la
pertenencia de cada fila que escribe.

Se eligió una puerta explícita antes que un filtro global implícito por eventos de
SQLAlchemy, porque el filtro implícito es fácil de eludir sin darse cuenta y
difícil de auditar, mientras que la puerta única se puede demostrar con un test
legible.

**Una decisión de seguridad sutil:** leer una fila de otro tenant devuelve `None`,
exactamente igual que leer una fila inexistente. Los dos casos son
indistinguibles a propósito, para no filtrar la existencia de datos ajenos por
diferencia de respuesta. Lo mismo en la API: 404 en los dos casos.

**Los modelos contextuales también están aislados.** El mismo remitente que para
Andina es un proveedor de años, para Rivas es un desconocido: `SqlTenantKnowledge`
filtra por tenant en cada consulta, incluidos el grafo, el histograma horario y el
índice de nombres visibles.

**Red de seguridad:** un test recorre todas las tablas multi-tenant y falla si
alguna nueva no declara ni indexa `tenant_id`, para que el aislamiento no se
degrade en silencio al agregar entidades.

Archivo: [`tenancy.py`](../backend/antiphishing/tenancy.py) ·
tests: [`test_tenancy.py`](../tests/test_tenancy.py)

### Quién entra, y qué ve

El tenant sale de la **sesión autenticada**: se inicia sesión con correo y
contraseña, y el cliente presenta después un token (`Authorization: Bearer`) del
que la base guarda sólo el hash. Cada cuenta tiene un rol —lector, analista,
administrador o propietario— y cada endpoint declara el rol mínimo que exige.

Encima de eso hay una decisión de producto que vale la pena leer aparte: **el
panel no muestra el contenido de los correos por defecto**. El administrador ve
el veredicto —remitente, riesgo, qué capas se activaron, la explicación— y, en el
nivel intermedio, el texto *anonimizado* solamente de las alertas. Las
conversaciones legítimas no exponen contenido a nadie más que a su dueño: la
cuenta vinculada a su casilla ve sus propios correos completos.

Lo que lo hace posible es que el motor casi no necesita el cuerpo original: las
capas 2, 3 y 4 trabajan sobre metadatos y la capa 5 sobre el texto anonimizado.
Un administrador puede abrir el original de un mensaje puntual cuando hay un
incidente, pero eso queda registrado en la auditoría con su nombre y su motivo.
Se puede mirar; no se puede mirar en silencio.

Queda declarado lo que sigue simplificado: el token vive en `localStorage` y no
en una cookie `httpOnly`, y existe un modo demo (`AP_DEMO_MODE`, apagado por
defecto) que permite recorrer el panel sin login durante una exposición.

---

## 7. El buzón sintético

Es el activo que hace posible la demo, porque **sin historial las capas 1, 2 y 4 no
tienen nada que medir** y una demo sin historial sólo puede lucir la capa
semántica.

Produce tres cosas distintas por tenant:

| Qué | `is_history` | Se muestra | Se evalúa | Para qué |
|---|---|---|---|---|
| **Historial** (90 días, ~2.000 correos) | `True` | no | no | Construir perfiles y grafo |
| **Bandeja reciente** (22 correos) | `False` | sí | sí | Demostrar que el motor no marca todo |
| **Escenarios** (24 con ground truth) | `False` | sí | sí | Medir detección |

**Los perfiles se construyen sólo con el historial, nunca con la bandeja
reciente.** Es una decisión metodológica, no una comodidad: si un correo
contribuyera al perfil contra el cual se lo evalúa, el motor estaría haciendo
trampa consigo mismo y las métricas serían optimistas. Hay un test que verifica que
no haya solapamiento temporal.

### Determinismo

Misma semilla, mismo buzón. La semilla se combina con el id del tenant, así que
agregar un tenant no altera los datos de los demás.

### Los escenarios

16 ataques y 5 controles negativos para Andina, 2 y 1 para Rivas. Cada ataque
declara `expected_layers`: las capas que *deberían* activarse. La evaluación no se
limita a comprobar que el puntaje quedó alto, **verifica que se encendieron las
capas correctas por las razones correctas**. Un ataque homográfico detectado sólo
por la capa semántica está bien clasificado y mal explicado, y para una plataforma
cuyo diferencial es la explicación eso es una falla que la exactitud no muestra.

**Los controles negativos son igual de importantes que los ataques.** Un correo de
un proveedor nuevo que no pide nada sensible, o el gerente real pidiendo algo con
urgencia, tienen que quedar en verde. Sin ellos, un motor que marca todo obtendría
recall perfecto y sería inútil.

**Tres ataques aprueban SPF, DKIM y DMARC**, y hay un test que verifica que esa
propiedad del conjunto se mantenga. Es la evidencia de que la autenticación
estándar no alcanza — el argumento de la Sección 2.1.3 hecho dato.

Archivos: [`seed/specs.py`](../backend/antiphishing/seed/specs.py),
[`seed/attacks.py`](../backend/antiphishing/seed/attacks.py),
[`seed/generator.py`](../backend/antiphishing/seed/generator.py)

---

## 8. El entrenamiento

### El corpus

**SpaPhish** (DOI `10.17632/hz2d6gz7pc.4`, CC BY 4.0): 1.395 correos en español,
731 phishing y 664 legítimos, 47 variables. Lo descarga `make dataset`, que
**verifica el hash SHA-256 publicado**: una descarga truncada que pasara
inadvertida contaminaría el entrenamiento de una forma difícil de diagnosticar
después.

### Se entrena sobre texto anonimizado

El informe pide anonimizar con «el mismo componente que usará la plataforma en
producción». La consecuencia, que conviene hacer explícita, es que el modelo debe
**entrenarse** sobre texto anonimizado: en inferencia la capa 5 nunca ve un correo
crudo. Entrenar con texto original y servir con marcadores sería un desajuste entre
entrenamiento y servicio, y el modelo aprendería a apoyarse en formas que en
producción ya no existen.

### El control de fuga entre particiones

El informe promete que ningún remitente ni hilo aparezca en más de una partición.
**SpaPhish no publica el remitente**: sus columnas son hash, asunto, cuerpo y
fecha.

Lo que sí tiene, y en cantidad, son variantes de la misma campaña — el grupo más
grande tiene 55 correos casi idénticos, todos de phishing. Si dos variantes caen en
particiones distintas, la prueba mide memorización y no generalización, que es el
problema que el control de fuga busca evitar.

Se agrupan por similitud de coseno sobre TF-IDF de caracteres y **cada grupo entero
va a una sola partición**. El umbral (0,97) se eligió con un criterio verificable:
un grupo que contenga a la vez un correo de phishing y uno legítimo es por
definición un error de agrupamiento, y 0,97 es el valor más permisivo que no
produce ninguno. Con 0,85 había tres.

Resultado: 52,4 % de phishing en las tres particiones (el corpus está al 52,3 %),
tamaños 70/15/15 y **cero solapamiento de grupos**, verificado explícitamente.

### La calibración del umbral

Se calibra sobre **validación** maximizando F1 sujeto a un techo de falsos
positivos del 5 %, y se aplica a prueba **sin volver a mirarla**. La cifra de
prueba es entonces una estimación honesta, no el mejor resultado de un barrido
sobre el conjunto de prueba.

El techo de FPR no es adorno: la Sección 2.1.4 critica a los métodos heurísticos
precisamente por su alta tasa de falsos positivos. Un motor con recall perfecto que
marca correo legítimo no lo usa nadie: en una PyME sin equipo de seguridad, la
alerta que no se distingue del ruido se ignora entera.

### La selección del checkpoint

Se conserva el mejor estado por un **criterio combinado**:

```
puntaje = F1_binario_validación + 0,25 · F1_macro_persuasión
```

Seleccionar sólo por F1 binario resultó ser un error: el mejor F1 binario se
alcanzaba en la primera época, cuando las cabezas de persuasión todavía no habían
aprendido nada (0,71 contra 0,78 en la cuarta). Y la explicación no es un extra: la
Sección 3.3 la exige, y se construye con esas dimensiones.

### El desbalance de las dimensiones

Autoridad aparece en el 92 % del corpus y prueba social en el 8 %. Sin compensar,
la cabeza aprendía a responder siempre «no» en las dimensiones raras: `social_proof`
daba **F1 exactamente 0,000**. Se pondera cada dimensión por su desbalance
(`pos_weight`, con techo de 8 para no desestabilizar el gradiente de las
frecuentes), y pasó a 0,257 — comparable al baseline.

### El baseline no es opcional

TF-IDF (palabras + caracteres) + regresión logística, entrena en 30 segundos.
Cumple dos funciones: es la **red de seguridad** de la demo (si el fine-tune falla
la noche anterior, la capa 5 sigue teniendo un modelo propio entrenado en español)
y es el **punto de comparación** que el informe necesita. Sin baseline, «BETO
alcanza F1 0,96» es un número sin referencia.

Archivos: [`ml/dataset.py`](../backend/antiphishing/ml/dataset.py),
[`ml/train_beto.py`](../backend/antiphishing/ml/train_beto.py),
[`ml/train_baseline.py`](../backend/antiphishing/ml/train_baseline.py)

---

## 9. Cómo verificar cada afirmación

| Afirmación | Cómo comprobarla |
|---|---|
| Un tenant no accede a datos de otro | `pytest tests/test_tenancy.py -v` |
| La PII se detecta, enmascara y reconstruye | `pytest tests/test_pii.py -v` |
| Cada capa emite la señal correcta | `pytest tests/test_engine.py -v` |
| Una capa sin datos no vota | `pytest tests/test_engine.py -k fusion -v` |
| El buzón es reproducible | `pytest tests/test_seed.py -v` |
| Hay ataques que aprueban SPF/DKIM/DMARC | `pytest -k spf_dkim -v` |
| Las cinco capas aportan | `make eval` → sección de ablación |
| El umbral no se calibró sobre prueba | leer `ml/train_beto.py`, función `train` |
| No hay fuga entre particiones | `make dataset-info` → `fuga.sin_fuga: true` |
| El motor detecta y no marca de más | `make eval` → precisión, recall y FPR |
| Todo corre sin red | apagar el wifi y correr `make demo` |

Suite completa: `make test` (127 tests).

---

## 10. Estructura del código

```
backend/antiphishing/
├── config.py          parámetros calibrables (pesos, umbrales, rutas)
├── db.py              motor SQLite, convención de fechas
├── models_db.py       esquema: toda tabla lleva tenant_id indexado
├── tenancy.py         TenantScope (la única puerta) + SqlTenantKnowledge
├── pipeline.py        orquestación: el único camino del dato
├── persistence.py     traducción NormalizedEmail ↔ fila
├── profiling.py       construcción de perfiles y grafo desde historial
├── calendar_ar.py     feriados argentinos y aritmética de días hábiles
├── textutil.py        primitivas compartidas (firma, shingles, Damerau)
├── cli.py             demo por terminal (red de seguridad)
├── main.py            aplicación FastAPI
│
├── ingest/            base.py (protocolo) · gmail · synthetic · eml
├── preprocess/        mime.py · pii.py
├── engine/            contracts · layer1..layer5 · fusion · explain · multilayer
├── ml/                lexicon · dataset · train_baseline · train_beto
│                      infer (cascada) · beto_model · beto_backend · contrast
│                      metrics · download_spaphish
├── api/               deps · schemas · serializers · routes_inbox · routes_admin
├── seed/              specs · attacks · generator
└── eval/              evaluate (métricas, ablación, latencias)

frontend/src/
├── app/               page (bandeja) · mensaje/[id] · panel · analizar
│                      privacidad · ajustes
├── components/        Shell · TenantProvider · ui
└── lib/               api (cliente) · types · riesgo (presentación)
```

### Por dónde empezar a leer

1. [`engine/contracts.py`](../backend/antiphishing/engine/contracts.py) — los
   contratos de los que cuelga todo. Si entendés `LayerScore`, entendés el diseño.
2. [`pipeline.py`](../backend/antiphishing/pipeline.py) — el recorrido completo.
3. [`engine/fusion.py`](../backend/antiphishing/engine/fusion.py) — cómo se combina.
4. Cualquier capa. Son independientes y se leen en diez minutos cada una.
