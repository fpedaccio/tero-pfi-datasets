**Fecha: 6 de noviembre de 2026.**

> ⚠ **Propuesta sin aplicar.** Este documento es una propuesta de contenido para
> revisión. **No se modificó ninguna pantalla ni ningún otro archivo del
> repositorio.** Nada de lo que sigue está implementado: es material para que lo
> leas, lo aceptes, lo corrijas o lo descartes elemento por elemento antes de que
> se toque una línea de código.

---

# Tero — Propuesta de contenido para las tres pantallas de operación

**Entregable de revisión. No se tocó ningún archivo.**

Archivos en alcance:
- `/Users/ignaprados/Documents/GitHub/tero_codebase/frontend/src/app/page.tsx` (bandeja)
- `/Users/ignaprados/Documents/GitHub/tero_codebase/frontend/src/app/panel/page.tsx` (panel)
- `/Users/ignaprados/Documents/GitHub/tero_codebase/frontend/src/app/mensaje/[id]/page.tsx` (detalle)

Archivos que aportan texto a estas pantallas y que **no** están en alcance pero que la propuesta toca de refilón (marcado caso por caso):
- `/Users/ignaprados/Documents/GitHub/tero_codebase/frontend/src/lib/riesgo.ts` — `NIVELES` (etiqueta, descripción, consigna), `RESPALDOS`, `NOMBRES_DE_CAPA`
- `/Users/ignaprados/Documents/GitHub/tero_codebase/frontend/src/components/ui.tsx` — `InsigniaRiesgo`, `BarraCapa`, `Cifra`, `Vacio`
- `/Users/ignaprados/Documents/GitHub/tero_codebase/backend/antiphishing/engine/explain.py` — la explicación y las acciones ya están escritas en lenguaje claro y **no hace falta tocarlas**

---

## 0. Criterios transversales (antes de entrar pantalla por pantalla)

Cuatro reglas que explican casi todas las decisiones de abajo:

1. **La jerga del motor no se borra: se repliega.** Toda la traza (número de capa, puntaje, confianza, respaldo semántico, latencia, refuerzos, SPF/DKIM/DMARC, Message-ID, escenario de prueba) pasa a vivir detrás de un disclosure llamado **«Ver cómo lo revisamos»**. Está siempre a un clic, en la misma pantalla, sin cambiar de ruta. El administrador no pierde nada; la administrativa no arranca leyéndolo.
2. **La palabra «capa» desaparece de la superficie.** Sobrevive adentro del disclosure, que es donde significa algo. En la superficie, lo que el motor encontró se dice con la evidencia en castellano que `explain.py` ya genera.
3. **Primero qué hacer, después por qué.** Hoy el detalle abre con un número grande (`100/100`) y la acción recomendada está cuarta. La propuesta invierte eso: consigna → acciones → motivos → traza.
4. **Acentos.** Gran parte del copy actual está sin acentuar («politica», «senal», «Criticos», «Latencia», «tecnicos»). Todo el texto propuesto va acentuado. Lo marco una sola vez acá y no lo repito en cada fila.

Una nota de voz: el manual dice «Tero avisa, no encierra» y «el miedo no es el vendedor». Por eso el copy propuesto no dice «amenaza bloqueada» ni «ataque neutralizado»: dice qué pasó y qué conviene hacer.

---

# 1 · La bandeja (`frontend/src/app/page.tsx`)

## 1.1 Inventario del contenido actual

| # | Dónde | Texto literal hoy |
|---|---|---|
| B1 | Título | `Bandeja` |
| B2 | Bajada (con datos) | `{total} correos · {alertas} con alguna senal de riesgo` |
| B3 | Bajada (sin datos) | `Correos evaluados por el motor multicapa` |
| B4 | Botón de acción | `Actualizar` / `Actualizando...` |
| B5 | Filtros (píldoras) | `Todos` · `Solo alertas` · `Criticos` · `Riesgosos` · `Sospechosos` · `Limpios` |
| B6 | Selector de casilla | `Todas las casillas`; cada opción es el mail, con ` ★` si `is_high_value`; `aria-label="Filtrar por casilla"` |
| B7 | Aviso de visibilidad (mínimo) | `La empresa eligió visibilidad mínima: el panel muestra el veredicto y el remitente de cada correo, nunca su contenido.` |
| B8 | Aviso de visibilidad (intermedio) | `La empresa eligió visibilidad intermedia: solo las alertas muestran su asunto y su texto con los datos personales reemplazados por marcadores. Las conversaciones legítimas no exponen contenido.` |
| B9 | Coletilla de casilla propia | `Los correos de tu casilla (<mail>) se ven completos: son tuyos.` |
| B10 | Cargando empresas | `Cargando empresas...` |
| B11 | Cargando bandeja | `Evaluando correos...` |
| B12 | Vacío (título) | `No hay correos que coincidan` |
| B13 | Vacío (texto) | `Probá con otro filtro. Si la bandeja esta vacia por completo, todavia no ingreso ningun correo: conectá Gmail desde el alta guiada o generá el buzon de ejemplo con «make seed».` |
| B14 | Fila · insignia | `InsigniaRiesgo` = punto de color + `Limpio`/`Sospechoso`/`Riesgoso`/`Critico` + **cifra de riesgo** (`88`); `title` = `Sin indicios de fraude` / `Algo fuera de lo habitual` / `Probablemente fraudulento` / `Indicios graves de fraude`; sin nivel: `sin evaluar` |
| B15 | Fila · remitente | nombre visible, y al lado el mail en monoespaciada |
| B16 | Fila · adjunto | `adjunto` (title: `Tiene adjuntos`) |
| B17 | Fila · contenido tapado | `· contenido oculto por politica ·` |
| B18 | Fila · asunto | el asunto del correo |
| B19 | Fila · píldora de anonimización | `anonimizado` (title: `Los datos personales de este texto se reemplazaron por marcadores antes de mostrarlo.`) |
| B20 | Fila · tercera línea | `para {casilla}` + ` · {preview}` |
| B21 | Fila · motivo | `{explanation}` del motor, recortado a 2 líneas. Ej.: `Este mensaje tiene indicios graves de ser un fraude. No respondas ni hagas lo que pide. Motivos: 1) … 2) … 3) …` |
| B22 | Fila · fecha | `dd/mm HH:MM` |
| B23 | Fila · capas disparadas | cuadraditos con `1` `2` `3` `5`; `title` = `Conductual del remitente`, `Grafo de relaciones`, `Dominios homograficos`, `Anomalias temporales`, `Semantica de intencion` |
| B24 | Fila · verdad de referencia | `ataque` / `legitimo` + ` · acierto` / ` · discrepa` (title: `Etiqueta de referencia del buzon sintetico`) |
| B25 | Pie de lista | `La etiqueta al pie de cada fila (ataque / legitimo) es la verdad de referencia del buzon sintetico, y al lado dice si el motor acertó o discrepó.` |

