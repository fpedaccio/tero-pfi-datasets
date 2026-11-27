# Tero para Gmail y Outlook

Extension de Chrome (Manifest V3) que analiza los correos que abris en Gmail y
en Outlook en la Web (cuentas personales de outlook.live.com y cuentas de
trabajo de Microsoft 365) contra la API antiphishing de Tero y muestra el veredicto adentro del propio
mensaje: nivel, riesgo sobre 100, consigna, y el detalle de las cinco capas con
la misma escala visual del panel. Ademas marca el riesgo en la **lista del
buzon**, antes de abrir cada correo (ver "Marcado de la lista del buzon").

El analisis es **efimero**: el servidor no guarda el correo ni el resultado
(`POST /api/analyze` no persiste nada; hay un test que lo fija en
`tests/test_analyze_extension.py`). Antes de cualquier inferencia con modelos
de lenguaje, los datos personales se reemplazan por marcadores anonimos en el
servidor.

## Arquitectura en dos lineas

- **Content script** (`src/content.ts`): elige la plataforma por el host de la
  pestania (`src/plataforma.ts`), detecta las tarjetas de mensaje y las filas de
  la lista con dos MutationObserver acotados a la region principal
  (`src/observador.ts`), las lee con el parser puro de esa plataforma
  (`src/gmail/parser.ts` o `src/outlook/parser.ts`) y pinta un banner
  (`src/ui/banner.ts`) o una marca de fila (`src/ui/marca.ts`), las dos en
  Shadow DOM cerrado. Jamas toca la red.
- **Plataforma** (`src/plataforma.ts`): la interfaz que separa lo comun de lo
  propio de cada casilla. Dice que region observar, como encontrar y leer las
  tarjetas y las filas, cual es la casilla propia y donde se insertan el banner y
  la marca. El observador, el banner y la marca no tienen ni un selector de
  Gmail ni de Outlook: todo pasa por `src/gmail/plataforma.ts` y
  `src/outlook/plataforma.ts`.
- **Service worker** (`src/background.ts`): el unico que hace fetch. El token
  no entra nunca al contexto de la pagina de Gmail, y gracias a los
  `host_permissions` el fetch no esta sujeto a CORS. Cachea los veredictos en
  `chrome.storage.session` (TTL 30 minutos), con prefijos separados para el
  analisis completo (`analisis:`) y el preliminar de la lista (`lista:`).

## Build

```bash
cd extension
npm install
npm run build     # genera dist/ con esbuild
npm test          # vitest + jsdom (parsers de Gmail y de Outlook, banner y marca)
```

`dist/` se commitea para que cargar la extension no exija tener node a mano.

## Cargar descomprimida

1. Abrir `chrome://extensions`.
2. Activar el **modo desarrollador** (arriba a la derecha).
3. **Cargar descomprimida** y elegir la carpeta `extension/` del repo.

## Configuracion

Click en el icono de Tero (o en "Opciones" de la extension):

- **URL de la API**: `http://localhost:8000` por defecto. Si apuntas a otro
  origen (staging, produccion), Chrome pide permiso para ese host en el momento.
- **Token de acceso**: se envia como `Authorization: Bearer`. Se genera desde
  `/ajustes` del panel de Tero, funcionalidad que llega con el bloque de
  autenticacion. Si el backend corre sin autenticacion (modo demo,
  `AP_DEMO_MODE`), el token puede quedar vacio.
- **Tu casilla**: opcional. La extension detecta sola la casilla del usuario en
  Gmail y en Outlook (y la recuerda por separado para cada una); este campo es
  el fallback si no lo logra.
- **Marcar el riesgo en la lista del buzon**: activado por defecto. Ver
  "Marcado de la lista del buzon" mas abajo para lo que implica y para el
  argumento de por que existe el interruptor.

"Probar conexion" pega a `GET /api/health` y muestra la version y el respaldo
semantico activo (BETO afinado / TF-IDF / lexico).

## Marcado de la lista del buzon

Ademas del banner del mensaje abierto, la extension pinta una marca de riesgo en
cada fila de la lista: un punto del color del nivel y el numero de riesgo, pegado
al asunto. Sirve para lo que el banner no puede: avisar **antes** de abrir.

### Que se manda y por que es un veredicto mas debil

