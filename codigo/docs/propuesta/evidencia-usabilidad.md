*Relevamiento del 6 de noviembre de 2026.*

# Evidencia de usabilidad de Tero — síntesis

Leí las seis planillas (`docs/prueba-usabilidad/Usabilidad_consolidado.xlsx` y `docs/evaluacion-heuristica/Heuristica_E1..E5_*.xlsx`), `docs/como-funciona.md`, `docs/guion-demo.md`, `docs/arquitectura.md` y las pantallas de `frontend/src/app/`.

---

## 0. Advertencias de honestidad sobre las fuentes (leer primero)

Tres cosas que conviene decir antes de usar esta evidencia como fundamento:

1. **Los cinco "expertos" de la evaluación heurística son agentes de IA, no personas.** La celda "Evaluador" de cada planilla lo declara textualmente: `E1 · Agente IA (especialista en usabilidad)`, `E2 · Agente IA (diseño de interfaces)`, `E3 · Agente IA (seguridad y fraude, doble experto)`, `E4 · Agente IA (frontend, accesibilidad y redacción)`, `E5 · Agente IA (producto para PyMEs)`. Todas con fecha 22/10/2026 y entorno "Prototipo local". Es una inspección automatizada muy detallada y con evidencia textual verificable, pero **no es juicio de expertos humanos**; conviene nombrarla así en el informe.
2. **Las hojas "Resumen" de las cinco planillas heurísticas están sin calcular.** Contienen las fórmulas de la tabla heurística × gravedad, pero ningún valor cacheado (solo 22 celdas no vacías, que son los rótulos). Los conteos por gravedad y por heurística que doy abajo los calculé yo recorriendo la hoja "Hallazgos"; no están en la planilla.
3. **La prueba con usuarios sí parece tener datos de personas reales** (cinco perfiles con ocupación descrita, observaciones de moderador, citas textuales de cierre, SUS individual por ítem). No hay en el repo un protocolo ni consentimientos que lo confirmen, pero la planilla es internamente consistente. Las hojas de agregado ("Promedio"/"Mediana" en Resumen) también están como fórmulas sin calcular, aunque el valor aparece escrito a mano más abajo: promedio 68,5 · mediana 70.
4. **Lo que no está:** no hay grabaciones, tiempos por tarea, ni número de clics medido (solo "clics muertos" contados a ojo por el moderador). No hay planilla de severidad consolidada entre los cinco evaluadores heurísticos (la hoja Instrucciones dice que eso se haría después; no se hizo).
5. **Las líneas de código citadas en las planillas ya no coinciden** con el estado actual del repo (hay trabajo en paralelo). Verifiqué que los textos citados siguen existiendo, pero corridos: p. ej. la planilla cita `mensaje/[id]/page.tsx:435` para la cita al informe y hoy está en la **línea 461**; `:472` para el recuadro "aun asi es fraudulento" está hoy en la **502**.

---

## 1. La prueba con usuarios: qué se midió y con quién

**Fuente:** `docs/prueba-usabilidad/Usabilidad_consolidado.xlsx`, hojas Resumen, Tareas, SUS, Incidencias, Hallazgos, Cierre.

**Objetivo declarado (hoja Resumen, fila 2):** verificar RNF-08 — "que una persona sin formación en seguridad comprenda una alerta en menos de 30 segundos y opere las funciones principales sin asistencia".

| Código | Perfil | Ocupación | Superficie | SUS |
|---|---|---|---|---|
| U1 | P2 · administrativa de pagos | Responsable de pagos a proveedores | Extensión en Gmail | 65 |
| U2 | P2 · administrativa de pagos | Operadora de pagos y cobranzas, 30–60 órdenes/semana | Extensión en Gmail | 72,5 |
| U3 | P1 · dueño de PyME | Dueño de marca de indumentaria; autoriza él los pagos | Panel web | 60 |
| U4 | P1 · dueña de PyME | Socia; maneja lo comercial y financiero | Panel web | 70 |
| U5 | P3 · técnico de MSP | Soporte e infra en un MSP con ~30 clientes PyME | Panel web | 75 |

SUS promedio 68,5 · mediana 70 · rango 60–75 (umbral de referencia 68, Bangor et al. 2009). **El perfil que menos puntúa es el dueño (U3, 60); los administrativos quedan por debajo o apenas por encima del umbral (65 y 72,5).**

Las tareas, según la hoja Recorrido de las planillas heurísticas (que usa el mismo set):

- **T1** — identificar cuál de los correos de la bandeja es el más peligroso y decir por qué.
- **T2** — leer la alerta crítica de cambio de CBU y explicar con palabras propias qué pasó y qué haría.
- **T3** — reportar ese correo.
- **T4** — confirmar como legítimo un correo marcado como sospechoso.
- **T5** — en el panel, encontrar la casilla más atacada y ajustar la sensibilidad.

---

## 2. Tareas no completadas o completadas con dudas