## 1.2 Propuesta

| # | ANTES | DESPUÉS | Decisión y razón |
|---|---|---|---|
| B1 | `Bandeja` | `Bandeja` | **Se queda igual.** Es la palabra que usan, y coincide con el ítem del menú. |
| B2 | `43 correos · 16 con alguna senal de riesgo` | `16 correos para revisar, de 43 que entraron` | **Se reescribe.** «Señal de riesgo» es vocabulario del motor; «para revisar» dice qué se espera de la persona. El número que importa va primero. |
| B3 | `Correos evaluados por el motor multicapa` | `Todo lo que entró, con lo que conviene revisar arriba de todo` | **Se reescribe.** «Motor multicapa» es la arquitectura, no el beneficio. |
| B4 | `Actualizar` / `Actualizando...` | `Buscar correos nuevos` / `Buscando...` | **Se reescribe.** «Actualizar» no dice si recarga la pantalla o va a buscar correo. |
| B5 | `Todos` · `Solo alertas` · `Criticos` · `Riesgosos` · `Sospechosos` · `Limpios` | `Todos` · `Para revisar` · `Críticos` · `Riesgosos` · `Sospechosos` · `Limpios` | **Se reescribe sólo uno.** «Alerta» es palabra de consola; «Para revisar» es la tarea. Los cuatro niveles se quedan: son el vocabulario compartido con la insignia de cada fila, y romperlo acá obliga a aprender dos escalas. |
| B6 | `Todas las casillas` + `★` | `Todas las casillas` + `★` con `title="Casilla sensible: maneja pagos o datos de la empresa"` | **Se reescribe (sólo se agrega el título).** La estrella hoy no se explica en ningún lado. No se pierde nada. |
| B7 | `La empresa eligió visibilidad mínima: el panel muestra el veredicto y el remitente de cada correo, nunca su contenido.` | `Tu empresa eligió no mostrar el contenido de los correos acá. Vas a ver quién escribió y si es seguro, pero no el texto. La protección es la misma.` | **Se reescribe.** «Visibilidad mínima» y «veredicto» son nombres internos de la configuración. La última frase es la que evita que se lea como un panel roto. |
| B8 | `La empresa eligió visibilidad intermedia: solo las alertas muestran su asunto y su texto con los datos personales reemplazados por marcadores. Las conversaciones legítimas no exponen contenido.` | `Tu empresa eligió mostrar acá sólo el texto de los correos marcados, y con los datos sensibles tapados. Las conversaciones normales no se muestran: nadie las lee desde este panel.` | **Se reescribe.** Igual que arriba. «Marcadores» se cambia por «tapados», que es lo que la persona ve. |
| B9 | `Los correos de tu casilla (<mail>) se ven completos: son tuyos.` | `Los de tu casilla (<mail>) los ves enteros: son tuyos.` | **Se reescribe.** Misma idea, más corta. |
| B10 | `Cargando empresas...` | `Cargando...` | **Se reescribe.** Fuera del modo demo hay una sola empresa y «empresas» confunde. |
| B11 | `Evaluando correos...` | `Revisando tus correos...` | **Se reescribe.** «Evaluar» es del motor. |
| B12 | `No hay correos que coincidan` | `Nada por acá` | **Se reescribe.** «Coincidir» describe el filtro, no la situación. |
| B13 | `Probá con otro filtro. Si la bandeja esta vacia por completo, todavia no ingreso ningun correo: conectá Gmail desde el alta guiada o generá el buzon de ejemplo con «make seed».` | Con filtro puesto: `Con este filtro no quedó ningún correo. Probá con «Todos».`<br>Bandeja realmente vacía: `Todavía no entró ningún correo. Conectá tu casilla desde el alta guiada y Tero empieza a revisar lo que llegue.` | **Se reescribe y se parte en dos.** Hoy un solo texto cubre dos situaciones distintas y en las dos suena a error. **`make seed` se saca de acá**: es una instrucción de terminal, y ningún usuario de esta pantalla tiene una. Pasa a estar en `README.md` y en `docs/guion-demo.md`, donde ya figura. Lo que se pierde: el recordatorio para quien arma la demo — por eso conviene dejarlo en el `README`, no sólo en el guión. |
| B14 | Insignia con **nivel + cifra** (`Crítico 100`) | Insignia con **nivel solo** (`Crítico`), `title` igual. La cifra sigue existiendo en el detalle del correo. | **Se esconde detrás del detalle.** La cifra no cambia ninguna decisión: `Crítico 88` y `Crítico 100` llevan a lo mismo. Lo que agrega es una escala más para aprender en la fila más apurada de la pantalla. **Dónde pasa a estar:** en el bloque de veredicto del detalle (D6), intacta. **Qué se pierde:** poder ordenar mentalmente dos correos críticos entre sí de un vistazo — es una necesidad del analista, no de la administrativa, y el panel ya da «Riesgo máximo» por casilla. |
| B14b | `sin evaluar` | `sin revisar todavía` | **Se reescribe.** «Evaluar» otra vez. |
| B15 | nombre + mail en monoespaciada | **Se queda igual** | El mail literal es exactamente lo que hay que mirar en un homográfico. Es el uso correcto de la regla «lo literal va en mono». |
| B16 | `adjunto` | `con archivo adjunto` | **Se reescribe.** La palabra suelta se lee como una etiqueta de sistema. |
| B17 | `· contenido oculto por politica ·` | `· el contenido no se muestra acá ·` | **Se reescribe.** «Por política» suena a castigo; el aviso de arriba (B7/B8) ya explica de quién es la decisión. |
| B18 | asunto | **Se queda igual** | — |
| B19 | `anonimizado` (+ title) | `datos tapados` (title: `Los CBU, CUIT y montos de este texto se reemplazaron por marcadores antes de mostrarlo.`) | **Se reescribe.** «Anonimizado» es correcto y es una palabra que el producto usa con orgullo en la pantalla de Privacidad; en una fila de bandeja, a 11 px, no se entiende. El título nombra los datos concretos. |
| B20 | `para pagos@andina.com.ar · <preview>` | **Se queda igual** | Saber a qué casilla llegó es lo primero que mira un administrador. |
| B21 | `{explanation}` recortado a 2 líneas | **Se queda igual el texto** (viene del motor y ya está bien escrito). Cambia sólo la **jerarquía**: el motivo sube arriba del asunto en las filas con alerta. | **Se queda igual / se reordena.** El guión de demo lo defiende con datos: menos de un minuto entre recibir y hacer clic. Hoy el motivo es lo último que se lee en la fila. <br>*Nota:* la explicación llega como un párrafo con `Motivos: 1) … 2) …`. Partirlo en viñetas quedaría mejor pero obliga a parsear el string en el front — **lo marco en §4 como cambio que no es sólo contenido**. |
| B23 | cuadraditos `1 2 3 5` | **Se sacan de la fila.** | **Se esconde detrás del detalle.** Es traza del motor en el lugar de máxima urgencia, y el número de capa no significa nada sin la tabla de nombres. **Dónde pasa a estar:** en el detalle, dentro de «Ver cómo lo revisamos» (D11), donde cada capa aparece con nombre, puntaje, confianza y evidencia — o sea, con más información que el cuadradito. **Qué se pierde:** el barrido visual del analista por la columna derecha para ver qué capa dispara en qué correo. Es un uso real pero de una sola persona; si pesa, puede volver condicionado al rol (ver §4). |
| B24 | `ataque · acierto` / `legitimo · discrepa` | `ataque · lo detectamos` / `legítimo · falsa alarma` | **Se reescribe, y se condiciona al rol.** Es material de evaluación del PFI, no de operación: a la administrativa le dice que el sistema a veces falla, en la pantalla donde necesita confiar. **Propuesta:** mostrarlo sólo con rol analista o administrador. **Dónde pasa a estar para los demás:** en ningún lado de la bandeja; la tabla «Escenarios de prueba» del panel ya tiene el mismo contraste completo, y el detalle lo tiene por correo. **Qué se pierde:** nada para el PFI — en la demo se entra como administrador. |
| B25 | `La etiqueta al pie de cada fila (ataque / legitimo) es la verdad de referencia del buzon sintetico, y al lado dice si el motor acertó o discrepó.` | `Al pie de cada fila está la respuesta correcta del buzón de ejemplo, y si Tero coincidió con ella. Sólo aparece con datos de prueba.` | **Se reescribe** (y acompaña a B24: aparece sólo cuando aparece B24). «Verdad de referencia» y «buzón sintético» son del informe. |