La fila de la lista muestra el nombre del remitente, el asunto y un fragmento de
unos cien caracteres. Eso es todo lo que viaja: `POST /api/analyze/lote` recibe
hasta 50 filas por peticion (el backend admite 60) y devuelve, por cada una,
riesgo, nivel, consigna y `preliminar: true`.

`preliminar` no es decorativo. El veredicto de la lista se calcula con un
fragmento; el del mensaje abierto, con el cuerpo completo. **El del mensaje
abierto manda.** Que el banner diga algo distinto de la marca de la fila es
esperado -mas evidencia, mejor veredicto- y no un bug. El tooltip de la marca lo
dice con esas palabras, para no prometer mas de lo que sabe.

### El interruptor

**Opciones -> "Marcar el riesgo en la lista del buzon"**, activado por defecto.
Existe porque marcar la lista manda el remitente, el asunto y el fragmento de
unos cincuenta correos por pantalla, y no solo del que el usuario decidio abrir.
El analisis sigue siendo efimero (el endpoint del lote no persiste nada, igual
que `/api/analyze`), pero la diferencia de volumen es real y quien no la quiera
tiene que poder apagarla. Apagarlo tiene efecto inmediato en las pestanias de
Gmail abiertas -el content script escucha `chrome.storage.onChanged`- y limpia
las marcas ya pintadas: si quedaran, el usuario creeria que sigue encendido.

El consentimiento del primer uso tambien lo gobierna: hasta que no se apreta
**Activar el analisis** en el banner, la lista no se toca.

### Decision sobre los `limpio`

Los correos `limpio` llevan un punto chico y translucido, **sin el numero**.
Cuarenta y cinco puntos verdes con su cifra al lado son ruido y le ensenan al
usuario a ignorar la columna entera, justo la columna donde algun dia va a
aparecer un rojo. Pero tampoco se deja la fila pelada: la ausencia de marca tiene
que seguir significando "Tero todavia no miro este correo" y no "Tero dice que
esta bien". Distinguir esas dos cosas importa mas que ahorrar un punto de tinta.

### Los selectores de la lista son los mas fragiles del proyecto

Hay que decirlo sin vueltas: **este es el punto mas fragil de todo el codigo.**
El mensaje abierto expone atributos semanticos de los que agarrarse
(`data-message-id`, `span[email]`, `role="main"`); la fila de la lista casi
ninguno. Es una tabla de clases cortas y ofuscadas -`zA`, `bog`, `y2`, `yP`,
`zF`, `xW`- que sobrevivieron muchos anios pero no son un contrato con nadie.

**Calibrados contra un Gmail real en octubre de 2026** sobre una bandeja de
cincuenta filas: las cincuenta se leyeron enteras y todas por el selector
principal, sin usar un solo fallback. La fixture incorpora la estructura medida
alli (fila 5). Que hoy acierten no los vuelve un contrato: siguen siendo clases
ofuscadas que Google puede cambiar sin avisar, y por eso los fallbacks se
conservan.

Por eso el parser de filas (segunda mitad de `src/gmail/parser.ts`) busca cada
dato por una lista ordenada de selectores, del mas semantico al mas arriesgado, y
devuelve `null` si ninguno da resultado:

| Dato | Selector principal | Fallbacks |
| --- | --- | --- |
| Fila | `tr.zA` | `tr[role="row"]`, `tr[data-legacy-message-id]`, `tr[data-thread-id]` |
| Id de fila | `data-legacy-last-message-id` de un `span` hijo | ids del `tr`, `data-legacy-thread-id`, `data-thread-id`, huella de remitente+asunto+hora |
| Remitente | `span[email]` | `span[data-hovercard-id]`, `span.yP`, `span.zF`, `title` del contenedor |
| Asunto | `span.bog` | primer `span` con texto de la celda del asunto |
| Fragmento | `span.y2` | ninguno (viaja vacio) |
| Hora | `title` de `td.xW span` | texto visible de `td.xW` / `span.xW` |

El id de fila merece un parrafo, y es lo que la calibracion corrigio. El Gmail
real **no deja ningun id del correo en el `tr`** -solo un id interno del
framework, `:27`, que no identifica a nada-, asi que el camino que el parser
tenia por principal nunca se usaba y las cincuenta filas caian en la huella. Los
ids si estan, pero en un `span` hijo: `data-legacy-last-message-id`,
`data-legacy-thread-id` y `data-thread-id`, uno por fila y con valor unico.

