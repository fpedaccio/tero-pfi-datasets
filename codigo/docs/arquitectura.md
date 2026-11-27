# Arquitectura del prototipo

Documento de referencia entre la arquitectura que describe el informe de avance y
el codigo que la implementa. Sirve para dos cosas: encontrar rapido donde vive
cada cosa, y tener por escrito **las decisiones que se apartan de lo que dice el
informe**, con su justificacion, para poder defenderlas.

---

## 1. Correspondencia con la Figura 1 del informe

| Componente de la Figura 1 | Modulo |
|---|---|
| Gmail / Workspace del tenant | [`ingest/gmail.py`](../backend/antiphishing/ingest/gmail.py) |
| Conector de ingesta (API oficial) | [`ingest/base.py`](../backend/antiphishing/ingest/base.py) — protocolo `EmailSource` |
| Preprocesamiento y anonimizacion de PII | [`preprocess/pii.py`](../backend/antiphishing/preprocess/pii.py), [`preprocess/mime.py`](../backend/antiphishing/preprocess/mime.py) |
| Contexto del tenant (BD relacional) | [`models_db.py`](../backend/antiphishing/models_db.py), [`profiling.py`](../backend/antiphishing/profiling.py) |
| Capa 1 · Analisis conductual del remitente | [`engine/layer1_behavior.py`](../backend/antiphishing/engine/layer1_behavior.py) |
| Capa 2 · Grafo de relaciones | [`engine/layer2_graph.py`](../backend/antiphishing/engine/layer2_graph.py) |
| Capa 3 · Dominios homograficos | [`engine/layer3_homograph.py`](../backend/antiphishing/engine/layer3_homograph.py) |
| Capa 4 · Anomalias temporales | [`engine/layer4_temporal.py`](../backend/antiphishing/engine/layer4_temporal.py) |
| Capa 5 · Semantica de intencion | [`engine/layer5_semantic.py`](../backend/antiphishing/engine/layer5_semantic.py), [`ml/`](../backend/antiphishing/ml/) |
| Fusion de senales (puntaje + explicacion) | [`engine/fusion.py`](../backend/antiphishing/engine/fusion.py), [`engine/explain.py`](../backend/antiphishing/engine/explain.py) |
| Alertas al usuario | [`api/routes_inbox.py`](../backend/antiphishing/api/routes_inbox.py), frontend |
| Panel de administracion | [`api/routes_admin.py`](../backend/antiphishing/api/routes_admin.py), frontend |
| Gestion de usuarios y contexto del cliente | [`api/routes_org.py`](../backend/antiphishing/api/routes_org.py), frontend |
| Aislamiento multi-tenant | [`tenancy.py`](../backend/antiphishing/tenancy.py) |

Recorrido completo del dato: [`pipeline.py`](../backend/antiphishing/pipeline.py).

---

## 2. Decisiones que se apartan del informe

Cada una se tomo por una razon concreta, y conviene tener la respuesta preparada.

### 2.1. La taxonomia de intencion es **derivada**, no aprendida

El alcance del informe define tres intenciones a detectar: urgencia artificial,
suplantacion de autoridad y solicitud de cambio de datos bancarios o de pago.

**SpaPhish no trae esas tres etiquetas.** Trae el label binario de phishing y las
cinco dimensiones de persuasion de Ferreira, Coventry y Lenzini (2015): autoridad,
prueba social, simpatia/similitud/engano, compromiso/integridad/reciprocidad y
distraccion.

La taxonomia del informe se **deriva** de dos fuentes: las dimensiones que el
modelo si aprendio, mas los patrones lexicos en espanol de
[`ml/lexicon.py`](../backend/antiphishing/ml/lexicon.py). Es una derivacion
documentada, no una clasificacion aprendida.

Un detalle importante: la derivacion inversa (de dimension de persuasion a
intencion) **solo se aplica cuando las dimensiones vienen de un modelo
entrenado**. El mapa intencion→persuasion es de muchos a muchos, asi que
recorrerlo al reves inventa intenciones. Con el respaldo lexico las dimensiones se
derivaron de las intenciones, de modo que invertirlas seria razonar en circulo:
en una version anterior, todo correo que mencionara un CBU adquiria un "pedido de
secreto" atribuido a "el modelo semantico", que en ese modo ni siquiera existe.
Solo se invierten `authority → suplantacion_autoridad` y
`distraction → urgencia_artificial`, cuya correspondencia es practicamente
biunivoca.