---

# 2 · El panel (`frontend/src/app/panel/page.tsx`)

Esta es la pantalla que más lejos está de su usuario. Está escrita para demostrar que el motor funciona; el dueño entra una vez por semana a preguntarse **«¿estamos tranquilos y vale la pena?»**, y hoy lo primero que lee después del número de amenazas es «Latencia promedio · las cinco capas por correo».

## 2.1 Inventario del contenido actual

| # | Dónde | Texto literal hoy |
|---|---|---|
| P1 | Título | `Panel` |
| P2 | Bajada | `{tenant_name} · {scored_messages} correos evaluados sobre {history_messages} de historial` |
| P3 | Cargando | `Calculando metricas...` |
| P4 | Antetítulo | `Estado del motor` |
| P5 | Cifra 1 | valor `{alerts}` · etiqueta `Amenazas detectadas` · detalle `de {total} correos en bandeja` |
| P6 | Cifra 2 | valor `{ms} ms` · etiqueta `Latencia promedio` · detalle `las cinco capas por correo` |
| P7 | Cifra 3 | valor `{history}` · etiqueta `Historial de contexto` · detalle `alimenta las capas 1, 2 y 4` |
| P8 | Cifra 4 | valor `BETO afinado` / `TF-IDF + reg. logistica` / `lexico (sin modelo entrenado)` · etiqueta `Capa semantica` · detalle `modelo activo` |
| P9 | Antetítulo | `Como se reparte el riesgo` |
| P10 | Tarjeta | `Distribucion por nivel de riesgo`; por fila: `Limpio`/`Sospechoso`/`Riesgoso`/`Critico` + recuento + `%` + consigna (`Se puede tratar como un correo normal.` · `Leerlo con atencion antes de responder.` · `Verificar por otro canal antes de actuar.` · `No responder ni ejecutar lo que pide.`) |
| P11 | Tarjeta | `Actividad por capa`, pie `Cuantas veces cada capa aporto al menos una senal, y su puntaje promedio.`; filas `Capa 3 · Dominios homograficos` + recuento + `prom 0.42` |
| P12 | Antetítulo | `Donde y cuando pega` |
| P13 | Tarjeta | `Casillas mas atacadas`; columnas `Casilla` · `Alertas` · `Riesgo max.`; vacío `Sin datos.` |
| P14 | Tarjeta | `Volumen por dia`, pie `Barras celestes: correos recibidos. Barras naranjas: los que generaron alerta.`; tooltips `{n} correos` / `{n} alertas` |
| P15 | Antetítulo | `Lo que nunca salio de la empresa` |
| P16 | Tarjeta | `Informacion personal enmascarada`, pie `Estos datos se reemplazaron por marcadores antes de cualquier inferencia. Ninguno abandono el perimetro del cliente.`; chips `CBU 12`, `CUIT 7`, … |
| P17 | Antetítulo | `Contraste con la referencia` |
| P18 | Tarjeta | `Escenarios de prueba`, pie `Solo aparece con el buzon sintetico: contrasta el veredicto del motor contra la verdad de referencia de cada escenario.`; columnas `Escenario` · `Referencia` · `Riesgo` · `Nivel` · `Acierto`; valores `coincide` / `discrepa` |

## 2.2 Propuesta