Entre esos tres se elige el del **ultimo mensaje**, no el del hilo, y la razon es
el cache: cuando llega una respuesta, el id de hilo no se mueve pero el contenido
que la fila muestra cambia entero. Con la clave del hilo, el cache de treinta
minutos devolveria el veredicto del mensaje anterior para una fila que ya dice
otra cosa.

La huella FNV-1a de 32 bits sobre remitente + asunto + hora queda como ultimo
recurso. Tiene que ser determinista o el cache no acierta nunca; y la hora se
toma del atributo `title` (fecha completa) y no del texto visible, porque el
texto visible envejece solo: hoy dice "9:41" y en tres dias dice "6 ago", y la
clave de la misma fila cambiaria de un dia para el otro.

### Como diagnosticar cuando deja de marcar

El sintoma de un cambio de markup de Google no es un error: es que **no aparece
ninguna marca** y Gmail sigue funcionando perfecto (esa es la regla de oro del
content script: nunca romper la bandeja). El rastro esta en la consola de la
pestania de Gmail (`F12` -> Console), filtrando por `[tero]`:

- `no se pudieron listar las filas de la lista` -> cambio la estructura de la
  tabla o desaparecio `div[role="main"]`. Empezar por `SELECTORES_DE_FILA`.
- `ninguna fila de la lista se pudo leer; revisar los selectores` -> las filas se
  encuentran, pero ninguna pasa `extraerDatosDeFila`. Casi siempre es el
  remitente: es el unico campo obligatorio. Revisar `SELECTORES_DE_REMITENTE`.
- `no se pudo extraer el asunto de la fila` / `el fragmento` / `el remitente` ->
  el selector puntual de ese dato.
- `no se pudo analizar el lote de la lista (...)` -> no es el DOM, es la API. El
  detalle entre parentesis trae el codigo HTTP o el error de red. Un `422` casi
  seguro es un lote de mas de 60 filas; un `401`, el token.
- Silencio total y ninguna marca -> el interruptor esta apagado, o falta el
  consentimiento (abrir un correo y apretar **Activar el analisis**), o las filas
  ya estan marcadas: mirar si el `tr` tiene `data-tero-fila` en el inspector.

El valor de `data-tero-fila` en cada `tr` es el estado del intento y se lee
directo en el inspector: `pendiente` (pedido en vuelo), `listo` (marcada),
`sin-dato` (la fila no se pudo leer o el backend no la devolvio), `error` (fallo
el pedido). Las filas en `error` no se reintentan en el acto -a proposito: una
API caida se convertiria en un bucle de pedidos sobre la bandeja del usuario-,
pero al navegar Gmail rearma las filas desde cero y el intento se renueva.

Para tocar los selectores: `tests/fixtures/lista_buzon.html` tiene una fila por
cada camino de fallback y `tests/parser_lista.test.ts` los fija uno por uno. Si
hay que adaptarlos a un Gmail nuevo, lo honesto es actualizar la fixture con la
estructura real (copiar el `outerHTML` de un `tr` desde el inspector, cambiar los
datos por inventados) antes de tocar el parser.

## Outlook en la Web

La extension hace lo mismo en Outlook en la Web que en Gmail: banner sobre el
mensaje abierto y marca en cada fila de la lista, con el mismo consentimiento,
el mismo interruptor, los mismos endpoints y el mismo cache. Se activa en
`outlook.live.com` (cuentas personales) y en `outlook.office.com`,
`outlook.office365.com` y `outlook.cloud.microsoft` (Microsoft 365).

### Que tan calibrado esta

Igual que la lista de Gmail, **no se calibro contra un Outlook en la Web real**:
las fixtures (`tests/fixtures/outlook_*.html`) reproducen el patron conocido de
la pagina con datos inventados. Outlook ofusca sus clases y las rota con cada
version, asi que el parser no usa ninguna: se apoya en roles y etiquetas de
accesibilidad, en `title`, en `data-app-section`, en `data-convid` y en ids de
prefijo estable, y donde no hay nada de eso usa una regla estructural
explicita. Lo primero a hacer con una sesion real es copiar el `outerHTML` de un
mensaje y de una fila, cambiar los datos por inventados, y actualizar las
fixtures antes de tocar el parser.

### Selectores

