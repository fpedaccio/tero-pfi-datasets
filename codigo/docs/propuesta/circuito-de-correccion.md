# Circuito de corrección en Tero — informe de diseño y factibilidad

**Fecha: 6 de noviembre de 2026.**

> ⚠️ **Esto es una propuesta sin aplicar.** No describe el estado deseado del
> código ni algo que esté construido: describe lo que **hay hoy** (marcado
> `[CÓDIGO]`), lo que **propongo construir** (marcado `[PROPUESTA]`) y lo que
> viene de **documentación externa** (marcado `[FUENTE]`, siempre con URL).
> Ningún archivo de código fue modificado al escribir este informe. Antes de
> construir, revalidá las citas de línea: el repositorio se estaba editando en
> paralelo mientras se redactaba esto, y tres citas ya se habían corrido entre
> la lectura y la escritura de este documento.
>
> La única excepción al estado "sin aplicar" es la §2.5: **el agujero de
> seguridad que describe no es hipotético, está abierto en el código actual.**

---

## 0. Corrección importante a la premisa del pedido

El pedido original decía que el circuito de corrección "hoy no existe".
**Eso no es exacto, y la diferencia cambia el plan de trabajo.** [CÓDIGO]

El circuito existe de punta a punta en el backend y en el panel, y además tiene
efecto real sobre el motor. Lo que **no** existe es (a) el acceso desde Gmail,
(b) una vista de administración de los reportes, y (c) cualquier control de
seguridad sobre quién puede blanquear a un remitente — que es justamente el
riesgo que el pedido intuye, y que hoy está **abierto en producción**, no
pendiente de diseño.

Reformulado: no hay que construir el circuito. Hay que **exponerlo donde se usa
y cerrarle el agujero de seguridad que ya tiene**.

---

## 1. Qué hay hoy (verificado leyendo el código)

### 1.1 Backend — el circuito está completo y además "aprende"

| Pieza | Archivo | Estado |
|---|---|---|
| Modelo de datos | `backend/antiphishing/models_db.py:220` — clase `Feedback` | **Existe**: `tenant_id`, `message_pk`, `action` (`reportar`\|`ignorar`\|`legitimo`), `actor`, `comment`, `created_at`, índice por tenant+fecha |
| Endpoint | `backend/antiphishing/api/routes_inbox.py:330` — `POST /api/messages/{id}/feedback` | **Existe** |
| Efecto sobre el motor | `backend/antiphishing/retroalimentacion.py` | **Existe** |
| Consumo en el motor | `backend/antiphishing/engine/layer2_graph.py:198-240` | **Existe** |
| Agregación por empresa | `backend/antiphishing/tenancy.py:215` — `sender_feedback()` | **Existe** |
| Auditoría | `models_db.py:241` `AuditLog` + `routes_inbox.py:373` | **Existe**: cada feedback escribe `feedback:<acción>` |
| Corpus de reentrenamiento | `retroalimentacion.py:exportar_corpus` + `cli.py:308` `exportar-feedback` | **Existe**: JSONL con texto anonimizado |
| Reincidencia de criterio | `backend/antiphishing/higiene.py:100` | **Existe**: detecta quién confirmó como legítimo a un remitente que después fue reportado |
| Métrica de valor | `backend/antiphishing/reporte_valor.py:111` | **Existe**: cuenta reportes y confirmaciones |

Cómo funciona el efecto, textual del código [CÓDIGO]:

- **Falso negativo (`reportar`)**: la capa 2 suma la señal `GRAPH_SENDER_REPORTED`
  con `weight=0.8` (`layer2_graph.py:230`), con evidencia escrita *"Personas de
  la empresa ya reportaron correos de este remitente como fraudulentos (N
  reporte(s))"*.
- **Falso positivo (`legitimo`)**: la capa 2 **no** arma lista blanca. Filtra
  solo las señales de *novedad del vínculo*
  (`signals = [s for s in signals if not s.code.startswith(_NOVELTY_PREFIXES)]`,
  `layer2_graph.py:206`) y deja nota *"Remitente confirmado como legítimo por la
  empresa: no se puntúa la novedad del vínculo."* El comentario del código es
  explícito y es, en mi lectura, la decisión de diseño más acertada que ya está
  tomada: *"una cuenta legítima puede ser tomada por un tercero mañana
  (capa 1)"*.
- **Efecto inmediato**: `reevaluar_remitente()` vuelve a puntuar todos los demás
  correos visibles de ese remitente, excluyendo el que originó el feedback (para
  no razonar en círculo).
- `ignorar` no tiene efecto, a propósito.

### 1.2 Panel Next.js — existe, pero solo en el detalle de un correo

`frontend/src/app/mensaje/[id]/page.tsx:470-485` [CÓDIGO]. Tarjeta *"Tu
respuesta"* con tres botones ya escritos:

- `Reportar como fraude` (primario)
- `Es legitimo`
- `Ignorar` (sutil)