El cambio estructural: **de cinco secciones planas a tres secciones más un pliegue**.

```
1. Cómo venimos            (lo que mira el dueño)
2. Quién lo recibe         (lo que mira el administrador)
3. Lo que nunca salió de tu empresa   (el argumento de venta, se queda)
   ─ Ver cómo lo revisamos ▸          (plegado: actividad por capa + estado del motor)
   ─ Escenarios de prueba  ▸          (plegado: sólo con datos de ejemplo)
```

| # | ANTES | DESPUÉS | Decisión y razón |
|---|---|---|---|
| P1 | `Panel` | `Panel` | **Se queda igual.** Coincide con el menú. |
| P2 | `Distribuidora Andina · 43 correos evaluados sobre 2.000 de historial` | `Distribuidora Andina · Tero revisó 43 correos esta semana` | **Se reescribe.** El «historial» no es un logro para el dueño: es insumo del motor. Pasa a P7. |
| P3 | `Calculando metricas...` | `Armando el resumen...` | **Se reescribe.** |
| P4 | `Estado del motor` | `Cómo venimos` | **Se reescribe.** El estado del motor es una preocupación de quien lo construyó. |
| P5 | `43` · `Amenazas detectadas` · `de 16 correos en bandeja` | `16` · `Correos frenados a tiempo` · `sobre 43 que entraron` | **Se reescribe.** «Amenaza detectada» es categoría; «frenado a tiempo» es el resultado que justifica el gasto. (Si suena a que Tero bloquea —y el manual dice que Tero avisa, no encierra—, la alternativa es `Correos que te avisamos`.) |
| P6 | `312 ms` · `Latencia promedio` · `las cinco capas por correo` | `menos de 1 segundo` · `Lo que tarda en revisar un correo` · `no vas a notarlo` | **Se reescribe y se repliega.** Baja al bloque «Ver cómo lo revisamos»; arriba no queda. **Dónde pasa a estar:** dentro del pliegue, con el número exacto en milisegundos para el administrador. **Qué se pierde:** nada — el dato fino sigue entero un clic más abajo. |
| P7 | `2.000` · `Historial de contexto` · `alimenta las capas 1, 2 y 4` | `2.000` · `Correos que Tero ya conoce` · `le sirven para saber qué es normal en tu empresa` | **Se reescribe y sube a reemplazar a P6 en la grilla de arriba.** Es un dato que al dueño sí le habla: explica por qué el sistema mejora con el tiempo. Los números de capa se van. |
| P8 | `BETO afinado` · `Capa semántica` · `modelo activo` | Fuera de la grilla principal. Dentro del pliegue: `Modelo de lectura del texto` · `BETO afinado (entrenado en español)` | **Se esconde detrás de «Ver cómo lo revisamos».** Es el ejemplo más puro de dato para los autores del PFI. **Dónde pasa a estar:** en el pliegue, con el nombre del respaldo completo (sigue siendo visible de un clic durante la demo, y `RESPALDOS` no cambia). **Qué se pierde:** la verificación de un vistazo de si el checkpoint está cargado — el `guion-demo.md` ya resuelve eso con `curl /api/health` antes de empezar. |
| P9 | `Como se reparte el riesgo` | *(se saca el antetítulo; la tarjeta pasa a la sección «Cómo venimos»)* | **Se saca el rótulo, se queda la tarjeta.** Es un título de sección para una sola tarjeta útil. |
| P10 | `Distribucion por nivel de riesgo` | `En qué quedó cada correo` | **Se reescribe el título.** Las filas (etiqueta + recuento + % + consigna) **se quedan igual**: son el mejor contenido del panel hoy — cada nivel trae escrita la acción. |
| P11 | `Actividad por capa` + pie `Cuantas veces cada capa aporto al menos una senal, y su puntaje promedio.` | Dentro del pliegue, sin cambios de contenido salvo el pie: `Cuántas veces intervino cada capa del motor y con qué puntaje promedio. Sirve para ver si alguna capa está muda o está gritando de más.` | **Se esconde detrás de «Ver cómo lo revisamos».** Es la tarjeta más técnica del panel y hoy está a la misma altura que la distribución de riesgo. **Dónde pasa a estar:** primera tarjeta del pliegue, intacta. **Qué se pierde:** nada; gana contexto, porque el pie nuevo dice para qué sirve mirarla. |
| P12 | `Donde y cuando pega` | `Quién lo recibe` | **Se reescribe.** «Pega» es lenguaje de incidente; además la sección ya no es sólo «dónde». |
| P13 | `Casillas mas atacadas` / `Casilla` · `Alertas` · `Riesgo max.` | `Las casillas que más reciben` / `Casilla` · `Marcados` · `El peor caso` | **Se reescribe.** «Casillas más atacadas» alarma sin información: casi siempre es la de pagos, y es esperable. «Riesgo máx.» abreviado es jerga; «el peor caso» se entiende. |
| P14 | `Volumen por dia` + pie `Barras celestes: correos recibidos. Barras naranjas: los que generaron alerta.` | `Día por día` + pie `En celeste, todo lo que entró. En naranja, lo que te avisamos.` | **Se reescribe.** |
| P15 | `Lo que nunca salio de la empresa` | `Lo que nunca salió de tu empresa` | **Se queda (con el voseo correcto).** Es el mejor antetítulo del producto: dice la garantía en seis palabras. |
| P16 | `Informacion personal enmascarada` + pie `Estos datos se reemplazaron por marcadores antes de cualquier inferencia. Ninguno abandono el perimetro del cliente.` | `Datos sensibles que tapamos antes de analizar` + pie `Cada CBU, CUIT y monto se reemplazó por una marca antes de que ningún modelo leyera el correo. Los valores reales no salieron de tus servidores.` | **Se reescribe.** «Inferencia» y «perímetro del cliente» son de arquitectura. El texto nuevo nombra los datos concretos, que es lo que vuelve creíble la promesa. |
| P17 | `Contraste con la referencia` | `Cómo le fue con los casos de prueba` | **Se reescribe y se repliega** (sección plegada, cerrada por defecto). |
| P18 | `Escenarios de prueba` + pie `Solo aparece con el buzon sintetico: contrasta el veredicto del motor contra la verdad de referencia de cada escenario.` / columnas `Escenario` · `Referencia` · `Riesgo` · `Nivel` · `Acierto` / `coincide`, `discrepa` | Título `Escenarios de prueba` + pie `Aparece sólo con el buzón de ejemplo. Compara lo que decidió Tero contra la respuesta correcta de cada caso armado a propósito.` / columnas `Caso` · `Respuesta correcta` · `Riesgo` · `Nivel` · `¿Coincidió?` / `sí` , `no` | **Se reescribe y se esconde detrás del pliegue.** **Dónde pasa a estar:** sección plegable al pie del panel, abierta con un clic durante la demo. **Qué se pierde:** nada en la demo; se gana que un cliente real no vea una tabla de escenarios inventados en su panel. |