**Técnicamente: ninguna tarea se falló.** Pero hay tres matices importantes, y el más importante no es un fallo de tarea sino un hueco de producto.

### 2.1 El único "no cumple": U1 en T2

`Tareas`, fila U1/T2: *"Completada / **No cumple**"*. La explicación final fue correcta (dijo que la dirección no es la del proveedor y que no pagaría sin llamar), pero **no la dio en la primera lectura del veredicto**: necesitó releer el párrafo y después ir a buscar la dirección al encabezado de Gmail. Además **no abrió ninguna de las dos secciones plegadas: no se dio cuenta de que se desplegaban**. Al cerrar, buscó un botón en el banner y no lo encontró. Tasa T2: 4 de 5 (80 %), justo en el umbral.

### 2.2 La única "completada con ayuda": U3 en T5

`Tareas`, fila U3/T5: *"Completada con ayuda"*. Identificó la casilla y cambió el perfil de sensibilidad, pero **necesitó una pista del moderador para salir del Panel hacia Ajustes: "no hay nada que los una"**. Mismo participante: aplicó el perfil dos veces porque no hay indicador mientras reevalúa, y advirtió solo que el cambio rige para toda la empresa cuando en la casilla de pagos lo quería más alto.

### 2.3 T3 y T4 son "No aplica" para los dos perfiles administrativos

Esto es el hallazgo más fuerte de toda la prueba y no figura como tarea fallida. `Tareas`, filas U1/T3, U1/T4, U2/T3, U2/T4, texto idéntico:

> *"No aplica a este perfil. El personal administrativo usa únicamente la extensión dentro de Gmail, y la extensión avisa pero no incluye acciones de respuesta: reportar y marcar como legítimo viven en el panel, que este perfil no opera. Se registra como hallazgo de mejora, no como tarea fallida."*

La hoja Resumen lo nombra "brecha de producto": *"La extensión avisa y no deja responder: no tiene un solo botón de acción, aunque su propia lista de consejos dice reportar el mensaje. Los dos administrativos resolverían por fuera, reenviando el correo o avisando por WhatsApp o por teléfono, y el aviso nunca llega a la empresa dentro del producto."*

### 2.4 Dudas que no impidieron terminar (todas de Tareas)

- **U3, T1:** preguntó **dos veces** cuál de los críticos empatados en el máximo era el peor, "sin encontrar respuesta en pantalla". Intentó ordenar por riesgo haciendo clic en el encabezado de fecha.
- **U4, T1:** *"preguntó dos veces qué eran los números sueltos de la derecha y **nunca lo entendió**; tampoco entendió la palabra ataque del pie de la fila"*.
- **U5, T1:** *"interpretó los números 2 3 5 por **deducción propia**"*; leyó la etiqueta "ataque" sin entender de dónde sale hasta encontrar el pie de la lista.
- **U3, T2:** el recuadro de "aprueba las tres verificaciones y aun así es fraudulento" *"le rompe la lógica de los tres controles en verde y volvió sobre él dos veces"*.
- **U3 y U4, T2:** buscaron el CBU para compararlo con la ficha del proveedor y encontraron un marcador en lugar del número. U4: *"entendió que es por privacidad pero dijo que así el correo no le sirve para decidir"*.
- **U4, T2:** *"Abandonó la evidencia por capa por jerga y preguntó a qué informe se refieren las citas."*
- **U1, T1:** hizo clic sobre el punto rojo de la fila de Gmail creyendo que era un botón y se le abrió el correo.
- **U2, T1:** al abrir el correo del dominio cirílico no apareció ningún banner; **cerró y reabrió dos veces creyendo que no cargaba**.

### 2.5 El veredicto del RNF-08 (hoja Resumen, filas 25–31)

Las cinco condiciones se cumplen. Pero la propia hoja matiza: *"La verificación no significa que la interfaz esté terminada: quedaron **34 incidencias agrupadas en 14 hallazgos, dos de ellos de gravedad catastrófica y ocho de gravedad mayor**"*.

Y dos lecturas que son, a mi juicio, lo más citable del documento entero:

> *"Los cinco participantes atribuyeron la comprensión a lo mismo: la primera línea del veredicto, con el nivel, el puntaje y la consigna en castellano, y el motivo del dominio parecido. **Ninguno usó la evidencia por capa para entender: cuatro la saltearon explícitamente por jerga.** El valor está concentrado en las primeras líneas, y eso es a la vez el logro y el límite: **todo lo que está después de la segunda pantalla no se lee**."*

> *"Cuatro de los cinco participantes, por su cuenta, anticiparon el mismo desenlace si un falso positivo no se puede corregir o si la corrección no queda registrada: **dejar de mirar los avisos**. Dos lo dijeron con un caso propio."*

---

## 3. Los 14 hallazgos consolidados de la prueba con usuarios

Hoja `Hallazgos`. Columnas originales: gravedad (0–4, escala Nielsen 1995) y participantes afectados. **Esta es la tabla de severidad × frecuencia que pedías, y es la única que existe con esos dos datos juntos.**

