# Bitácora de construcción

Registro de qué se construyó, en qué orden, y —sobre todo— **los defectos que
aparecieron en el camino y qué enseñaron**. Está pensado para dos usos: retomar el
trabajo dentro de un mes sin haber perdido el contexto, y tener a mano las
respuestas cuando en la defensa pregunten «¿por qué está hecho así?».

Los defectos están documentados con la misma prolijidad que los aciertos, porque
varios son material de defensa: un tribunal valora más un proyecto que sabe dónde
falló que uno que presenta todo como si hubiera salido bien de entrada.

---

## Estado actual

Cifras reproducibles con `make seed && make eval` (referencia fija
2026-08-19T15:00).

| | |
|---|---|
| Tests | **127**, todos pasan (`make test`) |
| Código | ~15.500 líneas de Python (incluidos tests) + 2.800 de TypeScript |
| Buzón sembrado | 2 clientes, 3.215 correos, 24 escenarios con ground truth |
| Capa 5 (SpaPhish, prueba) | BETO afinado · F1 **0,958** · precisión 0,981 · FPR 2,0 % |
| Motor · señalización | Andina F1 **0,938** FPR 3,7 % · Rivas F1 0,800 FPR 4,3 % |
| Motor · alerta | Andina F1 **0,897** FPR **0 %** · Rivas F1 **1,000** FPR **0 %** |
| Cobertura de capas | **16/16** y **2/2**: cada ataque activó las capas que declara |
| Latencia | 58 ms por correo (p50, las cinco capas) |

Sobre esas cifras, tres aclaraciones que hay que tener a mano:

- **El FPR está bajo el techo del 5 % en los dos clientes**, y en el umbral de
  alerta es 0 %. Los falsos positivos que quedan son de *cola horaria* (ver el
  defecto 16) y alcanzan nivel «sospechoso», que marca sin notificar.
- **El F1 de 0,800 en Rivas es artefacto del tamaño de muestra**: ese cliente
  tiene sólo 2 ataques, así que un único falso positivo hunde la precisión a
  0,667. Con n=2 el F1 no es informativo; hay que leer los conteos.
- **La fecha de referencia está fija a propósito.** Sin fijarla, sólo cambiar la
  hora de la corrida mueve el F1 de un cliente entre 0,909 y 0,968.

Lo que **no** está hecho: autenticación en la API, conectores fuera de Gmail,
meta-clasificador entrenado para la fusión, despliegue. Todo eso el informe lo
ubica como líneas de extensión.

---

## Orden de construcción

Se ordenó por **riesgo**, no por módulo: primero lo que sin lo cual no hay nada, y
las piezas con dependencias externas al final.

### Día 1 · Cimientos

`pyproject.toml` con uv, `Makefile`, contratos del motor, esquema multi-tenant,
`TenantScope`, anonimización de PII y el generador del buzón sintético.

El orden interno importó: **los contratos primero**. `LayerScore` con su separación
entre `score` y `confidence` se escribió antes que cualquier capa, y eso condicionó
todo el diseño posterior para bien.

Al cierre: `make seed` poblaba dos clientes y pasaban los tests de aislamiento y de
PII.

### Día 2 · Motor sin ML

Capas 1 a 4, fusión, explicación y API completa. Al cierre ya había **demo
funcional** por HTTP con el respaldo léxico: se podía pegar un correo y ver el
scoreo con evidencia por capa.

Esto fue deliberado y es la razón de que el plan haya funcionado: si el
entrenamiento del transformer hubiera fallado, ya existía algo que mostrar.

### Día 3 · Capa 5 semántica

Descarga verificada de SpaPhish, saneamiento, partición sin fuga, baseline
TF-IDF (30 s) **primero** como red de seguridad, y después el fine-tune de BETO en
MPS.

### Día 4 · Frontend

Next.js con seis pantallas: bandeja, detalle del mensaje, panel, análisis en vivo,
privacidad y ajustes.