---

# 3 · El detalle del correo (`frontend/src/app/mensaje/[id]/page.tsx`)

Es la pantalla donde se decide si se paga o no, y la que más mezcla los tres usuarios. Hoy el orden de lectura es: número grande `100/100` → explicación → qué hacer → **Evidencia por capa** → contenido → tu respuesta; y la columna derecha abre con SPF/DKIM/DMARC.

La propuesta no saca nada: **reordena y pliega**.

```
   [ Crítico · No respondas ni hagas lo que pide ]     ← consigna como titular
   Qué hacer ahora: ▸ … ▸ …                            ← sube al primer lugar
   Por qué lo marcamos: · … · …                        ← la evidencia en castellano, sin capas
   ───────────────────────────────────────
   Ver cómo lo revisamos ▸                             ← PLIEGUE (cerrado por defecto)
      puntaje 100/100 · 312 ms · BETO afinado
      Las cinco capas con puntaje, confianza y evidencia
      Refuerzos por combinación de capas
      Autenticación del correo (SPF / DKIM / DMARC)
      Detalles técnicos (Message-ID, hilo, cliente de correo…)
      Escenario de prueba
   ───────────────────────────────────────
   El correo                                           ← contenido
   ¿Nos equivocamos?                                   ← feedback
```

## 3.1 Inventario del contenido actual

| # | Dónde | Texto literal hoy |
|---|---|---|
| D1 | Título | el asunto, o `(sin asunto)`, o `Correo con contenido oculto` |
| D2 | Bajada | `Nombre <mail@dominio> · viernes, 6 de noviembre, 11:03` |
| D3 | Acciones | `Reevaluar` (sólo analista) · `Volver` |
| D4 | Cargando / error | `Cargando mensaje...` · `← Volver a la bandeja` |
| D5 | Bloque de veredicto | insignia de nivel + cifra grande `100` + `/100` |
| D6 | Bloque de veredicto · pie derecho | `312.4 ms · BETO afinado` |
| D7 | Explicación | `{explanation}` del motor |
| D8 | Acciones recomendadas | antetítulo `Que hacer` + lista con `▸` |
| D9 | Tarjeta de capas · título | `Evidencia por capa` |
| D10 | Tarjeta de capas · pie | `El ancho de cada barra es el puntaje y su intensidad es la confianza. Una capa sin datos aparece vacia con su motivo: no es lo mismo "no hay riesgo" que "no tengo con que juzgarlo", y la fusion pondera por confianza justamente por eso.` |
| D11 | `BarraCapa` (×5) | `Capa 3 · Dominios homograficos` + `0.99 · conf 1.00` o `sin datos` + nota de la capa + viñetas con la evidencia + `Sin observaciones: esta dimension se ve normal.` |
| D12 | Refuerzos · título | `Refuerzos por combinacion de capas` |
| D13 | Refuerzos · texto | `Hay combinaciones que valen mas que la suma de sus partes: un primer contacto es inocuo y un cambio de CBU es rutinario, pero los dos juntos son la firma del BEC.` |
| D14 | Refuerzos · ítems | `+22` + evidencia + `(capas 3 y 5)` |
| D15 | Tarjeta de contenido · título | `Contenido` |
| D16 | Tarjeta de contenido · pie (4 variantes) | `La politica de visibilidad de la empresa decide cuanto contenido muestra el panel. El veredicto y el remitente se ven siempre.` / `Texto con los datos personales reemplazados por marcadores. Es el mismo que ve el clasificador.` / `Este es el unico texto que la plataforma enviaria a una inferencia remota.` / `Texto original. Nunca sale del perimetro del cliente.` |
| D17 | Aviso tras break-glass | `Abriste el contenido original de este correo. La apertura quedó asentada en el registro de auditoría con tu correo y el motivo que declaraste.` |
| D18 | Vacío por política | `Contenido oculto por politica` + `La empresa configuró que el panel no muestre el texto de este correo. La evidencia de cada capa, el remitente, la casilla y la fecha siguen a la vista: lo que la politica regula es el contenido, no la proteccion.` |
| D19 | Pestañas de texto | `Original` · `Anonimizado` |
| D20 | Recuento de PII | `PII detectada: CBU×1, CUIT×2, MONTO×1` |
| D21 | Break-glass · texto | `Como administrador podés abrir el contenido original de este correo. **La apertura queda registrada en la auditoría** con tu dirección de correo y el motivo que declares. No hay desbloqueo permanente: cada vez que lo abrís, se vuelve a asentar.` |
| D22 | Break-glass · campo | etiqueta `Motivo de la apertura`; placeholder `Reporte de la empleada: pide verificar si el pedido de cambio de CBU es real.`; ayuda `Opcional, pero queda asentado junto a tu correo. Un motivo escrito es lo que despues permite distinguir una revision legitima de una curiosidad.`; botones `Confirmar y abrir` / `Abriendo...` / `Cancelar` / `Abrir original` |
| D23 | Adjuntos | antetítulo `Adjuntos` + `factura.xlsm` + `84 kB · application/vnd.ms-excel.sheet.macroEnabled.12` |
| D24 | Feedback · título y texto | `Tu respuesta` + `La Seccion 3.3 del informe describe esta retroalimentacion como insumo del reentrenamiento del modelo.` |
| D25 | Feedback · botones | `Reportar como fraude` · `Es legitimo` · `Ignorar` |
| D26 | Feedback · respuestas | `Reportado. El caso alimenta el reentrenamiento del modelo.` / `Marcado como legitimo. El caso alimenta el reentrenamiento.` / `Ignorado.` / `Registrado.` / `No se pudo registrar` |
| D27 | Feedback · sin permiso | `Este correo llegó a otra casilla. Con rol lector podés reportar los correos de tu propia casilla; para responder sobre los de terceros hace falta rol analista.` |
| D28 | Lateral · autenticación | `Autenticacion del correo` + `SPF` / `DKIM` / `DMARC` con valores `pass`, `fail`, `none`, `softfail`… |
| D29 | Lateral · nota de los tres en verde | `Este correo **aprueba las tres verificaciones** y aun asi es fraudulento. Es exactamente el limite que la Seccion 2.1.3 del informe le atribuye a SPF, DKIM y DMARC frente al BEC: el mensaje sale de una cuenta real, y el engano no esta en el sobre sino en el contenido y en el contexto.` |
| D30 | Lateral · detalles técnicos | `Detalles tecnicos`: `Casilla` · `Responder a` · `Origen` · `Hilo` · `Cliente de correo` · `Message-ID` |
| D31 | Lateral · escenario | `Escenario de prueba`: `Clave` · `Verdad de referencia` · `Capas esperadas` + `→ activadas: 2, 3, 5` + `cobertura completa` / `faltan 1` |