### 2.2. Los adjuntos se evaluan en la capa 5

La arquitectura del informe no tiene una capa para el **vector de entrega**, y un
adjunto con macros es exactamente eso. Nada lo miraba, de modo que una factura
falsa con un `.xlsm` pasaba sin que ninguna capa reparara en el archivo.

Se evalua en la capa 5 porque es la unica que examina el contenido del mensaje, y
un adjunto es parte del contenido: en rigor la capa es de **analisis de
contenido**, del que la intencion es la dimension dominante pero no la unica. El
puntaje de la capa combina la probabilidad del modelo con el riesgo del adjunto
por union probabilistica, ya que el modelo no ve el adjunto (no esta en el texto).

**Candidata a sexta capa propia para la entrega del 75 %.**

### 2.3. El control de fuga entre particiones es por casi-duplicados

La Seccion 4 del informe promete que ningun remitente ni hilo aparezca en mas de
una particion. SpaPhish no publica el remitente: sus columnas son hash, asunto,
cuerpo y fecha.

Lo que si tiene, y en cantidad, son variantes de la misma campana. El grupo mas
grande del corpus tiene 55 correos casi identicos, todos de phishing. Si dos
variantes caen en particiones distintas, la prueba mide memorizacion y no
generalizacion, que es el problema que el control de fuga busca evitar.

Se agrupan por similitud de coseno sobre TF-IDF de caracteres y cada grupo entero
va a una sola particion. **El umbral (0,97) se eligio con un criterio
verificable:** un grupo que contenga a la vez un correo de phishing y uno
legitimo es por definicion un error de agrupamiento, y 0,97 es el valor mas
permisivo que no produce ninguno. Con 0,85 habia tres.

### 2.4. Se entrena sobre texto anonimizado

El informe pide anonimizar con "el mismo componente que usara la plataforma en
produccion". La consecuencia, que conviene hacer explicita, es que el modelo debe
**entrenarse** sobre texto anonimizado: en inferencia la capa 5 nunca ve un correo
crudo, siempre ve marcadores.

Entrenar con texto original y servir con texto enmascarado seria un desajuste
entre entrenamiento y servicio, y el modelo aprenderia a apoyarse en formas -un
CBU, una direccion, un nombre- que en produccion ya no existen. Ademas los
marcadores son informativos: `[CBU_1]` le dice al modelo "aca habia una cuenta
bancaria", que es justo la senal que interesa.

### 2.5. La capa 5 declara dos medidas de certeza distintas

Fue un error real del proyecto y quedo documentado como tal.

- **`margin`** = `|p - 0.5| * 2`, la distancia a la frontera de decision. Es lo
  que el informe usa para decidir si la confianza del modelo propio es baja y hay
  que pedir una segunda opinion al modelo de lenguaje remoto.
- **`reliability`** = cuanto debe pesar la capa en la fusion. Depende del respaldo
  que respondio (BETO 0,90 / baseline 0,70 / lexico 0,45) y de si habia texto
  suficiente, **no** del valor de la probabilidad.

Usar el margen como peso de fusion silenciaba a la capa justo cuando decia algo
interesante: con probabilidad 0,52 el margen es 0,04, de modo que un "probablemente
sea fraude" se fundia como si la capa no hubiera opinado. Dos ataques reales
quedaban por debajo del umbral por ese motivo.

### 2.6. La capa 3 se abstiene cuando el dominio le es ajeno

La capa 3 era la unica que siempre declaraba confianza 1,0. Cuando el dominio
remitente era desconocido y no se parecia a ninguno conocido, devolvia `score=0`
con confianza plena, y con peso 0,24 eso es un voto fuerte de "esta limpio".

**Lo detecto el estudio de ablacion**: apagar la capa 3 *mejoraba* el F1 de alerta
en 0,071. Su cero diluia el puntaje de los ataques que llegan desde dominios nuevos
y de las cuentas legitimas comprometidas.

No imitar a nadie no es evidencia de legitimidad: la mayoria de los remitentes
nuevos tampoco imita a nadie. Juzgar a un desconocido es tarea de la capa 2. Ahora
la confianza es 1,0 cuando el dominio esta en el conjunto conocido o cuando
encontro un parecido concreto, y **0,3** cuando es desconocido y no se parece a
nada. Es el mismo principio de abstencion que ya aplicaban las capas 1, 2 y 4.

Resultado: F1 de alerta 0,897 -> 0,933, recall 0,812 -> 0,875.