| Dato | Selector principal | Fallbacks |
| --- | --- | --- |
| Region observada | `#MainModule` | `[data-app-section="MainModule"]`, `#app`, `div[role="main"]`, `body` |
| Cuerpo del mensaje | `div[id^="UniqueMessageBody"]` | `div[aria-label="Message body"]`, `div[aria-label="Cuerpo del mensaje"]` |
| Tarjeta del mensaje | el contenedor mas chico del cuerpo que tiene un remitente | ninguno: si al subir aparece un segundo cuerpo, null |
| Remitente (mensaje) | `span[title*="@"]` fuera del cuerpo | `[title*="@"]`, `[aria-label*="@"]` ("De: Nombre <mail>"), primera direccion del texto del encabezado |
| Asunto | `[role="heading"]` de su `data-app-section="ConversationContainer"` | `div[role="main"] [role="heading"][aria-level="2"]`, `h1`, `h2` |
| Historial citado | todo desde `[id$="divRplyFwdMsg"]` o `[id*="appendonsend"]` | `blockquote`, `div.gmail_quote` sueltos |
| Casilla propia | `#mectrl_currentAccount_secondary` | `#O365_MainLink_Me`, `[aria-label*="@"]` del encabezado, `[role="tree"] [title*="@"]` |
| Fila | `div[role="listbox"] [role="option"]` | `[data-app-section="MessageList"] [role="option"]`, `div[data-convid]` dentro de la lista |
| Id de fila | `data-convid` (+ huella de hora y fragmento) | `data-item-id`, huella de remitente+asunto+hora |
| Remitente (fila) | `span[title*="@"]` | `[title*="@"]`, `[aria-label*="@"]` |
| Hora (fila) | `time[datetime]` | `title` con forma de fecha, texto corto con forma de fecha |
| Asunto (fila) | la linea cuyo `title` repite su texto | la primera linea que no es remitente, hora, boton ni avatar |
| Fragmento (fila) | la linea siguiente al asunto | ninguno (viaja vacio) |

Tres decisiones que conviene conocer:

- **El id del mensaje se deriva.** Outlook no deja en el DOM un id estable del
  mensaje (el de `UniqueMessageBody_N` es un indice de la vista), asi que la
  clave del cache es una huella de remitente + asunto + fecha + el principio del
  cuerpo.
- **`data-convid` es la conversacion, no el mensaje.** Si llega una respuesta,
  la fila es la misma conversacion con otra hora y otro fragmento: por eso la
  clave de la fila le suma la huella de esos dos datos, y el veredicto viejo no
  se reutiliza.
- **Sin direccion, la fila no se lee.** En Gmail la fila puede mostrar solo el
  nombre visible y se analiza igual; en Outlook la direccion esta en el `title`
  del nombre, asi que su falta delata que la fila no es un correo (encabezado de
  grupo como "Ayer") o que cambio el markup.

### Como diagnosticar

Igual que en Gmail: consola de la pestania de Outlook, filtrando por `[tero]`.
Los mensajes nombran a Outlook (`... en Outlook`, `... de la fila de Outlook`).
Si no aparece ningun banner, lo primero es buscar en el inspector un
`div[id^="UniqueMessageBody"]`: si no existe, cambio el contenedor del cuerpo y
todo lo demas depende de el. Si existe pero la tarjeta no lleva
`data-tero-estado`, fallo la regla de la tarjeta (no se encontro un remitente
cerca del cuerpo). Las filas llevan `data-tero-fila` con los mismos valores que
en Gmail.

## Demo end-to-end

1. `make seed && make api` en la raiz del repo.
2. Abrir las opciones de la extension y **Probar conexion**: tiene que
   responder la version y el respaldo semantico.
3. Abrir un correo cualquiera en Gmail. La primera vez aparece el aviso de
   privacidad: nada viaja al backend hasta apretar **Activar el analisis**.
4. Correo limpio: banner verde con "Se puede tratar como un correo normal."
5. Mandarse un correo de ataque: remitente de un dominio homografo de una
   contraparte sembrada (por ejemplo `pagos@quimica-delsur.com.ar` imitando a
   `quimicadelsur.com.ar`), asunto urgente y una URL en el cuerpo. El banner
   tiene que subir de nivel y el "Detalle del analisis" mostrar las capas 3 y 5
   encendidas.
6. Cache: cerrar y reabrir el mismo correo. El veredicto vuelve al instante
   sin nuevo pedido (TTL 30 minutos, `chrome.storage.session`).