### Día 5 · Gmail, evaluación y documentación

Conector con OAuth de loopback, ingesta de `.eml`, evaluación con ablación, guión
de demo y esta documentación.

---

## Defectos encontrados y qué enseñan

Ordenados por lo que aportan conceptualmente, no cronológicamente.

### 1. Confundí dos nociones de confianza

**Qué pasaba.** La capa 5 usaba `|p − 0,5| · 2` como peso de fusión. Con una
probabilidad de 0,52 eso da 0,04, así que un «probablemente sea fraude» se fundía
como si la capa no hubiera opinado. Dos ataques reales quedaban bajo el umbral.

**La raíz.** Son dos cosas distintas que estaba tratando como una:

- *Distancia a la frontera de decisión* (`margin`): sirve para decidir si escalar a
  una segunda opinión. Es lo que el informe le pide en la Sección 3.2.
- *Cuánto vale la opinión de esta capa* (`reliability`): depende del respaldo que
  respondió y de si había texto suficiente, **no** del valor de la probabilidad.

**Qué se hizo.** Se separaron en dos campos de `SemanticPrediction`, con la
justificación en el docstring. Las capas 1 a 4 ya usaban la noción correcta
(suficiencia de datos), así que el error era localizado.

**Qué enseña.** Que dos cantidades en el mismo rango [0,1] y con nombre parecido
pueden medir cosas incompatibles. Vale la pena nombrarlas distinto desde el
principio.

---

### 2. La capa 3 votaba «seguro» sobre lo que no sabía

**Qué pasaba.** El estudio de ablación mostró algo raro: **apagar la capa 3
mejoraba** el F1 de alerta (+0,071). Una capa que resta.

**La raíz.** La capa 3 era la única que siempre declaraba confianza 1,0. Cuando el
dominio remitente era desconocido y no se parecía a nada, devolvía `score=0` con
confianza plena. Con peso 0,24 —el mayor— eso es un voto fuerte de «está limpio»
que diluía el puntaje de los ataques desde dominios nuevos y de las cuentas
legítimas comprometidas.

Pero **no imitar a nadie no es evidencia de legitimidad**: la mayoría de los
remitentes nuevos tampoco imita a nadie. Juzgar a un desconocido es tarea de la
capa 2. La capa 3 estaba opinando fuera de su competencia.

**Qué se hizo.** Confianza 1,0 cuando el dominio está en el conjunto conocido o
cuando encontró un parecido concreto; **0,3** cuando es desconocido y no se parece
a nada. Es el mismo principio de abstención que ya aplicaban las capas 1, 2 y 4.

**Resultado.** F1 de alerta 0,897 → **0,933**, recall 0,812 → 0,875.

**Qué enseña.** Que la ablación no es un adorno para el informe: encontró un
defecto de diseño que ninguna métrica agregada mostraba. Y que «no encontré nada»
y «está limpio» son afirmaciones distintas, en cualquier capa.

---

### 3. Inferencia circular en la taxonomía de intención

**Qué pasaba.** Todo correo que mencionara un CBU adquiría un «pedido de secreto»,
atribuido además a «el modelo semántico» — que en modo léxico no existe.

**La raíz.** Derivaba intenciones desde las dimensiones de persuasión. Pero con el
respaldo léxico esas dimensiones **se derivaban de las intenciones**, así que
invertirlas era razonar en círculo. Y el mapa intención→persuasión es de muchos a
muchos: «cambio de datos bancarios» implica la dimensión de compromiso, y «pedido
de secreto» también, así que invertir compromiso agregaba secreto a cualquier
mensaje que hablara de un CBU.

**Qué se hizo.** La inversión sólo se aplica si las dimensiones vienen de un modelo
entrenado (`from_model=True`, parámetro obligatorio), y sólo para las dos
dimensiones cuya correspondencia es prácticamente biunívoca:
`authority → autoridad` y `distraction → urgencia`.