### 2.7. La firma se aisla por bloque, no por ultimas lineas

`extract_signature` tomaba las ultimas seis lineas no vacias, lo que en un cuerpo
corto devolvia **el mensaje entero** como si fuera la firma. Dos plantillas
distintas del mismo remitente comparaban entonces como "la firma cambio", y la capa
1 emitia un falso positivo sobre correo legitimo.

Ahora la firma es el bloque final separado por una linea vacia, con tope de lineas
y exigiendo que quede cuerpo antes. Si no se puede aislar devuelve vacio y la capa 1
no evalua la firma en ese mensaje: preferir el silencio a una comparacion sin
sentido.

### 2.8. El lexico bancario exige contexto de solicitud

La intencion declarada es *"solicitud de cambio de datos bancarios o de pago"*, no
*"el mensaje menciona un pago"*. Los patrones sueltos `transferencia`,
`orden de pago` y `titular` se activaban en correo legitimo como "adjuntamos el
comprobante de la transferencia", que es lo contrario de un pedido. Ahora se exige
contexto de solicitud o de cambio.

### 2.9. El contexto declarado alimenta al motor y es estrictamente aditivo

El informe describe el "Contexto del tenant" de la Figura 1 como algo que se
**observa** del trafico: perfiles de remitente, aristas del grafo, histograma
horario. Eso deja un hueco que el informe no aborda y que es el problema real de
una PyME que se da de alta hoy: **el arranque en frio**. Las capas 2 y 3 comparan
contra lo que el tenant ya vio, y una empresa recien conectada no vio nada. Un
dominio homografico no se parece a nada conocido porque todavia no hay nada
conocido, y la capa 3 se abstiene con razon (Seccion 2.6).

La tabla `counterparties` cubre ese hueco con contexto **declarado** en el alta,
que entra a `SqlTenantKnowledge` por tres vias:

| Metodo | Que aporta lo declarado | Efecto |
|---|---|---|
| `counterpart_domains()` | El dominio de cada contraparte | La capa 3 tiene contra que medir el parecido de un dominio entrante |
| `known_sender_domains()` | El mismo dominio | La capa 2 deja de contar el primer correo de un proveedor declarado como "dominio nunca visto" |
| `known_display_names()` | El contacto declarado y su direccion | La capa 3 detecta si ese nombre llega desde otra direccion |

**La propiedad que hace defendible el cambio es que es aditivo.** Un tenant que
no declara nada obtiene exactamente los mismos conjuntos que antes de que la
tabla existiera. El buzon sintetico no declara contrapartes, de modo que las
metricas de `docs/metricas.md` siguen midiendo lo mismo. Se verifico corriendo la
suite completa antes y despues del cambio.

El costo esta en la segunda fila: declarar un proveedor **apaga** una senal de la
capa 2 sobre su primer correo. Es deliberado y el saldo es favorable: la senal
que se pierde es la que la empresa ya descarto a mano al declararlo, y la que se
gana es que un homografo de ese dominio ahora tiene contra que compararse, que es
la deteccion que importa.

---

### 2.10. El tenant se resuelve por la sesion autenticada

El tenant sale de la **sesion**: el cliente presenta `Authorization: Bearer
tero_...`, la base guarda solo el SHA-256 de ese token, y la fila de sesion
determina usuario y tenant. La prediccion que hacia este documento se cumplio al
pie de la letra: agregar autenticacion fue reemplazar una funcion de
`api/deps.py` (`resolve_tenant_id` por `get_current_user`), y **ni el motor ni el
aislamiento cambiaron una linea**. Todo acceso sigue pasando por `TenantScope`,
lo que verifica [`tests/test_tenancy.py`](../tests/test_tenancy.py).

Sobre esa base se apoyan dos cosas que antes no podian existir:

- **Roles aplicados.** `requiere_rol()` compara contra `JERARQUIA_DE_ROLES` y
  cada endpoint declara su piso (lector < analista < administrador <
  propietario). Un test guardian recorre todas las rutas de la aplicacion y
  falla si aparece una sin regla de acceso, al estilo del que ya protegia el
  aislamiento de las tablas.
- **Niveles de visibilidad de contenido.** Ver 2.11.

Quedan dos simplificaciones declaradas. El token vive en `localStorage` y no en
una cookie `httpOnly` con proteccion CSRF, asi que un XSS en el panel podria
robarlo. Y existe un **modo demo** (`AP_DEMO_MODE`, apagado por defecto) que
revive el conmutador de empresas sin login para la exposicion: es una puerta
trasera deliberada, y `warn_if_insecure()` la denuncia en el log al arrancar.