Cliente en `frontend/src/lib/api.ts:285`. Confirmación al usuario: *"Reportado.
El caso alimenta el reentrenamiento del modelo."*

**Lo que NO existe en el panel** [CÓDIGO]: no hay ninguna pantalla donde un
administrador vea los reportes como conjunto. Se grepeó `frontend/src` entero:
no hay bandeja de reportes, no hay cola de aprobación, no hay lista de
remitentes de confianza. Las páginas son `ajustes`, `analizar`, `contexto`,
`cuentas`, `empresa`, `equipo`, `invitacion`, `login`, `mensaje/[id]`,
`onboarding`, `panel`, `privacidad`. Lo único cercano es el *Registro de
auditoría* en `ajustes/page.tsx:830`, que muestra las entradas crudas
`feedback:reportar` — sirve como rastro forense, no como herramienta de trabajo.

No hay endpoint `GET` de feedback. `routes_admin.py` expone `/tenants`,
`/dashboard`, `/connectors`, `/settings/thresholds`, `/audit`. Nada más.

### 1.3 Extensión de Chrome — **acá sí no hay nada**

`extension/src/ui/banner.ts` [CÓDIGO]. El banner tiene exactamente cuatro
estados: `consentimiento`, `cargando`, `veredicto`, `error`. Los únicos botones
que existen son:

- `Activar el análisis` (consentimiento)
- `Abrir opciones` / `Reintentar` (error)

En el estado `veredicto` el usuario **no puede hacer absolutamente nada**: lee el
nivel, el puntaje, la consigna, un `<details>` "Qué hacer" y otro "Detalle del
análisis". Es una pantalla de solo lectura.

Y hay una confesión explícita en el código, `extension/src/comun/mensajes.ts:21`
[CÓDIGO]:

```ts
// REPORTAR: hook para ingesta futura, no implementado. Cuando el backend tenga
// un endpoint de reporte desde la extension, el banner sumara un boton
// "Reportar" que viajara con este tipo.
export const REPORTAR = "tero:reportar";
```

La constante está exportada y nadie la usa. **El comentario está
desactualizado**: el backend *sí* tiene el endpoint desde hace rato. Lo que falta
es puramente del lado de la extensión.

Dato que importa para el diseño: el `fetch` vive **solo** en el service worker
(`extension/src/background.ts`), nunca en el content script, para que el token no
entre al contexto de la página de Gmail. Un botón de reporte tiene que respetar
eso y viajar como mensaje.

### 1.4 Documentación

- `docs/arquitectura.md` y `docs/como-funciona.md`: **no mencionan el circuito de
  retroalimentación**. Se grepeó `RF-11`, `retroaliment`, `feedback`: cero
  resultados en ambos. [CÓDIGO]
- `docs/auditoria.md:173` — *"3.2. La retroalimentación se guarda y no alimenta
  nada"*. Esta sección **ya está resuelta en el código** y la auditoría no se
  actualizó: dice que no hay consumidor de la tabla, y hoy lo hay
  (`layer2_graph.py`). Su propuesta 2 —"que un `legitimo` agregue el remitente a
  las contrapartes declaradas"— **no** se implementó; se hizo algo distinto y
  mejor (filtrar señales de novedad en vez de blanquear). Conviene corregir ese
  documento antes de la defensa, porque hoy le da al jurado un dato falso en
  contra del propio trabajo. [CÓDIGO]
- `docs/marca-interfaz.md` es guía **visual** (color, tipografía, forma). No
  tiene sección de voz ni de microcopy. La voz hay que inferirla de las pantallas
  existentes. [CÓDIGO]

### 1.5 Resumen honesto del estado

| | Existe | Falta |
|---|---|---|
| Modelo de datos | ✅ | Falta `scope`, `status`, vencimiento |
| Endpoint de escritura | ✅ | Falta `GET` y falta `DELETE`/revocación |
| Efecto en el motor | ✅ | — |
| Auditoría | ✅ | — |
| Corpus de reentrenamiento | ✅ (CLI) | — |
| Botones en el panel | ✅ (detalle de un correo) | Vista de administración |
| **Botones en Gmail** | ❌ **nada** | Todo |
| **Control de seguridad** | ❌ **nada** | Todo — ver §2.5 |

---

## 2. El diseño de la funcionalidad [PROPUESTA]

### 2.1 Qué ve y qué toca el usuario en Gmail

Agregar un bloque `.acciones` al estado `veredicto` del banner, con la misma
pildorería que ya está definida en `ESTILOS` (Monte sólido para la acción
principal, contorno sobre papel para las demás).

**Jerarquía según el nivel**, para no pedirle siempre lo mismo:

**Nivel `riesgoso` o `crítico`** (la hipótesis del sistema es "esto es trucho"; lo
que falta oír es la contraria):

```
[ Lo conozco, es legítimo ]   [ Confirmo que es fraude ]   [ Ignorar ]
      (contorno)                     (Monte sólido)          (sutil)
```