**Qué enseña.** Que un mapa de muchos a muchos no se recorre al revés sin más. Y
que conviene desconfiar de una inferencia que produce conclusiones demasiado
seguido.

---

### 4. Los CBU y CUIT de los escenarios eran inválidos

**Qué pasaba.** El escenario del BEC del gerente no detectaba el CBU. El detector
funcionaba bien; el dato estaba mal.

**La raíz.** Había escrito los CBU y CUIT a mano, con dígito verificador
incorrecto. Como el detector los valida de verdad, no los marcaba — y el escenario
pasaba como «ataque no detectado» cuando en realidad el dato era falso.

**Qué se hizo.** Los identificadores se **calculan** con `make_cbu()` y
`make_cuit()`, nunca se escriben. Y hay dos tests que recorren todos los escenarios
verificando que cada CBU y cada CUIT tenga dígito verificador válido.

**Qué enseña.** Que los datos de prueba necesitan sus propios tests. Un conjunto de
prueba con un defecto silencioso es peor que no tenerlo: da una falsa sensación de
cobertura.

---

### 5. La capa 4 duplicaba su propia señal

**Qué pasaba.** Cualquier correo de la tarde recibía un puntaje temporal inflado.

**La raíz.** Emitía dos señales, «fuera del horario declarado» y «hora rara según
el histograma», que miden **el mismo hecho** desde dos fuentes. Se sumaban entre sí
por unión probabilística.

**Qué se hizo.** Una sola señal `TEMPORAL_UNUSUAL_HOUR` que toma la evidencia más
fuerte de las dos, y cuyo texto menciona cuál fue.

**Qué enseña.** Que al combinar señales dentro de una capa hay que verificar que
sean independientes, no sólo que estén bien calculadas.

---

### 6. `extract_signature` devolvía el mensaje entero

**Qué pasaba.** Correos legítimos de un remitente conocido disparaban
`SENDER_SIGNATURE_MISMATCH`.

**La raíz.** La función tomaba las últimas seis líneas no vacías. En un cuerpo de
tres líneas eso es **el cuerpo entero**. Dos plantillas distintas del mismo
remitente comparaban entonces como «la firma cambió», cuando lo que había cambiado
era el texto del mensaje.

Y había una segunda causa, en los datos: el generador unía cuerpo y firma con un
solo `\n`, sin la línea en blanco que tiene un correo real, así que el extractor no
podía separarlos ni con la lógica corregida.

**Qué se hizo.** La firma ahora es el bloque final separado por una línea vacía, con
tope de seis líneas y exigiendo que quede cuerpo antes. Si no se puede aislar,
devuelve vacío y la capa 1 simplemente no evalúa la firma en ese mensaje: **preferir
el silencio a una comparación sin sentido**. Y el generador pone línea en blanco.

**Qué enseña.** Que una heurística «deliberadamente simple» puede ser simplemente
incorrecta, y que conviene que devuelva «no sé» en vez de un resultado dudoso.

---

### 7. Las plantillas sintéticas quedaban fuera de distribución

**Qué pasaba.** BETO le daba probabilidad 0,99 de phishing a una «Solicitud de
cotización» perfectamente legítima.

**La raíz.** Mis plantillas tenían cuerpos de dos oraciones (~150 caracteres). Los
correos legítimos de SpaPhish, con los que se entrenó el modelo, tienen una mediana
de **1.093 caracteres**. Las plantillas quedaban fuera de la distribución de
entrenamiento, y el buzón sintético dejaba de ser un banco de pruebas válido para
la capa 5.

**Qué se hizo.** Se reescribieron las plantillas con la estructura de un correo
comercial real: saludo, contexto, números concretos, un pedido y un cierre. Mediana
de 150 → **454 caracteres**.