## 3.2 Propuesta

| # | ANTES | DESPUÉS | Decisión y razón |
|---|---|---|---|
| D1 | asunto / `Correo con contenido oculto` | asunto / `Correo sin contenido visible` | **Se reescribe sólo la variante tapada.** |
| D2 | `Nombre <mail> · viernes, 6 de noviembre, 11:03` | `Nombre <mail> · viernes 6 de noviembre, 11:03 · llegó a pagos@andina.com.ar` | **Se reescribe (se le agrega la casilla).** Hoy la casilla está enterrada en «Detalles técnicos» y es lo primero que necesita el administrador. **Dónde pasa a estar:** sigue además en los detalles técnicos; no se saca de ahí. |
| D3 | `Reevaluar` | `Volver a revisar` | **Se reescribe.** |
| D4 | `Cargando mensaje...` | `Abriendo el correo...` | **Se reescribe.** |
| D5 | insignia + `100/100` como cifra gigante | Titular del bloque = la **consigna** del nivel, en grande:<br>`No respondas ni hagas lo que pide` (crítico)<br>`Verificalo por otro canal antes de actuar` (riesgoso)<br>`Leelo con atención antes de responder` (sospechoso)<br>`Se puede tratar como un correo normal` (limpio)<br>con la insignia (`Crítico`) arriba, y la cifra `100/100` chica al costado. | **Se reescribe la jerarquía, no el texto.** Los cuatro textos ya existen en `NIVELES[].consigna` (`lib/riesgo.ts`) y hoy sólo se usan en el panel. Acá es donde hacen falta: el número grande no le dice a nadie si puede pagar la factura. **Qué se pierde:** el gesto de marca de la cifra gigante — la propuesta lo conserva reducido, o lo traslada al pliegue si querés recuperarlo del todo. **Nota:** las consignas actuales están en infinitivo (`Verificar por otro canal antes de actuar.`); como titular conviene pasarlas a voseo, lo que implica editar `lib/riesgo.ts`, fuera de las tres pantallas. |
| D6 | `312.4 ms · BETO afinado` | Se saca del bloque de veredicto. Dentro del pliegue: `Puntaje 100/100 · revisado en 312 ms · modelo BETO afinado` | **Se esconde detrás de «Ver cómo lo revisamos».** Milisegundos y nombre del modelo en el bloque que decide un pago es ruido puro. **Qué se pierde:** nada; el dato queda completo un clic abajo. |
| D7 | `{explanation}` | **Se queda igual.** Sólo cambia de lugar: va debajo de las acciones, con el antetítulo `Por qué lo marcamos`. | **Se queda igual.** `explain.py` ya respeta las reglas que pide el manual: sin jerga, máximo tres motivos, acciones específicas. No hay nada que reescribir. |
| D8 | `Que hacer` + lista | `Qué hacer ahora` + lista, **movido arriba de la explicación** | **Se reescribe (mínimo) y se reordena.** Para la administrativa esto es el producto entero. |
| D9 | `Evidencia por capa` | El disclosure se llama **`Ver cómo lo revisamos`**; adentro, la tarjeta se titula `Lo que miró cada capa` | **Se reescribe y se esconde.** «Evidencia por capa» presupone que el lector sabe que hay capas. **Dónde pasa a estar:** primer bloque del pliegue, con todo su contenido intacto. |
| D10 | `El ancho de cada barra es el puntaje y su intensidad es la confianza. Una capa sin datos aparece vacia con su motivo: no es lo mismo "no hay riesgo" que "no tengo con que juzgarlo", y la fusion pondera por confianza justamente por eso.` | `El ancho de la barra es el puntaje; la intensidad, cuánta confianza tiene esa capa en lo que dice. Una capa sin datos aparece vacía y explica por qué: «no hay riesgo» y «no tengo con qué juzgarlo» no son lo mismo, y por eso una capa que no sabe no vota.` | **Se reescribe (liviano) y se queda adentro del pliegue.** El argumento es bueno y es el corazón del PFI; sólo se saca la palabra «fusión», que no se usa en ningún otro lado de la interfaz. |
| D11 | `Capa 3 · Dominios homograficos` + `0.99 · conf 1.00` / `sin datos` | **Se queda igual**, dentro del pliegue. (Si se quiere una mejora chica: `0.99 · confianza 1.00`, porque `conf` abreviado no se lee.) | **Se queda igual.** Es exactamente la traza del motor que el administrador tiene que poder ver, y en el lugar correcto: adentro del pliegue. |
| D12–D14 | `Refuerzos por combinacion de capas` + párrafo BEC + `+22 … (capas 3 y 5)` | Título: `Combinaciones que pesan más que sus partes`. Texto: `Un primer contacto es inocuo. Un cambio de CBU es rutinario en cualquier PyME. Los dos juntos, en el mismo correo, son la firma del fraude al proveedor.` Ítems: igual, `+22 … (capas 3 y 5)`. | **Se reescribe y se queda adentro del pliegue.** «BEC» es una sigla de la industria que ni el dueño ni la administrativa conocen; el guión de demo la explica hablando, la pantalla no. Lo demás se queda: es el bloque que el guión defiende como la decisión de diseño más importante. |
| D15 | `Contenido` | `El correo` | **Se reescribe.** |
| D16 | las cuatro variantes de pie | `El texto de este correo no se muestra acá. Lo decidió tu empresa; el aviso y el remitente se ven siempre.` / `Texto con los datos sensibles tapados. Es el mismo que leyó el modelo.` / `Este es el único texto que saldría de tu empresa si alguna vez se consultara un modelo externo.` / `El correo tal como llegó. Nunca sale de tus servidores.` | **Se reescribe.** Se van «política de visibilidad», «clasificador», «inferencia remota» y «perímetro del cliente». La idea de cada una se conserva completa. |
| D17 | aviso tras break-glass | **Se queda igual.** | Está bien escrito, en voseo, y dice exactamente la consecuencia. |
| D18 | `Contenido oculto por politica` + descripción | `Este correo no se muestra acá` + `Tu empresa decidió que el panel no muestre el texto de los correos. Lo que sí seguís viendo: quién escribió, a qué casilla llegó, cuándo, y todo lo que Tero encontró. Lo que se regula es el contenido, no la protección.` | **Se reescribe.** La última frase es la que evita que se lea como una falla y se conserva tal cual. |
| D19 | `Original` · `Anonimizado` | `Como llegó` · `Como lo vio el modelo` | **Se reescribe.** Dice qué se está mirando en vez de nombrar el proceso. |
| D20 | `PII detectada: CBU×1, CUIT×2` | `Datos tapados: 1 CBU, 2 CUIT, 1 monto` | **Se reescribe.** «PII» es la sigla más técnica de toda la interfaz y aparece sin explicación. |
| D21–D22 | break-glass completo | **Se queda igual.** | Es el mejor texto del producto: dice el poder, la consecuencia y que no hay desbloqueo permanente. No lo toquemos. |
| D23 | `Adjuntos` + `84 kB · application/vnd.ms-excel.sheet.macroEnabled.12` | `Archivos adjuntos` + `84 kB · planilla de Excel con macros` para los tipos conocidos, con el `content-type` crudo en el `title`. | **Se reescribe.** El MIME type es ilegible, y justo en el caso que importa (`.xlsm` con macros) es donde más haría falta que se entienda. **Dónde pasa a estar el dato crudo:** en el `title` del elemento, y siempre en «Detalles técnicos» si se decide agregarlo ahí. **Ojo:** traducir el MIME a castellano necesita una tabla nueva de pares → lo marco en §4 como «contenido nuevo, pero requiere un mapa». |
| D24 | `Tu respuesta` + `La Seccion 3.3 del informe describe esta retroalimentacion como insumo del reentrenamiento del modelo.` | `¿Nos equivocamos?` + `Decinos qué era en realidad. Cada corrección hace que Tero se equivoque menos la próxima.` | **Se reescribe.** Es la cita más visible del informe académico dentro de una pantalla de operación, y además no le pide nada al usuario. **Qué se pierde:** la referencia a la Sección 3.3, que ya está documentada en `docs/arquitectura.md` y `docs/como-funciona.md`. |
| D25 | `Reportar como fraude` · `Es legitimo` · `Ignorar` | `Es un fraude` · `Es legítimo, lo conozco` · `Después veo` | **Se reescribe.** «Reportar» obliga a preguntarse a quién se reporta. El segundo botón explica por qué la persona lo sabe. |
| D26 | `Reportado. El caso alimenta el reentrenamiento del modelo.` etc. | `Gracias. Lo tomamos en cuenta para la próxima.` / `Anotado: este contacto es conocido.` / `Listo, lo dejamos para después.` / `Anotado.` / `No se pudo guardar. Probá de nuevo.` | **Se reescribe.** «Alimenta el reentrenamiento del modelo» es cómo funciona, no qué ganó la persona. |
| D27 | `Este correo llegó a otra casilla. Con rol lector podés reportar los correos de tu propia casilla; para responder sobre los de terceros hace falta rol analista.` | `Este correo llegó a otra casilla, así que no podés responder por él. Podés reportar los que llegan a la tuya; para el resto, pedile a un administrador que te dé permiso de analista.` | **Se reescribe.** Agrega la salida (a quién pedirle), que hoy falta. |
| D28 | `Autenticacion del correo` + SPF/DKIM/DMARC | Dentro del pliegue, con el título `Verificaciones del correo (SPF, DKIM, DMARC)` y una línea de contexto: `Son los tres controles estándar que dicen si el correo salió de donde dice salir. Pasarlos no garantiza que sea legítimo.` Los valores (`pass`/`fail`/`none`) se quedan literales. | **Se esconde detrás de «Ver cómo lo revisamos».** Para la administrativa son tres siglas sin significado; hoy encabezan la columna derecha. **Dónde pasa a estar:** dentro del pliegue, intacto. **⚠ Impacto en la demo:** el tramo 2 del `guion-demo.md` abre justamente por este bloque («Primero la columna derecha, el bloque de autenticación»). Con esta propuesta hay que abrir el pliegue primero — **el guión necesita una línea de actualización**, y si preferís que la demo no cambie, la alternativa es dejar este bloque visible sólo para rol analista/administrador. |
| D29 | la nota de «los tres en verde» con `Seccion 2.1.3 del informe` | `Este correo **pasa las tres verificaciones** y aun así es un fraude. No es una contradicción: salió de una cuenta real, así que el sobre está en regla. El engaño está en lo que el correo dice y en quién dice ser.` | **Se reescribe y se queda adentro del pliegue, junto a D28.** Es el argumento central del PFI y hay que conservarlo entero; lo único que se va es la cita al informe. **Qué se pierde:** la referencia «Sección 2.1.3», que vive en `docs/como-funciona.md` y en el guión de demo, que es donde el jurado la escucha. |
| D30 | `Detalles tecnicos`: `Casilla`, `Responder a`, `Origen`, `Hilo`, `Cliente de correo`, `Message-ID` | Dentro del pliegue, con el título `El correo por dentro`, y dos rótulos reescritos: `Responder a` → `Si respondés, va a` (es la trampa concreta del `SENDER_REPLY_TO_NOVEL`), `Origen` → `De dónde lo tomamos`. `Casilla`, `Hilo`, `Cliente de correo` y `Message-ID` **se quedan igual**. | **Se esconde detrás del pliegue, con dos rótulos reescritos.** `Message-ID` se queda con ese nombre: es un hecho literal del correo y renombrarlo lo vuelve imposible de buscar. **Dónde pasa a estar:** adentro del pliegue, entero. `Casilla` además sube a la bajada del encabezado (D2). |
| D31 | `Escenario de prueba`: `Clave`, `Verdad de referencia`, `Capas esperadas`, `cobertura completa` / `faltan 1` | Dentro del pliegue, al final: título `Caso de prueba`, `Clave`, `Respuesta correcta`, `Capas que deberían dispararse` + `→ se dispararon: 2, 3, 5` + `las cubrió todas` / `faltó la 1` | **Se reescribe y se esconde detrás del pliegue.** Es material de evaluación, no de operación. **Dónde pasa a estar:** última tarjeta del pliegue. **Qué se pierde:** nada en la demo; el presentador abre el pliegue una vez y queda todo a la vista. |