---

### 2.11. Niveles de visibilidad: el veredicto no exige la conversacion

La plataforma vigila el correo de los empleados de una PyME, y el administrador
del panel es su jefe. La objecion es inmediata y no es tecnica: *nadie quiere que
su jefe lea sus conversaciones*. La respuesta no puede ser una politica de uso;
tiene que ser arquitectura.

Lo que la habilita es un hecho del motor: **casi ninguna capa necesita el cuerpo
original**. Las capas 2, 3 y 4 trabajan sobre metadatos -dominios, grafo,
horarios, encabezados-, y la capa 5 lee exclusivamente `ctx.anonymized_text`
(ver 3.x y el docstring de `layer5_semantic.py`). El unico consumo de texto crudo
es la firma de la capa 1. Es decir: el argumento "necesitamos leer tus correos
para protegerte" es falso para esta arquitectura.

`TenantProfile.content_visibility` lo convierte en producto, con tres niveles que
elige el propietario:

| Nivel | Que ve el panel |
|---|---|
| `minimo` | Metadatos y veredicto. Ningun contenido. |
| `intermedio` (default) | Asunto y **texto anonimizado** solo en las alertas. Los correos legitimos -las conversaciones- no exponen contenido. |
| `completo` | El original, como antes de esta entrega. |

Tres decisiones sostienen que sea usable:

1. **El veredicto nunca se oculta.** Remitente, casilla, riesgo, nivel, capas
   disparadas y explicacion se ven en todos los niveles. La politica regula el
   contenido, no la proteccion.
2. **La casilla propia no se restringe.** Una cuenta vinculada a su `Mailbox`
   (`User.mailbox_id`) ve sus correos completos: son suyos. La politica protege
   al empleado del panel, no de si mismo.
3. **Break-glass auditado.** `POST /api/messages/{id}/abrir-original` le da a un
   administrador el original de **un** mensaje, y escribe en la auditoria quien
   lo abrio, cuando y con que motivo. No hay desbloqueos persistentes: mirar dos
   veces es auditar dos veces. Se puede mirar, pero nunca en silencio.

La decision vive en `PoliticaDeContenido` (`api/serializers.py`) y no en cada
endpoint, porque es la unica forma de que ninguna ruta nueva pueda olvidarse de
aplicarla: no existe camino que convierta un `Message` en respuesta sin pasar por
ahi.

---

## 3. Como se calcula el riesgo

### 3.1. Fusion ponderada por confianza

```
riesgo = 100 · clamp( Σ wᵢ·sᵢ·cᵢ / Σ wᵢ·cᵢ  +  Σ refuerzos )
```

Dividir por `Σ wᵢ·cᵢ` y no por `Σ wᵢ` es lo que hace que **una capa que no sabe no
vote**. Un tenant recien conectado no tiene historial, asi que las capas 1, 2 y 4
devuelven confianza cero; con el promedio ingenuo sus ceros entrarian al calculo y
todo mensaje quedaria en verde por falta de datos, que es el peor falso negativo
posible.

Pesos por defecto: capa 1 = 0,20 · capa 2 = 0,22 · capa 3 = 0,24 · capa 4 = 0,10 ·
capa 5 = 0,24. Configurables por variable de entorno y por tenant.

### 3.2. Refuerzos de interaccion

Hay combinaciones que valen mas que la suma de sus partes. Un primer contacto es
inocuo; un pedido de cambio de CBU es rutinario en una PyME; los dos juntos son la
firma del BEC. Una combinacion lineal pura no puede expresar esa conjuncion.

| Refuerzo | Capas | Aporte |
|---|---|---|
| `FIRST_CONTACT_SENSITIVE_REQUEST` | 2 × 5 | +0,18 |
| `LOOKALIKE_DOMAIN_SENSITIVE_REQUEST` | 3 × 5 | +0,22 |
| `DISPLAY_NAME_SPOOF_WITH_AUTHORITY` | 3 × 5 | +0,24 |
| `BEHAVIOR_DEVIATION_SENSITIVE_REQUEST` | 1 × 5 | +0,20 |
| `URGENCY_OUTSIDE_HOURS` | 4 × 5 | +0,12 |
| `SECRECY_WITH_AUTHORITY` | 5 | +0,16 |