**Qué enseña.** Que los datos sintéticos tienen que parecerse a los datos de
entrenamiento en las dimensiones que el modelo usa, y el largo del texto es una de
ellas. Fue tentador tocar el motor para que el número mejorara; el problema estaba
en los datos.

---

### 8. La bandeja ignoraba el hábito horario de cada remitente

**Qué pasaba.** Un correo legítimo del organismo fiscal quedaba marcado.

**La raíz.** `recent_inbox` repartía los correos a lo largo de la jornada del
tenant, ignorando el hábito de cada remitente. El organismo notifica siempre a las
6:30, así que ubicarlo a las 9:30 hacía que la capa 1 detectara —**con razón**— que
ese remitente nunca escribe a esa hora. El correo era legítimo y la capa funcionaba
bien: el defecto estaba en los datos.

**Qué se hizo.** La bandeja muestrea la hora de la misma distribución que usó el
historial, por remitente, restringida a día hábil. Eso mantiene coherentes a la vez
la capa 1 (que compara al remitente contra sí mismo) y la capa 4 (que exige día
hábil).

**Qué enseña.** Que cuando un control negativo falla, el primer sospechoso es el
dato, no el detector. Dos veces seguidas fue así.

---

### 9. El léxico bancario confundía mención con pedido

**Qué pasaba.** «Adjuntamos el comprobante de la transferencia» disparaba la
intención de cambio de datos bancarios.

**La raíz.** El patrón era `\btransferencia\b`, a secas. Pero la intención es
*«solicitud de cambio de datos bancarios o de pago»*, no *«el mensaje menciona un
pago»*. Un comprobante es exactamente lo contrario de un pedido.

**Qué se hizo.** Se exige contexto de solicitud o de cambio: `transferir a`,
`hacer/realizar/procesar una transferencia`, `abonen a esta cuenta`, `titular:`.
Los patrones sueltos `transferencia`, `orden de pago` y `titular` se eliminaron.

**Qué enseña.** Que al escribir un léxico hay que enunciar la intención con
precisión y después verificar que cada patrón la capture, no sólo que aparezca en
los ejemplos positivos.

---

### 10. La estratificación de las particiones estaba rota

**Qué pasaba.** Entrenamiento con 70,7 % de phishing, validación y prueba con
9,6 %. El corpus está al 52,3 %.

**La raíz.** La asignación codiciosa de grupos elegía la partición con mayor
déficit **total** sumando ambas clases, así que ignoraba la composición del grupo.
Como las campañas grandes del corpus son casi todas de phishing, se apilaban en la
partición más grande.

**Qué se hizo.** Se minimiza el máximo de los dos cocientes de ocupación, uno por
clase. Resultado: 52,4 % en las tres particiones, con cero solapamiento de grupos.

**Qué enseña.** Que una asignación multi-restricción necesita una función de costo
que mire cada restricción por separado.

---

### 11. La selección del checkpoint descartaba la explicación

**Qué pasaba.** BETO daba peor persuasión que el baseline (macro 0,556 contra
0,754), y `social_proof` daba F1 exactamente **0,000**.

**Dos causas.**

La primera: seleccionaba el checkpoint sólo por F1 binario, y el mejor F1 binario
se alcanzaba en la **primera época**, cuando las cabezas de persuasión todavía no
habían aprendido nada. Las épocas 2 a 4 las mejoraban de 0,71 a 0,78, pero ese
estado se descartaba.

La segunda: no compensaba el desbalance. Autoridad aparece en el 92 % del corpus y
prueba social en el 8 %, así que la cabeza aprendía a responder siempre «no» en las
raras.

**Qué se hizo.** Criterio de selección combinado
(`F1_binario + 0,25 · F1_macro_persuasión`) y `pos_weight` por dimensión con techo
de 8.

**Resultado.** Se eligió la época 4. Persuasión macro 0,556 → 0,741,
`social_proof` 0,000 → 0,257. Y el binario mejoró de paso: **BETO pasó de perder
contra el baseline a ganarle** (F1 0,939 → 0,958).