---

# 4 · Lo que tocaría lógica o reglas de negocio — **NO va sin tu visto bueno**

Ninguna de las propuestas de arriba cambia un umbral, un peso, una señal ni una decisión del motor. Pero estas seis **no son sólo contenido** y las dejo marcadas:

| # | Qué | Por qué no es sólo contenido |
|---|---|---|
| L1 | **B24/B25 — mostrar `ground_truth` sólo a analista/administrador** | Es una regla de visibilidad nueva. Usa el `puede()` que ya existe en `SesionProvider`, pero decide quién ve qué. Decisión tuya. |
| L2 | **B23 — devolver los cuadraditos de capa condicionados al rol** (alternativa a sacarlos) | Mismo caso que L1. |
| L3 | **D28/D29 — dejar la autenticación visible sólo para rol analista/administrador** (alternativa a replegarla) | Mismo caso que L1, y además altera el guión de demo. |
| L4 | **B21 — partir `Motivos: 1) … 2) …` en viñetas** | Obliga a parsear el string de `explanation` en el front, o a que el backend devuelva la lista de motivos aparte. Lo segundo es un cambio de contrato de API. |
| L5 | **D23 — traducir el `content_type` a castellano** | Necesita un mapa MIME → nombre legible que hoy no existe. Es contenido nuevo, pero vive en código. |
| L6 | **D5 — pasar las consignas de `lib/riesgo.ts` a voseo** | Es sólo copy, pero el archivo está fuera de las tres pantallas y esas cadenas también las usa el panel (P10). Un cambio ahí se ve en dos pantallas a la vez. |