**Nivel `limpio` o `sospechoso`** (la hipótesis es "esto está bien"; lo que falta
oír es el falso negativo):

```
[ Esto es un fraude ]   [ Ignorar ]
    (Monte sólido)        (sutil)
```

**Texto exacto de los botones y de la confirmación**, en castellano rioplatense,
siguiendo la voz que ya usan las pantallas (verbo adelante, voseo, sin
alarmismo, "Tero avisa, no encierra" según `marca-interfaz.md:160` §6):

| Acción | Botón | Confirmación |
|---|---|---|
| Falso positivo | `Lo conozco, es legítimo` | `Gracias. Lo revisa quien administra Tero en tu empresa.` |
| Falso negativo | `Esto es un fraude` / `Confirmo que es fraude` | `Listo, quedó reportado. Avisamos a quien administra.` |
| Sin opinión | `Ignorar` | `Listo.` |

Y, debajo de la confirmación del falso positivo, una línea en `tinta-tenue`:

> `Tero lo sigue mirando igual: lo que cambia es que ya no lo trata como desconocido.`

**Por qué ese texto y no "Confío en este remitente"** [PROPUESTA]: el pedido
sugiere "a esta persona le tengo confianza". Recomiendo **no** usar esa palabra.
"Confío" le promete al usuario una lista blanca, y el código deliberadamente
**no** hace una lista blanca — solo apaga las señales de novedad
(`layer2_graph.py:206`). Si el botón promete más de lo que el motor hace,
repetimos exactamente el pecado que `docs/auditoria.md` le reprocha al producto:
*"Es la única afirmación del producto que promete más de lo que hace"*.
"Lo conozco, es legítimo" describe lo que la persona efectivamente sabe, no lo
que el sistema hará.

Nota de marca: el bloque de acciones va en el cuerpo, antes del `<details>`, y
**el botón primario nunca se pinta de rojo ni de ámbar** — esos colores están
reservados a la escala de riesgo (`marca-interfaz.md:62`, "La regla del rojo").
Monte sólido.

### 2.2 Qué pasa después

1. El content script manda `{tipo: REPORTAR, ...}` al service worker (la
   constante ya existe, `mensajes.ts:21`). El `fetch` lo hace el service worker,
   nunca la página. [PROPUESTA, respetando lo verificado en §1.3]
2. **Problema real a resolver**: el endpoint actual es
   `POST /api/messages/{message_pk}/feedback` y pide la **PK interna** del
   mensaje. La extensión analiza en modo **efímero** (`AnalyzeResponse`,
   `POST /api/analyze`) y *"este correo no se guardó en ningún lado"* — es el pie
   del banner (`PIE_EFIMERO`, `banner.ts:27`) y es una promesa de privacidad del
   producto. **Desde Gmail no hay `message_pk` al cual referirse.** [CÓDIGO]
   → Hace falta un endpoint nuevo, `POST /api/feedback`, que acepte el
   `message_id` de Gmail + remitente, y persista mínimamente (referencia, no
   contenido) para poder correlacionar. Esto **toca la promesa de privacidad** y
   hay que decirlo en el banner: reportar es el único momento en que algo de ese
   correo se guarda. Sugerencia de texto: `Al reportarlo, el correo se guarda
   para que lo pueda revisar quien administra.`
3. Se escribe `Feedback` + `AuditLog` (ya ocurre).
4. **Lo nuevo**: si la acción es `legitimo`, **no** tiene efecto inmediato sobre
   toda la empresa — queda `pendiente` (ver §2.5). Si es `reportar`, sí tiene
   efecto inmediato: el sesgo correcto es que acusar sea barato y absolver sea
   caro.
5. `reevaluar_remitente()` re-puntúa los demás correos del remitente (ya ocurre).

### 2.3 Qué ve el administrador en el panel

**Pantalla nueva: `/correcciones`** [PROPUESTA]. Tres bloques:

1. **Para revisar** — las propuestas de "es legítimo" pendientes. Por cada una:
   remitente, quién la propuso, cuándo, el veredicto que había dado Tero, cuántos
   correos de ese remitente hay. Acciones: `Aprobar para toda la empresa` /
   `Dejar solo para quien la pidió` / `Rechazar`.
2. **Reportes de fraude** — lo que los empleados marcaron como trucho, ordenado
   por remitente (no por correo: diez reportes del mismo impostor son un caso, no
   diez). Acciones: `Marcar como contraparte peligrosa`, `Ver los correos`.
3. **Remitentes de confianza vigentes** — la lista, con alcance, quién la aprobó,
   cuándo vence. Acción: `Revocar`.

Además: enganchar la señal de reincidencia que **ya existe y nadie muestra**
(`higiene.py:100`): *quién confirmó como legítimo a un remitente que después fue
reportado*. Eso es una métrica de capacitación lista para usar, hoy invisible.

### 2.4 Modelo de datos y endpoints [PROPUESTA]