**Qué enseña.** Que en un modelo multi-tarea el criterio de selección es una
decisión de diseño, no un detalle. Y que un F1 de exactamente 0,000 en una clase
casi siempre significa desbalance sin compensar, no un modelo que no aprendió.

---

### 12. El orden de inserción de SQLAlchemy

**Qué pasaba.** `FOREIGN KEY constraint failed` al sembrar.

**La raíz.** `Message.tenant_id` tenía una clave foránea a `tenants`, pero sin un
`relationship()` declarado la unidad de trabajo no sabía que debía insertar el
tenant primero.

**Qué se hizo.** Se declaró `Message.tenant`. No puede ser `viewonly=True`: las
relaciones de sólo lectura quedan fuera del grafo de dependencias del flush.

**Qué enseña.** Que en SQLAlchemy la clave foránea sola no ordena el flush; hace
falta la relación.

---

### 13. La fecha de referencia era feriado

**Qué pasaba.** Casi todos los escenarios caían en feriado o domingo, así que la
capa 4 se activaba en todos y tres controles negativos daban falso positivo.

**La raíz.** Los escenarios se ubicaban con «horas antes de ahora», y la referencia
que elegí (17/8/2026) es lunes **y feriado de San Martín**. Una hora relativa
depende del día de la semana en que se corra el seed.

**Qué se hizo.** Los escenarios se ubican en **días hábiles hacia atrás + hora
local** (`resolve_business_stamp`), y hay un calendario de feriados argentinos
compartido entre el generador y la capa 4 — así el generador no puede sembrar «un
martes normal» en un día que la capa considera feriado. Verificado con tres fechas
de referencia distintas, incluido el lunes feriado.

**Qué enseña.** Que en un conjunto de prueba con dimensión temporal, las
coordenadas tienen que ser semánticas («un día hábil a las 3 AM») y no relativas
(«hace 31 horas»).

---

### 14. El historial se solapaba con la bandeja

**Qué pasaba.** Con un lunes feriado, el corte del historial y el primer día de la
bandeja caían en el mismo viernes.

**La raíz.** El historial cortaba por **días calendario** y la bandeja anclaba en
**días hábiles**.

**Por qué importa.** Si se solapan, un correo puede contribuir al perfil contra el
cual se lo evalúa, y las métricas salen optimistas. Es fuga de información en el
conjunto de prueba.

**Qué se hizo.** El corte del historial se cuenta en días hábiles, reservando
cuatro para la bandeja. Y el test que lo verifica afirma la propiedad directamente
(`max(historial) < min(bandeja)`) en lugar de comprobar una ventana de horas.

**Qué enseña.** Que dos módulos que comparten una frontera temporal tienen que
medirla en la misma unidad. Y que el test debe afirmar la propiedad, no su
implementación.

---

### 15. Un histograma horario irreal

**Qué pasaba.** El histograma del tenant moría a las 15 h, así que cualquier correo
de la tarde parecía anómalo.

**La raíz.** Muestreaba la hora de envío de una sola gaussiana. El correo de oficina
tiene **dos picos**: la mañana y después del mediodía.

**Qué se hizo.** Muestreo bimodal, con la proporción del pico de la tarde en 0 para
los remitentes automáticos (bancos, organismos), que sí disparan a hora fija.

**Qué enseña.** Que un dato sintético mal distribuido no produce un error visible:
produce una capa que mide contra una referencia equivocada.

---

---

## La auditoría adversarial

Terminado el prototipo se le pasó una auditoría automatizada por seis dimensiones
—privacidad, aislamiento, motor, métricas, API y frontend—, y cada hallazgo pasó
por un verificador escéptico cuyo trabajo era **refutarlo** antes de aceptarlo.

De 71 candidatos, 8 se verificaron y **4 quedaron confirmados**; los otros 4 eran
falsos positivos del auditor. Los confirmados eran todos reales y ninguno lo había
visto yo. Van del 16 al 21 en la lista de defectos.