Y dos cosas que **expresamente no propongo tocar**: los umbrales de nivel (35 / 60 / 80), y el texto que genera `explain.py` — está mejor escrito que casi todo lo que lo rodea.

---

# 5 · Resumen: todo lo que se repliega, y a dónde va

Nada se tira. Esta es la tabla de mudanza completa:

| Se va de… | Qué | Pasa a estar en… |
|---|---|---|
| Fila de la bandeja | cifra de riesgo en la insignia (`100`) | bloque de veredicto del detalle |
| Fila de la bandeja | cuadraditos de capas (`1 2 3 5`) | detalle → «Ver cómo lo revisamos» → Lo que miró cada capa |
| Fila de la bandeja | `ataque · acierto` | se queda, sólo para analista/administrador (L1) |
| Vacío de la bandeja | `make seed` | `README.md` y `docs/guion-demo.md` |
| Panel, grilla principal | `Latencia promedio` | panel → «Ver cómo lo revisamos» |
| Panel, grilla principal | `Capa semántica` / `BETO afinado` | panel → «Ver cómo lo revisamos» |
| Panel, cuerpo | `Actividad por capa` | panel → «Ver cómo lo revisamos» |
| Panel, cuerpo | `Escenarios de prueba` | panel → sección plegable al pie |
| Detalle, bloque de veredicto | `312 ms · BETO afinado` | detalle → pliegue |
| Detalle, cuerpo principal | las cinco capas con puntaje y confianza | detalle → pliegue (primera tarjeta) |
| Detalle, cuerpo principal | refuerzos por combinación | detalle → pliegue |
| Detalle, columna derecha | SPF / DKIM / DMARC + la nota de «los tres en verde» | detalle → pliegue ⚠ afecta el guión de demo |
| Detalle, columna derecha | Message-ID, hilo, cliente de correo, origen | detalle → pliegue («El correo por dentro») |
| Detalle, columna derecha | Escenario de prueba | detalle → pliegue (última tarjeta) |
| Varios | citas al informe (Secciones 2.1.3, 3.3) | `docs/como-funciona.md`, `docs/arquitectura.md` y `docs/guion-demo.md`, donde ya están |

---

# 6 · Lo que ya está bien y no hay que tocar

Para que no se pierda entre tanta corrección:

- **`explain.py`** — la explicación y las acciones sugeridas son el mejor texto del producto. «Llamá al proveedor al teléfono que ya tenías registrado, nunca al que figura en este correo» es exactamente lo que necesita la administrativa.
- **Las consignas de `NIVELES`** — ya existen, ya están bien pensadas, y hoy están desaprovechadas (sólo se ven en el panel). La propuesta las promueve, no las cambia.
- **El break-glass (D21/D22)** — texto, voseo y encuadre impecables.
- **El antetítulo `Lo que nunca salió de tu empresa`** — es el mejor argumento de venta del panel.
- **El aviso de visibilidad arriba de la lista (B7/B8)** — la decisión de decirlo en vez de dejar huecos es correcta; sólo cambia el vocabulario.
- **La regla de no pintar con la escala de riesgo lo que no es riesgo** (pestañas, recuentos, aciertos) — está aplicada con rigor en las tres pantallas y los comentarios del código la defienden bien. La propuesta no la toca.

**Riesgo principal de la propuesta:** el tramo 2 del `docs/guion-demo.md` abre por el bloque de autenticación de la columna derecha. Si se aplica el repliegue, el guión necesita una línea nueva («abrir *Ver cómo lo revisamos*») o hay que optar por la variante condicionada al rol (L3). Conviene decidir eso antes de aplicar nada.