**Cambios sobre `Feedback`** (aditivos, no rompen nada):
- `scope: str` — `usuario` | `empresa`
- `status: str` — `pendiente` | `aprobado` | `rechazado` | `revocado`
- `decided_by: str`, `decided_at: datetime`

**Tabla nueva `SenderTrust`**: `tenant_id`, `sender_email`, `domain`, `scope`
(usuario|empresa), `user_id` (si es por usuario), `state`
(propuesta|vigente|revocada|caducada), `proposed_by`, `approved_by`,
`created_at`, `expires_at`, `source_feedback_id`.

Separarla de `Feedback` importa: `Feedback` es *un hecho histórico* ("Fulana dijo
esto el martes") y no debería mutar; `SenderTrust` es *estado vigente* y sí muta.
Hoy `tenancy.py:215` deriva el estado contando filas del historial, que es lo que
hace imposible revocar.

**Endpoints**:

| Método | Ruta | Rol mínimo |
|---|---|---|
| `POST` | `/api/feedback` (por `message_id` de Gmail, para la extensión) | lector (solo su casilla) |
| `GET` | `/api/correcciones?estado=pendiente` | administrador |
| `POST` | `/api/correcciones/{id}/aprobar` (body: `alcance`, `vence_en`) | administrador |
| `POST` | `/api/correcciones/{id}/rechazar` | administrador |
| `GET` | `/api/confianza` | analista |
| `DELETE` | `/api/confianza/{id}` (revocar) | administrador |

La jerarquía de roles ya existe y funciona: `requiere_rol()` en
`api/deps.py:182`, `JERARQUIA_DE_ROLES` en `api/schemas.py`. No hay que inventar
nada. [CÓDIGO]

**Cambio en `tenancy.py:sender_feedback()`**: que lea de `SenderTrust` con
`state='vigente'` y no venció, en vez de contar filas crudas de `Feedback`.

### 2.5 Los riesgos — la parte importante

#### El agujero que **ya está abierto hoy**

Esto no es un riesgo hipotético del diseño futuro. Es el estado actual del
código. [CÓDIGO]

1. `routes_inbox.py:349` permite que un **`lector`** (el rol más bajo) deje
   feedback sobre cualquier correo de su propia casilla. Comentario textual:
   *"el empleado siempre puede reportar su propio correo"*.
2. `tenancy.py:215` agrega ese feedback **por tenant, sin filtrar por autor, sin
   filtrar por rol, sin vencimiento**.
3. `layer2_graph.py:206` lo aplica a **todos** los correos de la empresa.
4. `routes_inbox.py:386` re-puntúa inmediatamente **todos** los correos de ese
   remitente en toda la empresa.

**Consecuencia**: un atacante que comprometió la casilla de la persona de menor
privilegio, se manda un correo a sí mismo, aprieta "Es legítimo", y acaba de
apagar las señales de novedad de su propio dominio **para toda la empresa, al
instante, sin aprobación, para siempre y sin forma de revertirlo** — no hay
`DELETE` de feedback en ningún lado. Lo único que queda es una línea de auditoría
que nadie mira porque no hay pantalla que la muestre.

#### Lo que ya está bien y hay que preservar

El radio de explosión está acotado **por diseño**, y esto es defendible ante un
jurado: confirmar legítimo **no** blanquea el correo. Apaga solo las señales de
novedad del vínculo (capa 2). Las capas 1 (autenticación: SPF/DKIM/DMARC), 3
(parecido de dominio) y 5 (semántica) siguen puntuando. Un atacante que se
blanquea a sí mismo no se vuelve invisible; se vuelve *menos ruidoso*. Esa
decisión ya está tomada y bien comentada en `layer2_graph.py:198`.

#### Mitigaciones propuestas

Ordenadas por relación valor/costo.

**1. Asimetría acusar/absolver.** Reportar fraude: efecto inmediato, cualquier
rol, sin aprobación. Confirmar legítimo: propuesta, no efecto. Es la mitigación
más barata y la que más corta el ataque. Un atacante no gana nada apretando un
botón que no hace nada hasta que alguien lo mire.

**2. La confianza es por usuario por defecto, por empresa solo con aprobación.**
- *Por usuario*: efecto inmediato sobre **los correos de esa casilla nada más**.
  Blanquearse a sí mismo dentro de la casilla que ya comprometiste no te da nada
  que no tuvieras.
- *Por empresa*: requiere `administrador`. Es la decisión que tiene consecuencias
  para terceros, así que la toma quien tiene el rol para eso.
- Excepción razonable: el feedback de un `administrador` o `propietario` puede ser
  directamente de empresa, porque es la misma persona que aprobaría.

**3. Caduca.** Vencimiento por defecto de 180 días, renovable. Argumento: una
relación comercial con un proveedor es un hecho que envejece; el dominio de un
proveedor que cerró puede ser recomprado por cualquiera. Una lista blanca
perpetua es deuda de seguridad que crece sola.

**4. Nunca por dominio entero sin decisión explícita.** Confiar en
`contacto@proveedor.com.ar` es una cosa; confiar en `*@proveedor.com.ar` le
entrega la empresa a cualquiera que comprometa una sola casilla de ese proveedor
— que es **exactamente** el vector BEC que el producto dice combatir. El dominio
como alcance solo debería ofrecerse a un administrador, en el panel, con la
advertencia escrita.

**5. La confianza se invalida sola ante evidencia dura.** Si llega un correo de
un remitente de confianza y **falla DMARC** (capa 1), la confianza no aplica a
ese correo y conviene avisar al administrador. La confianza dice "conozco a esta
persona", no "acepto cualquier cosa que diga ser esta persona". Esto cierra el
caso de la cuenta legítima tomada después de aprobada.

**6. Límite de tasa y detección de anomalía.** Más de N propuestas de confianza
del mismo usuario en 24 h, o una propuesta sobre un remitente de nivel
`crítico`, levanta la prioridad en la cola del administrador. Confirmar como
legítimo un correo que Tero calificó de crítico no debería ser un trámite
silencioso.

**7. Revocación de verdad.** Hace falta `DELETE /api/confianza/{id}` y que
revocar re-puntúe los correos de ese remitente. Hoy no hay vuelta atrás, lo cual
es tan grave como el alta sin control.

**8. Mostrar la reincidencia.** `higiene.py:100` ya detecta a quien confirmó como
legítimo a un impostor. Exponerlo en el panel convierte el circuito en señal de
capacitación. [CÓDIGO: la función existe; PROPUESTA: mostrarla]

#### Respuestas directas a las preguntas del pedido

| Pregunta | Respuesta |
|---|---|
| ¿Hace falta que lo apruebe un administrador? | **Para el alcance de empresa, sí. Para la casilla propia, no.** Pedir aprobación para todo mata la adopción; no pedirla para nada deja el agujero abierto. |
| ¿La confianza es por usuario o por empresa? | **Por usuario por defecto, por empresa con aprobación.** Hoy es por empresa siempre, sin aprobación, que es el peor de los tres mundos. |
| ¿Caduca? | **Sí, 180 días renovables**, más invalidación automática ante fallo de autenticación. |

---

## 3. Factibilidad en Gmail y en Outlook

### 3.1 Gmail — extensión de Chrome (lo que hay hoy)

**Sí, se puede sumar, y es poco trabajo.** [CÓDIGO] El banner ya tiene el CSS de
los botones (`.acciones`, `button`, `button.primario` en `ESTILOS`), ya usa
`textContent` para todo (nada se interpola como HTML), ya tiene el canal de
mensajes, ya existe la constante `REPORTAR`, y el service worker ya resuelve
token y CORS. Es sumar un bloque al estado `veredicto`, un handler en
`background.ts` y un endpoint.

**Limitaciones reales** [FUENTE]:

- Solo Chrome de escritorio. **No funciona en la app móvil de Gmail**, que es
  donde se lee buena parte del correo de una PyME.
- No hay API oficial de Google para la interfaz web de Gmail: el código depende
  de selectores del DOM (`div.a3s` en `montarBanner`, `banner.ts:458-460`)
  [CÓDIGO], que Google puede cambiar sin aviso. InboxSDK existe como paliativo de
  terceros, mantenido por Streak, doble licencia MIT/Apache-2.0, pero su README
  no confirma soporte de Manifest V3 ni fecha del último release
  (https://github.com/InboxSDK/InboxSDK).
- Manifest V3 prohíbe código remoto: todo el JS va en el paquete y pasa por
  revisión de la Chrome Web Store
  (https://developer.chrome.com/docs/extensions/develop/migrate/what-is-mv3).

### 3.2 Gmail — Google Workspace Add-on (la alternativa)

[FUENTE] Un Workspace Add-on se declara con `addOns.gmail.contextualTriggers` y
se dispara al abrir un mensaje, al abrir el add-on con un mensaje a la vista, o
al cambiar de mensaje
(https://developers.google.com/workspace/add-ons/gmail/extending-message-ui).

**Lo que gana**:

- **Corre en la app móvil de Gmail**, además de web
  (https://developers.google.com/workspace/add-ons/gmail).
- No depende de Chrome ni de scrapear el DOM: es superficie soportada por Google,
  no se rompe cuando Gmail cambia.
- Distribución por Workspace Marketplace, incluso privada dentro del dominio del
  cliente.

**Lo que pierde — y es mucho para este producto**:

- **La UI es de `Cards`, no HTML/CSS**
  (https://developers.google.com/workspace/add-ons/concepts/card-interfaces). Un
  conjunto fijo de widgets: encabezado, secciones, texto, botones. **Todo el
  sistema de marca del banner desaparece**: nada de papel hueso, nada de cabecera
  de Verde Monte, nada de isotipo con el ojo en Rojo Tero, nada de las barras de
  puntaje por capa. Y `marca-interfaz.md` es explícito en que la marca es parte
  del producto, no decoración.
- Las tarjetas se dibujan **en el panel lateral**, no **inline en el correo**. El
  banner de Tero aparece hoy arriba del cuerpo, donde el ojo ya está. Una tarjeta
  lateral hay que ir a buscarla. *(Esto último es inferencia razonable a partir
  de la doc de Cards; no se encontró una frase oficial que diga "no se puede
  banner inline".)*
- El único tipo de trigger contextual es `unconditional`: se dispara para
  **todos** los correos, no se puede filtrar
  (https://developers.google.com/workspace/add-ons/gmail/extending-message-ui).
- Límite de **30 segundos** de ejecución
  (https://developers.google.com/apps-script/guides/services/quotas). El motor
  multicapa de Tero tendría que responder adentro de eso.
- **Verificación OAuth**: `gmail.addons.current.message.readonly` es scope
  *sensible* → verificación de app. Si además se usara la API de Gmail con
  `gmail.modify` o `gmail.readonly` (*restringidos*), entra evaluación **CASA**,
  repetible cada 12 meses
  (https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification;
  clasificación en https://developers.google.com/workspace/gmail/api/auth/scopes).
  Para un PFI, un gasto desproporcionado.
- Nomenclatura: los "Gmail add-ons" viejos se migran automáticamente a Workspace
  Add-ons; no hay fecha de apagado publicada
  (https://developers.google.com/workspace/add-ons/how-tos/upgrade-addons).

**Recomendación** [PROPUESTA]: **quedarse con la extensión para el PFI**, y
nombrar el Add-on como camino de producto. La razón no es la pereza: el Add-on
**destruye la pieza más diferenciada del trabajo**, que es el banner de marca
inline, y a cambio da móvil — que no es lo que se defiende en una demo. La tabla
de la comparación es el entregable; construir las dos cosas, no.

### 3.3 Gmail — ¿usar el "Report phishing" nativo?

[FUENTE] **No se puede, en el sentido que haría falta.** No existe API por la
cual un tercero dispare el "Report phishing" de Gmail, lea su resultado o se
enganche a él. La API de Gmail permite aplicar la etiqueta de sistema `SPAM` vía
`users.messages.modify`
(https://developers.google.com/workspace/gmail/api/guides/labels), pero la
documentación **no** dice que eso cuente como reporte al clasificador de Google —
mueve el correo en esa casilla y nada más. No existe etiqueta `PHISHING`.
*(Ausencia de evidencia, no evidencia de ausencia: no se encontró endpoint, y
tampoco una negativa explícita.)*

**Lo que sí existe, y es interesante para Tero**: la **Alert Center API** expone
alertas de tipo *"User reported phishing"* con el payload `MailPhishing`
(https://developers.google.com/workspace/admin/alertcenter/reference/rest/v1beta1/MailPhishing),
con scope `apps.alerts` y cuenta de servicio con delegación a nivel dominio
(https://developers.google.com/workspace/admin/alertcenter/guides/authorizing).

Es decir: **Tero podría leer los reportes que los empleados hacen con el botón
nativo de Gmail**, sin pedirles que usen un botón propio. Un vendor de terceros
documenta una latencia de ~20 minutos o más para ese canal
(https://docs.sublime.security/docs/gmails-report-phishing-feature, fuente no
oficial).

**Qué se gana y qué se pierde con cada camino** [PROPUESTA]:

| | Botón propio de Tero | "Report phishing" nativo + Alert Center |
|---|---|---|
| Gana | Inmediato; en el contexto del veredicto de Tero; cubre el **falso positivo**, que el nativo no cubre; sin permisos de dominio | Cero fricción (botón que ya conocen); funciona en móvil; captura también lo que Tero no mostró |
| Pierde | Hay que enseñarlo; solo donde esté la extensión | ~20 min de latencia; exige delegación a nivel dominio del admin de Workspace; **no hay equivalente nativo de "es legítimo"**; se pierde el vínculo con el veredicto que Tero había dado |

**No son excluyentes, y conviene decirlo así en la defensa**: el botón propio es
el circuito de corrección; Alert Center sería una *fuente adicional* de falsos
negativos. Para el falso positivo —la mitad del pedido— **no hay camino nativo en
ningún proveedor**, lo cual es un buen argumento de por qué el botón propio tiene
que existir.

### 3.4 Outlook — qué equivale

Sí: **Office Add-in con la Outlook JavaScript API (Office.js)**. Pero las
diferencias son estructurales, no cosméticas. [FUENTE]

**Lo que se puede**:

- **Notification messages** (`Office.context.mailbox.item.notificationMessages`):
  se dibujan **arriba del cuerpo del mensaje**, en lectura y en redacción
  (https://learn.microsoft.com/en-us/office/dev/add-ins/outlook/notifications).
  Es lo más parecido al banner. Pero: **texto plano, máximo 150 caracteres**,
  `ArgumentOutOfRange` si te pasás
  (https://learn.microsoft.com/en-us/javascript/api/outlook/office.notificationmessagedetails).
  Máximo 5 por mensaje en escritorio, **1 en móvil**. Sin HTML, sin color, sin
  marca. Icono propio solo en Outlook clásico de Windows.
- Un `InsightMessage` puede llevar **una** acción, y la única acción soportada es
  *abrir el panel del add-in*.
- **Task pane fijable** (`pinnable`), que recibe `ItemChanged` al cambiar de
  mensaje
  (https://learn.microsoft.com/en-us/office/dev/add-ins/outlook/pinnable-taskpane).
  Es el sustituto más cercano a "se actualiza solo".
- **Integrated Spam Reporting**: el camino soportado para poner un botón "Report
  phishing" propio en el lugar prominente de la cinta de Outlook
  (https://learn.microsoft.com/en-us/office/dev/add-ins/outlook/spam-reporting).
  Trae diálogo de preprocesamiento, el handler puede obtener el `.eml` en Base64
  con `item.getAsFileAsync`, mandarlo al backend, y cerrar con
  `event.completed({moveItemTo, showPostProcessingDialog, ...})`. GA en Outlook
  web, nuevo Outlook Windows, Windows clásico (2404+) y Mac (16.100+). **No
  existe en Android ni iOS.**

**Lo que NO se puede, y es el problema serio**:

- **No hay evento de "mensaje abierto" en GA.** Los launch events documentados
  son de redacción, de envío y `OnMessageDecrypt`. Los de lectura
  (`OnMessageReadWithCustomAttachment`, `OnMessageReadWithCustomHeader`) son
  **preview, solo Outlook clásico de Windows, y no soportados por el manifiesto
  unificado**
  (https://learn.microsoft.com/en-us/office/dev/add-ins/develop/event-based-activation).
  **El modelo entero de Tero —"abrís el correo y el banner ya está"— no se puede
  replicar con un add-in del lado del cliente.** Habría que analizar del lado del
  servidor (regla de transporte / notificaciones de Graph) y que el add-in solo
  muestre un veredicto ya calculado.
- No hay inyección de HTML arbitrario en la superficie de lectura.
- **Los add-ins no funcionan sobre casillas de Gmail/Yahoo.** Hace falta
  Microsoft 365 o Exchange Online.
- No hay superficie de lista: todo lo de `parser_lista.ts` / `lista_buzon.html`
  no tiene equivalente.
- Fragmentación de manifiestos: el unificado solo sirve en web/nuevo
  Outlook/Windows clásico; para Mac y para spam reporting cross-client hace falta
  el XML
  (https://learn.microsoft.com/en-us/office/dev/add-ins/develop/unified-manifest-overview).
- Los add-ins basados en eventos solo se auto-activan si los despliega un
  administrador, o con certificación Microsoft 365 para listado "unrestricted"
  (https://learn.microsoft.com/en-us/office/dev/add-ins/publish/autolaunch-store-options).

### 3.5 Outlook — ¿usar lo nativo?

[FUENTE] Acá, a diferencia de Gmail, **lo nativo es claramente el mejor camino**,
y está documentado de punta a punta:

- Defender for Office 365 permite enrutar los reportes de usuario a un **buzón
  propio** de la empresa
  (https://learn.microsoft.com/en-us/defender-office-365/submissions-user-reported-messages-custom-mailbox).
  Hay formato documentado para herramientas de terceros: `.eml`/`.msg` sin
  modificar, headers obligatorios (`X-Microsoft-Antispam-Message-Info`,
  `Message-Id`, `X-Ms-Exchange-Organization-Network-Message-Id`,
  `X-Ms-Exchange-Crosstenant-Id`) y prefijo de asunto `1|`/`Junk:`,
  `2|`/`Not junk:`, `3|`/`Phishing:`.
- **Hay prefijo de "Not junk"**, es decir, Microsoft **sí** tiene canal nativo
  para el falso positivo, cosa que Gmail no tiene. Es el único proveedor donde
  ambas direcciones del circuito tienen camino nativo.
- Microsoft Graph tiene `security/threatSubmission/emailThreats` para listar y
  crear envíos, **pero solo en `/beta`**
  (https://learn.microsoft.com/en-us/graph/api/security-emailthreatsubmission-list?view=graph-rest-beta),
  que Microsoft declara no soportado en producción. No está confirmado que los
  reportes que llegan al buzón propio aparezcan ahí. Alternativa más sólida: leer
  el buzón de reportes con la API de correo de Graph.

### 3.6 Cuánto más caro es Outlook que Gmail

[PROPUESTA, a partir de las fuentes] Lo que **no** se reutiliza: el banner entero
(marca, shadow DOM, CSS, niveles), el parser de Gmail, el observador del DOM, la
vista de lista, el service worker, el manifiesto. Lo que **sí**: el backend
completo, el motor, el modelo de datos del circuito, y la lógica de decisión en
TypeScript (con la restricción de bundle único sin imports para el runtime de
Windows clásico).

Estimación: **Outlook no es un port, es un segundo cliente**. Y el veredicto
automático al abrir el correo exige, además, una arquitectura nueva del lado del
servidor. La recomendación es decirlo así en la defensa y **no** intentarlo:
*"está estudiado, es viable, cuesta tanto como el cliente de Gmail más una pieza
de análisis en tránsito, y la vía nativa de Defender es el camino, no el
add-in"*.

---

## 4. Esfuerzo y orden [PROPUESTA]

### Primer corte útil, en este orden

1. **Cerrar el agujero de seguridad primero.** Es lo único que hoy está roto en
   producción, no una funcionalidad nueva. Agregar `scope`/`status` a `Feedback`,
   hacer que `legitimo` de un `lector` quede `pendiente` y de alcance `usuario`, y
   que `tenancy.sender_feedback()` solo cuente lo vigente. Sin UI nueva. *Chico, y
   es lo que un jurado de seguridad va a preguntar.*
2. **Botones en el banner de Gmail.** El bloque `.acciones` en el estado
   `veredicto`, el handler `REPORTAR` en `background.ts`, y `POST /api/feedback`
   por `message_id` de Gmail. *Mediano. Es la mitad visible del pedido.*
3. **Pantalla `/correcciones` en el panel.** `GET /api/correcciones` +
   aprobar/rechazar/revocar. Cola de pendientes y lista de confianza vigente.
   *Mediano. Es la otra mitad: la corrección llegando al otro lado.*
4. **Corregir `docs/auditoria.md` §3.2 y documentar el circuito en
   `arquitectura.md`.** Hoy la propia documentación le da al jurado munición en
   contra de un trabajo que ya está hecho. *Chico y de alto rendimiento.*

### Se puede dejar para después

- Vencimiento automático y re-puntuación al revocar (el modelo de datos lo
  soporta desde el paso 1; el job puede esperar).
- Invalidación de confianza ante fallo de DMARC.
- Límite de tasa y detección de anomalía en las propuestas.
- Exponer la reincidencia de `higiene.py:100` en el panel.
- **Todo Outlook.** Y todo el Workspace Add-on.
- Reentrenamiento real con el corpus (el exportador ya existe; entrenar es otro
  proyecto).

### Qué conviene demostrar en la defensa

1. **La demo de 90 segundos, en vivo**: correo marcado riesgoso en Gmail → "Lo
   conozco, es legítimo" → el panel del administrador muestra la propuesta
   pendiente → el administrador aprueba → vuelve a Gmail, otro correo del mismo
   remitente, y el banner cambió. **El circuito cerrado y atravesando los dos
   productos es el entregable que se ve.**
2. **El ataque, y por qué no funciona.** Mostrar el escenario del empleado
   comprometido que se blanquea a sí mismo y que queda en una cola de aprobación.
   Esto diferencia un PFI de un TP: no es "agregamos un botón", es "agregamos un
   botón y pensamos qué pasa si lo aprieta el atacante".
3. **La decisión de que legítimo no es lista blanca.** Que confirmar apague solo
   las señales de novedad y que las capas 1, 3 y 5 sigan puntuando es una decisión
   de ingeniería defendible, ya implementada, y hoy invisible en la documentación.
   Ponerla en una lámina.
4. **La tabla de factibilidad Gmail/Outlook.** Es trabajo de ingeniería de
   producto real —evaluar superficies soportadas, límites de API, costos de
   verificación— y se defiende aunque no se haya construido. Con las URLs.

---

## Advertencias finales

- **No se editó ningún archivo de código al producir este informe.** Hay otros
  agentes trabajando en el repo; el `git status` inicial mostraba
  `extension/src/ui/banner.ts`, `frontend/src/app/mensaje/[id]/page.tsx` y
  `docs/` modificados. **Verificá que las citas de línea sigan vigentes antes de
  construir.** Las citas de este documento se revalidaron al momento de
  escribirlo, y cuatro de ellas (`banner.ts`, `routes_inbox.py`,
  `ajustes/page.tsx`, `mensaje/[id]/page.tsx`) ya se habían corrido respecto de
  la primera lectura.
- El punto 2 de §2.2 —que reportar desde Gmail obliga a persistir algo de un
  correo que hoy es efímero— es el conflicto de diseño más incómodo del informe.
  Toca una promesa escrita en el producto (`PIE_EFIMERO`). Conviene decidirlo
  antes de que alguien escriba código.
- La investigación de APIs se hizo leyendo documentación oficial de Google y
  Microsoft. Está marcado como inferencia lo que no se pudo confirmar:
  notablemente, que un Workspace Add-on no pueda dibujar banner inline (se deduce
  de la doc de Cards, no hay frase explícita), y que aplicar `SPAM` por la API de
  Gmail no alimente al clasificador de Google.