Lo que la auditoría **confirmó que sí se sostiene**, y vale saberlo:

- El aislamiento multi-tenant. Todo acceso pasa por `TenantScope`, la derivación
  HKDF por cliente es correcta y la bóveda de uno no abre el mapa del otro.
- Que el cuerpo crudo no llega a la inferencia remota, sostenido por el invariante
  de que `store_email` es el único insertor.
- Que el umbral se calibra en validación y no se toca la partición de prueba.
- Que no hay fuga de grupos entre particiones.

### 16. Un CBU en bloques de cuatro salía en claro hacia el modelo remoto

**El más grave.** `CBU_RE` exigía la forma 8+14 con un solo separador. Los bancos,
los resúmenes de homebanking y los correos reales escriben el CBU **en bloques de
cuatro**: `2850 5909 4000 0012 3456 72`. Esa forma no matcheaba, así que el CBU no
se detectaba, salía intacto hacia Gemini, y la pantalla de privacidad informaba
«este mensaje no contenía información personal identificable».

Con bancos cuyo código empieza en 0 —017 Galicia, 011 Nación, la mayoría— era
peor: el patrón de teléfono se comía los primeros doce dígitos y dejaba el resto
del CBU en claro, mientras el panel reportaba un teléfono inexistente.

El corpus sembrado no lo exponía porque los escenarios escriben los 22 dígitos
corridos, y el test cubría sólo esa forma. **Aparecía recién con correo real.**

**Qué se hizo.** Los identificadores numéricos ya no se buscan por formato: se
localizan corridas de dígitos con cualquier separador y se recorren sus ventanas
del largo esperado, aceptando sólo las que **validan el dígito verificador**. El
checksum es el filtro, así que no hace falta anticipar cada forma de escritura.
Cubre CBU y CUIT en las cinco formas, y el remito de once dígitos sigue sin
marcarse porque no valida.

Y la leyenda de la pantalla pasó de «no contenía» a «**no se detectó**». La
diferencia importa: la ausencia de marcadores significa que el detector no
encontró nada, no que el mensaje esté libre de datos personales. Afirmar lo
segundo era que la pantalla que sirve de evidencia de la garantía prometiera más
de lo que el sistema puede saber.

### 17. `ingest()` perfilaba el correo antes de puntuarlo

En el camino de producción —el conector Gmail— se perfilaban todos los correos y
después se puntuaban, con lo cual **cada mensaje se evaluaba contra un perfil que
ya lo incluía**. Consecuencias medidas:

- La capa 2 nunca emitía primer contacto: la arista ya existía, creada por el
  propio correo del atacante. Y sin esa señal, el refuerzo correspondiente jamás
  se disparaba.
- El nombre visible del atacante quedaba registrado como dirección legítima de ese
  nombre, así que la detección de suplantación se apagaba.
- La hora del propio correo entraba en el histograma y diluía su anomalía.

En un caso concreto —un BEC de las 4 AM pidiendo cambio de CBU— el riesgo pasaba
de 86 (crítico) a quedar por debajo del umbral.

**Y el defecto sólo afectaba al camino de producción**: el seed puntúa y perfila
por separado, así que las métricas del informe no lo mostraban. Era un bug que la
demo sembrada no podía revelar, y por eso vale doble haberlo encontrado.

**Qué se hizo.** Se puntúa primero, con el conocimiento previo a esos correos, y
se perfila después. Es el mismo principio que separa el historial de la bandeja
evaluada: un correo no puede contribuir al contexto contra el cual se lo juzga.

### 18. `score_pending()` dentro de un GET tumbaba la demo

`GET /api/inbox` puntuaba la bandeja y confirmaba recién al final, manteniendo la
transacción de escritura de SQLite durante los 34 a 96 segundos del recorrido.
SQLite admite un solo escritor y el timeout por defecto es de 5 segundos, así que
la segunda petición moría con `database is locked` y devolvía 500. Reproducido:
cuatro peticiones concurrentes daban 500/500/500/200.