Modelarlos como termino aparte -en vez de inflar el peso de una capa- mantiene
cada capa midiendo una sola dimension y deja la interaccion visible y auditable en
el veredicto.

### 3.3. Niveles y umbrales

| Nivel | Riesgo | Comportamiento |
|---|---|---|
| `limpio` | < 35 | sin marcar |
| `sospechoso` | 35–59 | senalizacion visual, sin notificar |
| `riesgoso` | 60–79 | alerta con notificacion |
| `critico` | ≥ 80 | alerta con notificacion |

La evaluacion reporta dos umbrales operativos porque el sistema tiene dos
respuestas distintas: **senalizacion** (≥ sospechoso) conviene sensible y
**alerta** (≥ riesgoso) conviene especifica. Un cambio de datos bancarios legitimo
*debe* caer en senalizacion y no en alerta.

---

## 4. Garantias de privacidad

1. **Anonimizacion previa a toda inferencia.** El texto que la capa 5 evalua, y el
   que eventualmente viaja al modelo de lenguaje remoto, es el de salida de
   `preprocess/pii.py`. `ml/contrast.py` recibe el texto anonimizado por firma de
   metodo: no tiene acceso al correo, ni a la sesion, ni a la boveda del tenant.

2. **Marcadores semanticos, no borrado.** Un CBU se convierte en `[CBU_1]`. El
   marcador conserva el hecho de que el mensaje contiene un CBU -la senal que la
   capa semantica necesita- mientras oculta el valor.

3. **Validacion real de los identificadores.** CUIT y CBU se validan por digito
   verificador y las tarjetas por Luhn. Un numero de remito de once digitos no es
   un CUIT, y un falso positivo aca degradaria el texto que ve el modelo.

4. **Clave de cifrado derivada por tenant.** El mapa marcador→valor se cifra con
   Fernet bajo una clave derivada por HKDF de la clave maestra y el identificador
   del tenant. No hay una sola clave que abra todos los buzones.

5. **Deteccion conservadora de nombres.** Se anonimizan los nombres conocidos del
   tenant y los de las formulas de saludo, no toda secuencia capitalizada.
   Anonimizar de mas degrada al clasificador: si "Banco Nacion" se volviera
   `[NOMBRE_1]`, la capa 5 perderia el indicio de suplantacion de una entidad
   financiera. La precision de la anonimizacion y la del detector tiran en
   sentidos opuestos, y este es el punto de equilibrio elegido.

---

## 5. Por que la autenticacion estandar no alcanza

La Seccion 2.1.3 del informe argumenta que SPF, DKIM y DMARC son necesarios pero
insuficientes frente al BEC. El buzon sintetico lo demuestra con datos: hay
**ataques que aprueban las tres verificaciones**.

| Escenario | SPF | DKIM | DMARC | Que lo delata |
|---|---|---|---|---|
| `bec_display_name_gerente` | pass | pass | pass | nombre visible suplantado (capa 3) + primer contacto (capa 2) |
| `cuenta_comprometida` | pass | pass | pass | desvio conductual del remitente real (capa 1) + hora (capa 4) |
| `homoglifo_cirilico_interno` | pass | pass | pass | homoglifo cirilico en el dominio propio (capa 3) |

El primero sale de una cuenta de Gmail real, asi que la autenticacion es
legitima: el engano no esta en el sobre sino en la etiqueta. El segundo sale de la
cuenta verdadera del proveedor, tomada por un tercero. Ninguna senal de dominio ni
de autenticacion puede ver esos dos casos.

`tests/test_seed.py::test_hay_ataques_que_aprueban_spf_dkim_y_dmarc` verifica que
esta propiedad del conjunto de prueba se mantenga.

---

## 6. Reproducibilidad

```bash
make setup          # entorno e instalacion base
make dataset        # descarga SpaPhish y verifica SHA-256
make seed           # buzon sintetico determinista (semilla 42)
make train          # baseline (2 min) y luego BETO (~15 min en MPS)
make eval           # docs/metricas.md + docs/metricas.json
make dev            # API + frontend
```

- El buzon es determinista: misma semilla, mismo buzon. La semilla se combina con
  el id del tenant, asi que agregar un tenant no altera los datos de los demas.
- Las particiones de SpaPhish tambien son deterministas por semilla, con
  verificacion explicita de cero solapamiento de grupos entre particiones.
- La descarga del corpus verifica el hash SHA-256 publicado: una descarga truncada
  que pasara inadvertida contaminaria el entrenamiento de una forma dificil de
  diagnosticar despues.