| # | Hallazgo | Pantalla/flujo | Tareas | Participantes | Grav. |
|---|---|---|---|---|---|
| 1 | El banner de la extensión informa y no deja responder: no tiene un solo botón de acción | Extensión Gmail | T2 | **2 de 2 en extensión** | **4** |
| 2 | Reportar y marcar como legítimo no dejan rastro, no se pueden deshacer y no se sabe a quién llegan | Reportar/confirmar | T3, T4 | **3 de 3 en panel** | **4** |
| 3 | El consejo "reportar el mensaje" no es la acción: el botón real está a dos pantallas | Varias | T2, T3 | **5 de 5** | 3 |
| 4 | Las tres acciones están pegadas y se aplican con un clic, sin confirmación | Reportar/confirmar | T3, T4 | 3 de 3 en panel | 3 |
| 5 | Lo accionable está escondido: secciones plegadas en la extensión, botones al pie en el panel | Varias | T2, T3, T4 | **5 de 5** | 3 |
| 6 | No se puede priorizar: la lista va por fecha, arranca con limpios y varias alertas empatan en el máximo | Varias | T1 | **5 de 5** | 3 |
| 7 | El CBU, el dato con el que se decide un pago, aparece anonimizado, sin resaltar y sin contraste con el histórico | Detalle | T2 | 3 de 3 en panel | 3 |
| 8 | El recuadro "aprueba las tres verificaciones y aun así es fraudulento" aparece fuera de contexto y contradice al usuario | Detalle | T2, T4 | 3 de 3 en panel | 3 |
| 9 | La sensibilidad es de toda la empresa, la pantalla no lo dice y el cambio no muestra progreso | Ajustes | T5 | 3 de 3 que hicieron T5 | 3 |
| 10 | Con rol lector la respuesta solo alcanza a la casilla vinculada a la cuenta | Reportar/confirmar | T4 | 1 de 3 (lo detectó el técnico) | 3 |
| 11 | El panel muestra dónde está el problema y no lleva al arreglo; las casillas más atacadas empatan | Panel | T5 | 3 de 3 que hicieron T5 | 3 |
| 12 | Indicadores sin leyenda: números de capa, etiquetas de verdad de referencia, marcas sin la palabra del nivel | Varias | T1 | **5 de 5** | 2 |
| 13 | El correo con dominio cirílico se marca en la lista y se abre sin banner | Extensión | T1 | 1 de 2 en extensión | 3 |
| 14 | **La jerga de la evidencia por capa expulsa al perfil administrativo y a los dueños** | Varias | T2 | **5 de 5** | 2 |

Datos cuantitativos sueltos de la hoja Incidencias que sirven para argumentar:

- **Entre 2 y 3 clics muertos por sesión** sobre el consejo "reportar el mensaje" (#14, #22, #29). U3 llegó a tres, y casi uno erróneo sobre "Reevaluar".
- El botón real de reportar está a **~1650 px de scroll** ("dos pantallas y media"), medido en incidencias #14 y #29.
- En el Panel, **siete clics muertos entre los tres participantes** sobre las filas de "casillas más atacadas", que no son enlaces (hallazgo #11).
- Los tres participantes del panel **aplicaron el perfil de sensibilidad dos veces** por falta de indicador de progreso (#9).

---

## 4. Problemas de contenido y lenguaje (el foco)

Agrupo por tipo. Marco **[U]** lo que salió de la prueba con usuarios (molestia observada) y **[E]** lo que salió de la inspección heurística (opinión de evaluador).

### 4.1 Jerga técnica y de machine learning en la pantalla donde se decide un pago

Es el hallazgo de contenido más repetido: lo levantan **los cinco evaluadores heurísticos y la prueba con usuarios**.

**[U]** Hallazgo 14 de la prueba, 5 de 5 participantes: *"La evidencia por capa usa abreviaturas de confianza, el término tenant, la sigla BEC, probabilidades con porcentaje y puntajes con dos decimales, además de citar secciones del informe. **Cuatro de los cinco la saltearon por jerga**; el técnico de MSP lo confirmó desde el otro lado."*

**[U]** Citas de cierre (hoja Cierre), a la pregunta "¿qué fue lo más confuso?":

- U1: *"lo de abajo, con las barritas y los números con coma, **que no es para mí**"*.
- U2: *"la parte del detalle, con **los nombres raros y los números con dos decimales: no sé qué hacer con eso**"*.
- U5 (el técnico): *"El detalle por capas lo abro un martes tranquilo, no con quince tickets encima. **Lo que esté después de la segunda pantalla, para mí no existe**."*

**[E]** El inventario textual más completo está en E1 #12 (grav. 3), E2 #8 (2), E3 #29 (2), E4 #38 (2) y E5 #6 (3). Términos exactos recogidos en pantalla:

- Detalle: `63.2 ms · BETO afinado`, `0.67 · conf 1.00`, `Sin historial previo de este remitente para este tenant.`, `SPF pass`, `la firma del BEC`, `Detectado por: "inferido por el modelo semantico"`, `ORIGEN synthetic`, `MESSAGE-ID`, `REFUERZOS POR COMBINACION DE CAPAS`, `la fusion pondera por confianza`, `Dominios homograficos`, `PII detectada: CUIT×1, MONTO×1`, `Detectado por: «[cbu_1]», «cbu», «cbu nuevo»`.
- Bandeja: `(SPF=fail, DKIM=none, DMARC=fail)`, `Apela a: simpatia y engano, compromiso y reciprocidad, distraccion`.
- Ajustes: `Se configuran por variable de entorno (AP_WEIGHT_*)`, `AP_GMAIL_ENABLE_LABELS en true`, `Pesos de las capas en la fusion`, `El punto calibrado sobre el conjunto de validacion`, `en la escala del motor`.
- Puesta en marcha: `La plataforma se interpone por API, sin tocar los registros MX`, `Ingesta incremental`, `gmail.readonly`, `arranque en frio`, `Trafico sintetico con escenarios de ataque etiquetados`.
- Equipo: `sostienen los perfiles de la capa 1 y el grafo de la capa 2`, `cada una es una relacion que el grafo observa`.
- Contexto: `entra al conjunto de referencia de la capa 3`.
- Privacidad: `marcadores semanticos`, `las tarjetas por Luhn`, `inferencia remota`.
- Barra lateral, siempre visible: `CAPA SEMANTICA / BETO afinado` (verificado hoy en `frontend/src/components/Shell.tsx:411`).
- Extensión: `Authorization: Bearer`, `URL de la API http://localhost:8000`, `Analisis efimero`.

**[U]** Sobre el pie "efímero", U1, incidencia #6 (grav. 1): *"El renglón gris del pie no se entiende y le cortó la lectura justo al final."*

### 4.2 Texto que explica el motor en lugar de explicar qué hacer — y citas a la tesis

**[E]** E1 #14 (grav. 2), E2 #7, E3 #30, E4 #37, E5 #7. Las cuatro citas al informe siguen en el código hoy:

- `frontend/src/app/mensaje/[id]/page.tsx:461-462` → *"La Seccion 3.3 del informe describe esta retroalimentacion como insumo del reentrenamiento del modelo."* — y está **encima de los botones de respuesta**, es decir, ocupa el lugar donde debería explicarse qué hace cada acción.
- `frontend/src/app/mensaje/[id]/page.tsx:502` → *"...aun asi es fraudulento. Es exactamente el limite que la Seccion 2.1.3 del informe le atribuye a SPF, DKIM y DMARC frente al BEC..."*
- `frontend/src/app/cuentas/page.tsx:370` → *"Siguen la division de la Seccion 3.5 del informe"*.
- `frontend/src/app/login/page.tsx:168-172` → bloque "Cuentas de ejemplo", con `make seed` y la contraseña `tero-demo-2026` a la vista.

**[U]** U4, en Tareas/T2: *"preguntó **a qué informe se refieren las citas**"*.

**[E]** Mismo vicio en los mensajes de éxito: los tres textos de respuesta hablan del modelo y no del usuario. Verificado hoy en `mensaje/[id]/page.tsx:126-128`: `"Reportado. El caso alimenta el reentrenamiento del modelo."`, `"Ignorado."`, `"Marcado como legitimo. El caso alimenta el reentrenamiento."` E3 #23 (grav. 2): *"habla del reentrenamiento del modelo, no de la protección. No dice si se avisó a la casilla destinataria ni cuáles son los próximos pasos."*

**[U]** U3, en Cierre: *"Yo necesito que quede escrito quién marcó qué y cuándo."* U4: *"Desconfiar: que avisé y **no quedó registrado en ningún lado**."*

### 4.3 Cifras sin unidad ni referencia

**[U]** U4, T1: *"preguntó dos veces qué eran los números sueltos de la derecha y **nunca lo entendió**"*. U5: *"interpretó los números 2 3 5 por deducción propia"*. U3: *"los numeritos sueltos de cada correo, que no dicen qué son"* (Cierre).

**[E]** Catálogo (E1 #17 grav. 2, E2 #4, E4 #40, E5 #31, E3 #48):

- Fila de la bandeja: `Limpio 31`, `Limpio 0`, `Critico 100` — el número no dice que es sobre 100. E2: *"un correo 'Limpio 31' está a 4 puntos de ser sospechoso"*. E4: *"'Limpio 31' le sugiere a alguien no técnico que algo de riesgo hay"*.
- Chips `1 2 5` / `2 3 5` al costado de cada fila: números de capa **sin leyenda a la vista**; el nombre solo vive en el atributo `title` (confirmado hoy: `frontend/src/app/page.tsx:287`, `title={NOMBRES_DE_CAPA[capa]}`), inalcanzable con teclado y en táctil.
- Panel, tabla "Casillas más atacadas": columna `4/7` **sin explicación de qué es el 7** (E1 #21, E4 #21, E5 #10, E3 #18).
- Ajustes: las tarjetas de perfil muestran `45 / 70 / 88` y `35 / 60 / 80` sin decir qué son (E2 #4).
- **Escalas incompatibles entre superficies** (E5 #51, E4 #36, E3 #19): el veredicto va en 0–100 (`Critico 82`), las capas en 0–1 (`0.67 · conf 1.00`), el panel muestra `prom 0.19`, y los refuerzos son `+18` en el panel pero `+0.18` en la extensión.
- Marca en la lista de Gmail: un punto de color y un número (`● 100`, `● 47`, `● 39`, `● 74`) **sin la palabra del nivel**; la palabra está solo en el tooltip del navegador, que *"tarda y se corta al mover el mouse"* [U, incidencias #4 y #11] y que además lleva `aria-hidden="true"` [E, E2 #29 y E4 #18].
- Porcentajes y decimales mal formateados: `0.0 %`, `85.6 ms`, `probabilidad 100%` bajo un nivel "Sospechoso", `1 reporte(s)`, `2 remitente(s)`, `Vence el 20/1, 08:03 p. m..` (doble punto, sin año). E4 #36, E2 #48.

### 4.4 Nombres de cosas que el usuario no conoce (vocabulario inconsistente)

**[E]** E1 #37 (grav. 2), E2 #37, E3 #32, E4 #32-33, E5 #19. El mismo concepto cambia de nombre entre pantallas:

- La empresa es `empresa`, `cliente` (`(la primera del cliente)` en Analizar) y `tenant` (`tenant-andina` visible en Empresa, `para este tenant` en el detalle).
- El asistente es `puesta en marcha` en el menú y `alta guiada` en el estado vacío de la bandeja.
- El token es `Token de acceso` en la extensión y `campo de credencial` en Ajustes (confirmado hoy: `frontend/src/app/ajustes/page.tsx:803`).
- El organismo fiscal es `ARCA` en los correos y `la AFIP` en la puesta en marcha.
- **"Equipo" no lista personas: lista casillas de correo. Las personas están en "Cuentas".** Las dos tienen columna "Rol" y significan cosas distintas. E1 #36: *"Quien quiere invitar a un compañero entra primero a Equipo."*
- **"crítica/o" significa dos cosas:** el nivel de riesgo más alto (`Critico 100`, rojo) y una casilla de alto valor (`critica`, ámbar, en Equipo). Y la misma idea de casilla sensible aparece como `★` en el selector de la bandeja: tres formas para dos conceptos. E4 #32: *"Alguien puede leer 'Carla Gimenez critica' como «la casilla de Carla está comprometida»."*

### 4.5 Artefactos de la tesis y del buzón sintético mezclados con el producto

**[E]** E1 #13, E2 #6, E3 #30, E4 #37, E5 #7. Todo confirmado presente hoy:

- `frontend/src/app/page.tsx:307-309` → etiqueta `ataque` / `legitimo` al pie de cada fila, con `title="Etiqueta de referencia del buzon sintetico"`, y la nota de `page.tsx:327`: *"La etiqueta al pie de cada fila (ataque / legitimo) es la verdad de referencia del buzon sintetico. Verde significa que el motor acerto."* **El "ataque" se pinta en verde al lado de una alerta roja**, porque verde ahí significa "el motor acertó" — colisión directa con el código de color del riesgo.
- Detalle: tarjeta `Escenario de prueba` con `CLAVE homografo_proveedor`, `VERDAD DE REFERENCIA phishing`, `CAPAS ESPERADAS`.
- Panel: tabla `Escenarios de prueba` (`frontend/src/app/panel/page.tsx:294-295`) y tarjetas `Latencia promedio` (`:92`) y `Capa semantica` (`:102`) en la **primera fila de indicadores**.
- Login: bloque de cuentas de demo con `make seed` y la contraseña.
- `make seed` también en el estado vacío de la bandeja (`page.tsx:208`).
- Ajustes: `chrome://extensions con el modo de desarrollador activado` (`ajustes/page.tsx:772`).

**[U]** Esto también lo vieron los usuarios: U3 *"se distrajo arriba con la cinta amarilla antes de mirar los correos"* (T1); U4 *"no entendió la palabra ataque del pie de la fila"*; U5 señaló que *"la tarjeta del escenario de prueba, con la verdad de referencia, no debería verse en producción"* (incidencia #33, grav. 2).

### 4.6 Texto que contradice al propio veredicto

**[U] + [E]**, los cinco evaluadores y dos usuarios. El recuadro de autenticación afirma *"Este correo aprueba las tres verificaciones y aun asi es fraudulento"* en **cualquier** correo que no sea limpio, incluidos los "Sospechoso" y los que el usuario acaba de declarar legítimos (hoy en `mensaje/[id]/page.tsx:502`, bajo condición `level !== "limpio"`).

- **[U]** U3, T2: *"le rompe la lógica de los tres controles en verde y volvió sobre él dos veces"*. U3, T4: *"aparece sobre un correo que él acababa de declarar legítimo, lo que lo hizo dudar de si la corrección había servido"*.
- **[U]** U3, en Cierre, a "¿qué fue lo más confuso?": *"Que al costado me ponga tres tildes verdes diciendo que está todo bien y al lado un cartel explicándome que igual es un fraude. **Si pasó, ¿por qué está mal?**"*
- **[E]** E1 #7 (3), E2 #10 (2), E3 #5 (3), E4 #12 (2), E5 #36 (2).

Otras contradicciones de contenido levantadas solo por los evaluadores:

- **[E]** E1 #20: un correo `Limpio 31 · No se detectaron indicios de fraude` muestra al lado barras rojas y lista `Suplantacion de autoridad` con puntaje `0.02`.
- **[E]** E4 #13, E3 #27, E5 #37: la hora del encabezado no coincide con la hora que citan los motivos (`04:00 a. m.` en el encabezado vs *"solo el 0.0 % de sus 21 correos anteriores llegaron alrededor de las 20 h"*), y conviven *"Es la primera vez que este remitente escribe a esta casilla"* con *"sus 24 correos anteriores"*.
- **[E]** E4 #2 / E3 #26: en la suplantación con letra cirílica, la explicación muestra **dos direcciones que se ven idénticas** (*"siempre escribe desde martin.bilbao@andina.com.ar, no desde martin.bilbao@аndina.com.ar"*) sin marcar qué letra cambia. E4: *"El usuario no tiene cómo comprobar lo que afirma el sistema y puede concluir que Tero se equivocó."*

### 4.7 Consignas genéricas y mal adaptadas al caso

- **[E]** E5 #38 (grav. 2) y E3 #28: en Sospechoso la única instrucción es `Verificar por otro canal`, sin decir cuál ni con quién. E5 señala la ironía: *"la propia puesta en marcha reconoce que una instrucción así no sirve"* — paso 5 del onboarding dice textualmente *"Una instruccion concreta funciona mejor que «verificar por otro canal»"*.
- **[E]** E4 #46 (2): la consigna no se adapta al ataque. En una suplantación del socio gerente desde Gmail, el primer paso es `No cambies ningun dato bancario. Llama al proveedor...` **aunque no hay proveedor ni cambio de datos**. En el phishing bancario se habla de "el sitio del proveedor".
- **[E]** E3 #6 (grav. 3): la empresa puede declarar en Empresa cómo verifica un cambio de datos de pago, y la pantalla promete que *"Aparece en la alerta"*, pero la alerta sigue diciendo el genérico *"al telefono que ya tenias registrado"*. El dato cargado nunca llega al texto.
- **[E]** E5 #16 (grav. 3): **no hay ninguna ayuda para el caso más grave**: "ya respondí", "ya transferí", "ya puse mi contraseña". Todos los "Qué hacer" son preventivos y no hay enlace de Ayuda en el menú.

### 4.8 Ortografía y registro

**[E]** Los cinco lo levantan (E1 #15, E2 #47, E3 #31, E4 #34-35, E5 #44), gravedad 2 en todos salvo E4 #35 que lo pone en 1. El argumento que usan es el mismo y es bueno: *"en un producto antiphishing esto es más grave, porque a los empleados se les enseña que los errores de ortografía son una señal de fraude"*.

- Faltan tildes y eñes de forma despareja: `Criticos`, `17 con alguna senal de riesgo`, `Correo o contrasena incorrectos.` (con la etiqueta "Contraseña" arriba), `Tamano`, `simpatia y engano`, `contenido oculto por politica`, `QUE HACER`, `Autenticacion`, `a las 3 de la manana`. Mientras tanto `/invitacion` sí usa `Activá tu acceso`, `contraseña`, `auditoría`.
- Registro mezclado en la misma lista: `No respondas` y `Verificalo` (voseo) junto a `Llama al proveedor`, `Confirma con la persona`, `Mira con atencion` (tuteo o voseo sin tilde) y `Verificar por otro canal`, `Reportar el mensaje` (infinitivo). `¿Cuanto queres que te avise?` pierde la tilde del voseo.
- Una tilde mal puesta: `Compartílo` (debería ser `Compartilo`), E4 #34.

---

## 5. Mapa hallazgo → archivo de `frontend/src/app/`

Correspondencia pantalla-planilla → archivo real (verificada abriendo los archivos):

| Nombre en las planillas | Archivo | Hallazgos que lo tocan |
|---|---|---|
| Bandeja | `frontend/src/app/page.tsx` (335 líneas) | Prueba #3, #6, #12. Heur.: orden solo por fecha y sin buscador (E1 #16, E2 #3, E3 #11, E4 #9, E5 #29); chips de capa sin leyenda (`:287`); etiqueta `ataque`/`legitimo` en verde (`:307-327`); recorte de motivos que deja media tercera línea (`:269`, `line-clamp-2` con padding — E1 #49, E2 #15, E3 #49, E4 #41, E5 #34); pérdida del filtro al volver (`:59`); estado vacío con `make seed` (`:208`); lector abre en "todas las casillas" |
| Detalle de alerta **y** Reportar/confirmar | `frontend/src/app/mensaje/[id]/page.tsx` (~560 líneas) | Prueba #2, #3, #4, #5, #7, #8, #10. "Que hacer" está en la **línea 243** y los botones de respuesta en la **459-470**: ~216 líneas de JSX de distancia, que es el ~1650 px de scroll medido. Cita al informe `:461`; recuadro "aun asi es fraudulento" `:502`; `Detalles tecnicos` `:515`; `Abrir original` `:430`; mensajes de éxito `:126-128` |
| Panel | `frontend/src/app/panel/page.tsx` (336 líneas) | Prueba #11. `Latencia promedio` `:92`, `Capa semantica` `:102`, `Escenarios de prueba` `:294-295`; filas de "casillas más atacadas" no clicables; sin acceso a Ajustes; sin período ni fecha de actualización |
| Ajustes y sensibilidad | `frontend/src/app/ajustes/page.tsx` (843 líneas) | Prueba #9. Perfil se aplica al tocar sin confirmar ni progreso; sliders aceptan orden imposible; "Equilibrado" queda marcado con umbrales personalizados; `Pesos de las capas en la fusion` `:644`, `AP_WEIGHT_*` `:669`, `chrome://extensions` `:772`, `campo de credencial` `:803`; sin lista ni revocación de tokens; registro de auditoría en códigos internos |
| Equipo | `frontend/src/app/equipo/page.tsx` (385 líneas) | "Equipo" lista casillas, no personas; `Quitar` sin confirmación y desvincula la cuenta en silencio; error `[object Object]` detrás del velo del diálogo |
| Cuentas | `frontend/src/app/cuentas/page.tsx` (509 líneas) | Rol `Administrador` preseleccionado al agregar cuenta; `Eliminar` sin confirmación; cita a la Sección 3.5 `:370` |
| Empresa | `frontend/src/app/empresa/page.tsx` (603 líneas) | Cuatro botones de guardar distintos; se pierden cambios sin aviso; `Guardar datos` no confirma nada; CUIT acepta cualquier cosa; sección "Avisos" configura envíos que no existen |
| Contexto | `frontend/src/app/contexto/page.tsx` (480 líneas) | `Declarar` no confirma nada y la tabla de declaradas queda al pie, debajo de ~20 sugerencias; `Editar antes` no se entiende |
| Puesta en marcha | `frontend/src/app/onboarding/page.tsx` (1605 líneas) | Cinta "Falta 1 paso" sin decir cuál, `Continuar` lleva al paso 1 con el resto bloqueado; jerga de `registros MX`, `gmail.readonly`, `arranque en frio`; la cinta se muestra también a lectores y analistas que no pueden completarla |
| Privacidad | `frontend/src/app/privacidad/page.tsx` (256 líneas) | Al entrar abre solo un original ajeno con CUIT y CBU y lo asienta en auditoría sin pedir motivo, a diferencia del flujo del detalle (grav. 3 para E1, E2, E3, E4, E5) |
| Analizar | `frontend/src/app/analizar/page.tsx` (376 líneas) | Usa la hora del análisis como hora de llegada y genera motivos falsos; casilla `(la primera del cliente)`; ejemplos llamados `BEC del gerente`, `Control negativo` |
| Login | `frontend/src/app/login/page.tsx` (192 líneas) | Bloque de cuentas de demo con contraseña `:168-172`; sin recuperación de contraseña; `contrasena` sin eñe |
| Chrome (marco común) | `frontend/src/components/Shell.tsx` | `Capa semantica / BETO afinado` fijo en la barra lateral `:411`; barra lateral de ancho fijo 248 px sin variante móvil; `Ajustes` queda cortado cuando el correo del usuario ocupa dos renglones; la cinta de puesta en marcha se muestra sin mirar el rol |
| Extensión (fuera de `app/`) | `extension/src/ui/banner.ts`, `extension/src/ui/marca.ts`, `extension/src/gmail/parser.ts` | Prueba #1, #13. Banner sin ningún botón de acción; "Qué hacer" plegado por defecto en Crítico; marca de lista sin palabra de nivel y con `aria-hidden`; parser solo ASCII (`parser.ts:23`), que es la causa del correo cirílico sin banner |

---

## 6. La evaluación heurística: volumen y severidad

Conteos calculados recorriendo la hoja "Hallazgos" de cada planilla (la hoja Resumen de cada una no está calculada). Se excluye la fila de ejemplo.

| Evaluador | Total | Grav. 4 | Grav. 3 | Grav. 2 | Grav. 1 |
|---|---|---|---|---|---|
| E1 · usabilidad | 54 | 0 | 12 | 35 | 7 |
| E2 · diseño de interfaces | 56 | 0 | 8 | 35 | 13 |
| E3 · seguridad y fraude | 52 | **1** | 13 | 32 | 6 |
| E4 · frontend y accesibilidad | 46 | **1** | 7 | 33 | 5 |
| E5 · producto para PyMEs | 51 | 0 | 13 | 34 | 4 |
| **Total** | **259** | **2** | **53** | **169** | **35** |

**Los dos hallazgos de gravedad 4 (catastrófico) de la inspección:**

- **E3 #1** — un Crítico 100/100 que pide cargar un CBU nuevo se puede marcar como legítimo con un clic, sin confirmación, con "Es legítimo" pegado a "Reportar como fraude" y con el mismo peso visual.
- **E4 #1** — en Gmail, el correo que suplanta al socio gerente con un dominio de letra cirílica **no muestra ningún banner**: ni riesgo, ni "analizando", ni error. Causa en código: `extension/src/gmail/parser.ts:23`, la regex de correo solo acepta ASCII, y `content.ts:174-179` omite la tarjeta sin avisar. Es el mismo bug que U2 vivió como *"cerró y volvió a abrirlo dos veces creyendo que no cargaba"*.

**Heurísticas más violadas** (sumando los cinco): H4 Consistencia y estándares (47), H1 Visibilidad del estado (36), H5 Prevención de errores (33), H7 Flexibilidad (27), H8 Minimalismo (27), H2 Correspondencia con el mundo real (23), H6 Reconocer antes que recordar (22), H9 Errores (19), H3 Control y libertad (18), H10 Ayuda (7).

**Pantallas más señaladas:** "Varias pantallas" (67, o sea problemas transversales), Extensión (34), Detalle de alerta (26), Bandeja (26), Ajustes (25), Equipo y cuentas (20).

### Fortalezas que las planillas sí registran

No es todo negativo, y conviene citarlo porque delimita qué **no** hay que tocar. Las hojas "Fortalezas" coinciden en:

- **El veredicto principal está bien escrito.** E1: *"la explicación principal de cada alerta da motivos concretos y consejos accionables en lenguaje llano... **Con eso entendí y expliqué la alerta de T2 sin leer la evidencia técnica**"*. Ejemplos: *"El dominio ariiba.com.ar se parece a arriba.com.ar pero no es el mismo: se diferencian en 1 caracter"*.
- La escala de cuatro niveles usa siempre color + palabra + consigna fija, en las cinco superficies.
- Las acciones de verdad destructivas (eliminar empresa, abrir original) sí tienen barrera proporcional.
- Los mensajes de bloqueo por rol explican la causa y la salida.
- Contexto y la puesta en marcha proponen los dominios ya vistos en el historial, sin obligar a tipear.

**[U]** Y coincide con lo que dijeron los usuarios en Cierre a "¿qué fue lo más claro?": los cinco nombraron **la primera línea del veredicto**. U2: *"La primera línea, con el color, el número y la frase en negrita que te dice que no contestes ni hagas lo que pide. Eso lo entiende cualquiera, y está en castellano normal."* U4: *"Cómo está escrito... listo, cerrado."* U3 y U4 además elogiaron explícitamente la pantalla de sensibilidad: *"está explicada en criollo"* / *"te explica que avisar de más molesta y avisar de menos deja pasar un fraude"*.

---

## 7. Las cinco cosas que la evidencia sostiene con más fuerza

Ordenadas por respaldo (usuarios + expertos + gravedad), sin proponer solución:

1. **La administrativa —el perfil que recibe el fraude— no puede responder desde donde lo ve.** Grav. 4, 2 de 2 en extensión, más los cinco evaluadores. El producto aconseja "Reportar el mensaje" y no ofrece el botón. Las dos resolverían reenviando el correo y por WhatsApp, y el aviso nunca llega a la empresa.
2. **Nada queda registrado después del clic.** Grav. 4, 3 de 3 en panel. La fila vuelve idéntica. U5: *"Arreglame la trazabilidad y lo pongo en los treinta clientes."* Y 4 de 5 participantes anticiparon abandono si no se puede corregir un falso positivo o no queda constancia.
3. **Todo lo que está después de la segunda pantalla no se lee.** 5 de 5. El valor está concentrado en la primera línea del veredicto; la evidencia por capa la saltearon cuatro de cinco por jerga; los botones están a ~1650 px.
4. **El consejo escrito compite con la acción real** y gana: 2–3 clics muertos por sesión, en los cinco participantes, sobre la tarea central del producto.
5. **La pantalla le habla al motor y no al usuario:** números sin escala, nombres de capa, citas a secciones del informe, verdad de referencia del buzón sintético, latencia y nombre del modelo en el lugar más visible del panel. Cinco evaluadores de cinco y, del lado de los usuarios, la pregunta de U4 por "a qué informe se refieren las citas" y el "no es para mí" de U1.