Escenario cotidiano de exposición: abrís la bandeja, un segundo después el panel,
y el panel devuelve error.

**Qué se hizo.** Confirmar **por mensaje** en lugar de al final, para liberar el
candado entre uno y otro; `busy_timeout` de 30 s en lugar de 5; y un candado de
proceso para que dos peticiones no hagan el mismo trabajo. Verificado: seis
peticiones concurrentes, todas 200, cero errores.

### 19. La bandeja de un cliente bajo el nombre de otro

Las pantallas no cancelaban las peticiones en vuelo. Si dos cambios de cliente se
solapaban, ganaba la respuesta que llegaba última y no la del cliente elegido, y
**el estado quedaba mal de forma permanente**. Ocurría justo en la pantalla con la
que se demuestra el aislamiento lógico.

No hacía falta una red lenta para provocarlo: la primera petición después de
sembrar tarda segundos por el defecto 18.

**Qué se hizo.** Un contador de peticiones descarta las respuestas viejas, se
limpia el estado del cliente anterior al cambiar, y se verifica que el
`tenant_id` que devuelve la respuesta sea el vigente antes de mostrarla. En las
cuatro pantallas afectadas.

### 20. La clave de la API y el cuerpo del correo en los logs

Dos fugas por mensajes de error:

- La clave de Gemini viajaba como parámetro de consulta. Los mensajes de excepción
  de `requests` incluyen la URL completa, así que cualquier fallo de red la
  imprimía en el log. En una demo sin internet, el primer mensaje sospechoso
  habría escrito la clave en pantalla.
- El `except` del conector Gmail guardaba `str(exc)` en `ConnectorState.last_error`.
  Un fallo de SQLAlchemy sobre el INSERT arrastra la sentencia con sus parámetros,
  es decir el asunto y el cuerpo sin anonimizar. Y `last_error` **se sirve al
  frontend** por `GET /api/connectors`: era PII persistida y expuesta por la API.

**Qué se hizo.** La clave va en un encabezado. Los errores se sanean: de los
propios se conserva el mensaje, de cualquier otro sólo el tipo. El detalle
completo va al log de depuración, que no se publica.

Bonus del mismo hallazgo: `data/*.db-wal` no estaba en `.gitignore`, y la base
corre en WAL. Un `git add -A` habría publicado correo real en el repositorio de la
tesis. Y la clave maestra por defecto —que es pública— ahora emite una advertencia
al arrancar, porque con ella todas las claves derivadas son calculables.

### 21. Jaccard era la medida equivocada para comparar firmas

Apareció al investigar el último falso positivo. Un remitente legítimo disparaba
«la firma cambió» aunque su firma fuera **idéntica** a la del historial.

La causa: el perfil acumula la unión de todas las firmas que ese remitente usó
alguna vez, y el mensaje actual trae una sola. Jaccard entre un conjunto de un
elemento y otro de noventa y seis da 0,01 **aunque ese elemento esté entre los
noventa y seis**.

La pregunta que la capa quiere hacer no es «¿son iguales estos dos conjuntos?»
sino «¿esta firma se parece a alguna que este remitente ya usó?», y eso es
**contención**, no similitud.

Y había una segunda causa, en los datos: `--reset` borraba los correos pero **no
los perfiles**, así que se acumulaban entre siembras. Los 96 shingles venían de
nueve corridas mezcladas, incluidas las previas al arreglo del defecto 6. El
upsert acumulativo es correcto y deliberado para la sincronización incremental de
Gmail; lo que estaba mal era resembrar sin limpiar.

**Qué se hizo.** `containment()` en lugar de `jaccard()` para la firma, y `--reset`
limpia también perfiles y aristas. Verificado: 2.334 correos de historial y 2.334
en la suma de `message_count`, coherentes.