7. Degradacion elegante: cortar la API (`Ctrl+C` al `make api`) y abrir otro
   correo. El banner muestra un gris neutro "No se pudo consultar a Tero." con
   **Reintentar** - nunca un color de la escala de riesgo, y Gmail sigue
   funcionando como si nada.
8. Lista del buzon: volver a la bandeja. Al segundo, las filas se llenan de
   marcas: punto translucido y sin numero en los `limpio`, punto de color con el
   riesgo en el resto. Pasar el mouse por una marca de color: el tooltip trae la
   consigna y la aclaracion de que es una lectura preliminar.
9. Preliminar contra definitivo: abrir el correo de ataque del paso 5. El banner
   puede dar un numero distinto del de la marca -analizo el cuerpo completo y no
   un fragmento de cien caracteres- y eso es lo esperado, no un bug.
10. Un solo viaje: en la pestania del service worker (`chrome://extensions` ->
    "service worker" -> Network) tiene que verse **un** `POST /api/analyze/lote`
    por pantalla de bandeja, no uno por correo.
11. El interruptor: apagar "Marcar el riesgo en la lista del buzon" y guardar.
    Sin recargar Gmail, las marcas desaparecen de la bandeja y no vuelve a salir
    ningun pedido del lote. Volver a encenderlo las trae de nuevo.

## Limitaciones conocidas

- **Outlook en la Web no se calibro contra una sesion real.** Ver la seccion
  "Outlook en la Web": las fixtures reproducen el patron conocido, y si Microsoft
  cambia el markup la extension deja de pintar sin romper la casilla. Si el
  cuerpo del mensaje se renderiza dentro de un iframe (vistas antiguas o
  ventanas emergentes), el content script no lo alcanza.
- **El DOM de Gmail puede cambiar.** Los selectores del mensaje abierto usan
  atributos semanticos (`data-message-id`, `span[email]`, `role="main"`) y no
  clases ofuscadas, y el parser devuelve null sin lanzar ante estructura
  desconocida, pero un cambio de markup de Google puede apagar la extension
  hasta ajustar `src/gmail/parser.ts`.
- **Los selectores de la vista de lista son los mas fragiles del proyecto**:
  dependen de clases ofuscadas (`tr.zA`, `span.bog`, `span.y2`) porque esa vista
  no expone nada semantico. Se calibraron contra un Gmail real en octubre de
  2026 -cincuenta filas de cincuenta, todas por el selector principal-, pero esa
  medicion es una foto de un dia: vale como evidencia de que hoy andan, no como
  garantia de que van a seguir andando. Ver
  la seccion "Marcado de la lista del buzon" para la tabla de fallbacks y como
  diagnosticarlos. Si dejan de andar, la lista simplemente no se marca: el banner
  del mensaje abierto sigue funcionando por su cuenta.
- **El veredicto de la lista es preliminar.** Se calcula con el fragmento de unos
  cien caracteres que Gmail muestra, no con el cuerpo. Es mas debil que el del
  mensaje abierto y puede diferir de el; el backend lo marca `preliminar: true` y
  el tooltip lo aclara.
- **`received_at` no se manda.** La extension no puede leer con confianza la
  fecha real de recepcion desde el DOM, asi que el backend analiza el correo
  como recibido "ahora": sobre correos viejos, la capa 4 (anomalias temporales)
  evalua la hora de lectura y no la de llegada.
- **«Tu respuesta» solo funciona con correos que ya estan en la bandeja.** La
  extension pide `buscar_en_bandeja` en `POST /api/analyze`: si el conector ya
  ingirio el correo abierto, el backend devuelve su veredicto guardado -el del
  panel, calculado con el correo completo- y su id, y los botones mandan la
  respuesta a `POST /api/messages/{id}/feedback` por el service worker (tipo
  `REPORTAR`). Si todavia no entro (la casilla no esta conectada, o el correo
  llego despues de la ultima sincronizacion), el veredicto es el efimero y los
  botones quedan deshabilitados con el motivo. El cruce es por remitente,
  asunto y casilla, porque la pagina no expone el Message-ID: dos correos del
  mismo remitente con el mismo asunto se resuelven por el mas reciente.
- **Anonimizacion client-side** como linea futura: hoy la PII se anonimiza en
  el servidor del tenant antes de la inferencia; correr ese paso en el propio
  navegador (WASM) haria que la PII cruda ni siquiera salga de la maquina.