---

## Decisiones que conviene poder defender

Están desarrolladas en [`arquitectura.md`](arquitectura.md); acá va el resumen y la
respuesta corta.

| Decisión | Respuesta corta |
|---|---|
| La taxonomía de intención es **derivada**, no aprendida | SpaPhish no trae esas tres etiquetas: trae el binario y las cinco dimensiones de Ferreira. Se derivan de ellas más patrones léxicos, y está documentado como derivación |
| Los adjuntos se evalúan en la capa 5 | La arquitectura del informe no tiene capa para el vector de entrega. Se puso donde se examina contenido, y queda anotada como candidata a sexta capa |
| El control de fuga es por casi-duplicados, no por remitente | SpaPhish no publica el remitente. Lo que sí tiene son variantes de campaña, que es la fuga que realmente importa acá |
| Se entrena sobre texto anonimizado | En inferencia la capa nunca ve texto crudo. Entrenar con crudo sería desajuste entre entrenamiento y servicio |
| Umbral 0,97 para agrupar casi-duplicados | Criterio verificable: es el valor más permisivo que no produce ningún grupo de clase mixta (con 0,85 había tres) |
| El tenant sale de un header | Limitación del prototipo, no diseño. La simplificación está en la autenticación, no en el aislamiento |
| Se reportan **dos** umbrales operativos | El sistema tiene dos respuestas: señalizar conviene sensible, alertar conviene específico. Un cambio de CBU legítimo debe caer en señalización, y con una sola métrica eso contaría como error |

---

## Lo que quedó sin resolver

### `rafaga_remitente_nuevo_2` no se detecta (27,2 → limpio)

BETO le da probabilidad **0,095** a ese mensaje y **0,99** a los otros dos, casi
idénticos, de la misma ráfaga. Es varianza del modelo sobre texto muy corto.

**Se decidió no tocarlo.** Ajustar el motor justo después de ver cuál caso falla es
calibrar contra el propio conjunto de prueba. Y en términos operativos la campaña
**sí** se detecta: dos de sus tres mensajes quedan marcados, y el tercero alcanza
para la alerta.

Queda como evidencia honesta de una limitación del transformer con 978 ejemplos de
entrenamiento.

### Las capas 3 y 4 aportan −0,034 al F1 de alerta

Después de corregir la confianza de la capa 3, ambas quedan levemente negativas en
ese umbral. Con 16 ataques, un solo mensaje que cambia de nivel mueve 0,03, así que
está dentro del ruido de la muestra. Conviene volver a medirlo si el conjunto de
escenarios crece.

### El baseline gana en ROC-AUC

BETO gana en F1, precisión, recall y FPR, pero el baseline gana en ROC-AUC (0,991
contra 0,981). Significa que el baseline **ordena** mejor el conjunto completo,
mientras que BETO tiene mejor punto de operación en el umbral calibrado. Es un
matiz que vale mencionar si preguntan por la comparación.

---

## Qué haría a continuación

Ordenado por relación entre valor y esfuerzo:

1. **Autenticación en la API.** Es la limitación más visible. Reemplazar una
   función de `api/deps.py` por una que lea el tenant de una sesión.
2. **Más escenarios.** Con 24, un caso mueve varios puntos de F1. Cincuenta harían
   las métricas mucho más estables y volverían interpretables los −0,034 de la
   ablación.
3. **Sexta capa de adjuntos.** Hoy vive dentro de la capa 5 por falta de lugar en
   la arquitectura. Separarla la haría medible por ablación.
4. **Meta-clasificador para la fusión.** El informe ya lo ubica en etapas
   posteriores. Con más escenarios etiquetados es entrenable, y reemplazaría los
   pesos y refuerzos elegidos a mano.
5. **Conjunto propio en operación.** Es lo que cambiaría el balance entre BETO y el
   baseline, y lo único que permite estimar el sesgo de dominio.
