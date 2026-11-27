# Auditoria del prototipo

Revision del codigo contra lo que promete el informe de avance del 25 %, hecha
sobre el arbol en el commit `acbdc34`. Cada hallazgo lleva la evidencia que lo
sostiene y, cuando corresponde, el archivo y la linea. Lo que se corrigio en la
misma pasada esta marcado como tal; lo que quedo pendiente lleva la razon por la
que se dejo pendiente, que casi siempre es la misma: **tocar el motor mueve los
numeros de `docs/metricas.md`**, y eso es una decision del equipo, no del que
audita.

Resumen: el nucleo -motor, aislamiento, anonimizacion- esta solido y bien
argumentado. Los defectos encontrados no estan ahi, sino en el borde: la API
aceptaba configuracion invalida, el linter no pasaba, la capa API no tenia un
solo test, y **no existia ninguna forma de dar de alta un cliente sin volver a
sembrar la base**. Ese ultimo punto era el que separaba al proyecto de ser una
plataforma.

---

## 1. Lo que esta bien y conviene defender asi

No todo hallazgo es un defecto. Estas decisiones resisten una pregunta dificil y
vale la pena tenerlas identificadas antes de la exposicion.

| Decision | Por que resiste |
|---|---|
| **Puerta unica de acceso a datos** (`tenancy.py`) | El aislamiento no depende de que nadie se olvide un `where`. Es demostrable con un test legible, a diferencia de un filtro global implicito por eventos de SQLAlchemy |
| **Leer fila ajena == leer fila inexistente** | No filtra la existencia de datos de otro cliente por diferencia de respuesta. Es una decision de seguridad sutil que casi nunca se toma en un prototipo |
| **Test que recorre `TENANT_SCOPED_TABLES`** | Impide que el aislamiento se degrade en silencio al agregar entidades. Es la clase de test que paga solo |
| **Ponderar la fusion por confianza** | Una capa sin datos no vota, en lugar de meter un cero al promedio. Sin esto, un tenant recien conectado tendria todo en verde por falta de historial, que es el peor falso negativo posible |
| **Puntuar antes de perfilar** (`pipeline.ingest`) | Un correo no puede contribuir al contexto contra el cual se lo juzga. El comentario del metodo documenta el defecto anterior con su medicion; es material de defensa tal como esta |
| **Validar CUIT y CBU por digito verificador** | Un numero de remito de once digitos no es un CUIT. Anonimizar de mas degrada al clasificador, y esto acota el falso positivo |
| **Marcadores semanticos en vez de borrado** | `[CBU_1]` conserva la senal que la capa 5 necesita y oculta el valor. Es lo que permite que la privacidad no cueste deteccion |
| **`enabled_layers` desde el primer dia** | La ablacion mide el mismo camino de codigo que produccion. Agregarla despues habria requerido un camino distinto y ya no mediria lo mismo |
| **Fijar `SEED_REFERENCE` en el Makefile** | Sin eso, correr `make seed && make eval` otro dia da otro F1. El comentario del Makefile cuantifica la varianza; es exactamente la clase de detalle que un jurado premia |

---

## 2. Defectos corregidos en esta pasada

### 2.1. La API aceptaba umbrales desordenados y rompia la escala de riesgo

**Severidad: media.** `PUT /api/settings/thresholds` validaba que los tres
valores estuvieran entre 0 y 100, pero no que fueran crecientes.
`SignalFusion.level_for` evalua de mayor a menor y devuelve el primero que se
cumple:

```python
if risk >= critical:   return RiskLevel.CRITICAL
if risk >= risky:      return RiskLevel.RISKY
if risk >= suspicious: return RiskLevel.SUSPICIOUS
```

Con `critico = 10` y `sospechoso = 90`, **todo correo con riesgo mayor a 10 sale
critico** y los otros dos niveles dejan de existir. La interfaz ya lo validaba,
pero la validacion del navegador no es una garantia: cualquier cliente distinto
del propio -incluido `/docs`, que el informe promociona como explorable- podia
dejar al tenant con una escala rota y sin ningun aviso.

**Corregido.** Un `model_validator` en `ThresholdsIn` rechaza el orden invalido
con un mensaje en castellano. Test: `test_los_umbrales_desordenados_se_rechazan`.

### 2.2. `make lint` no pasaba, y por eso nadie lo miraba

**Severidad: baja, consecuencia alta.** `ruff check backend tests` reportaba
**74 errores** sobre el arbol limpio. Doce eran falsos positivos de `B008` sobre
la inyeccion de dependencias de FastAPI: la regla prohibe llamar funciones en los
valores por defecto de los argumentos, pero `Depends`, `Query` y `Header` no
producen un valor sino un marcador que el framework resuelve por request.

El problema de un linter que reporta errores que no lo son es que entrena a
ignorarlo, y detras de esos doce habia veintiuno reales: importaciones sin usar
en `ml/`, `eval/` y los tests, bloques de importacion desordenados, una variable
de bucle sin usar y dos cierres sobre variables de bucle.

**Corregido.** Se agrego `extend-immutable-calls` para las dependencias de
FastAPI en `pyproject.toml` y se limpio el resto. `ruff check backend tests` pasa
sin errores.

### 2.3. Cierre sobre variable de bucle en la particion del corpus

**Severidad: baja hoy, alta si alguien refactoriza.** En `ml/dataset.py`,
`fill_after` se define dentro del bucle y lee `positives` y `negatives` por
cierre. Hoy funciona porque se consume dentro de la misma iteracion, antes de que
las variables cambien. Si alguien la guardara en una lista para evaluarla
despues -un cambio razonable- todas las funciones verian el ultimo valor, y la
particion estratificada del corpus quedaria mal **en silencio**, produciendo
metricas invalidas sin ningun error.

**Corregido** ligando ambas por argumento por defecto, con el comentario que
explica por que.

### 2.4. `GET /api/tenants` hacia N+1 consultas

**Severidad: baja.** Para contar las casillas de cada cliente traia todas sus
filas a memoria, una consulta por cliente. Lo llama el conmutador de empresa en
cada carga de la interfaz.

**Corregido** con un unico `GROUP BY`.

### 2.5. CORS fijo al puerto 3000

**Severidad: baja, molestia alta.** El middleware aceptaba exactamente
`localhost:3000` y `127.0.0.1:3000`. Cuando el 3000 esta ocupado, Next arranca en
otro puerto y **toda la interfaz queda muerta** con un error de CORS en la
consola que no explica que paso. Es un escenario cotidiano y particularmente
cruel el dia de una exposicion.

**Corregido** con una expresion regular acotada a loopback, que sigue rechazando
cualquier origen remoto.

### 2.6. La capa API no tenia ni un test

**Severidad: media.** `test_engine`, `test_pii`, `test_tenancy`, `test_seed` y
`test_auditoria` cubren bien el nucleo, pero ninguno levantaba la aplicacion.
Todo lo que vive entre el motor y el navegador -resolucion del tenant,
serializacion, codigos de estado, validacion de entrada- estaba sin cubrir.

**Corregido parcialmente.** `tests/test_org_api.py` agrega 24 tests con
`TestClient` sobre la superficie nueva, incluidos los tres casos que importan:
que el aislamiento valga para las entidades nuevas, que el alta no pueda mentir
sobre su estado, y que declarar una contraparte efectivamente configure el motor.
**Queda pendiente** la misma cobertura sobre `/inbox`, `/dashboard` y `/analyze`.

### 2.7. No existia forma de dar de alta un cliente

**Severidad: alta.** Es el hallazgo principal y el que motivo el resto del
trabajo. Hasta esta pasada, la unica forma de crear una empresa era editar
`seed/specs.py` y correr `make seed`; la unica forma de agregar una casilla era
la misma. La Seccion 3.3 del informe pide un panel con "gestion de usuarios", y
la Seccion 3.5 describe a Diego, el tecnico de MSP que "prueba rapido, descarta
lo que no se instala en una tarde". Ninguno de los dos tenia como.

**Corregido.** Ver la Seccion 4.

---

## 3. Pendientes, con su razon

### 3.1. `is_high_value` es peso muerto en el motor

**Severidad: media. No se toco a proposito.**

`Mailbox.is_high_value` se declara en el esquema, se siembra en `specs.py` para
cinco personas, se devuelve por la API y se muestra en la interfaz con una
estrella. **Ninguna capa lo consume.** La busqueda es concluyente:

```
$ grep -rn "is_high_value" backend/
models_db.py:72          # declaracion
seed/generator.py:761    # escritura
seed/specs.py:29,115...  # datos
api/routes_org.py        # lectura para la interfaz
```

Es un problema conceptual y no solo de codigo muerto: el informe caracteriza al
BEC como fraude dirigido "a un directivo, un empleado o un proveedor", y el
propio buzon sintetico apunta sus ataques a las casillas de pagos y direccion.
Que el motor no sepa cuales son esas casillas significa que trata igual un pedido
de transferencia a la operadora de pagos que el mismo pedido a la casilla de
recepcion.

**Propuesta.** Un refuerzo de fusion `HIGH_VALUE_TARGET_SENSITIVE_REQUEST`, del
orden de +0,08, cuando el destinatario es una casilla critica y la capa 5 detecta
un pedido sensible. Es la forma que ya usa `fusion.py` para expresar
conjunciones, queda visible y auditable en el veredicto, y no requiere reentrenar
nada.

**Por que no se hizo.** Cambia el riesgo de los escenarios sembrados y por lo
tanto los numeros de `docs/metricas.md` y del informe. Es una decision del equipo
y hay que tomarla con `make eval` corrido antes y despues.

### 3.2. La retroalimentacion se guarda y no alimenta nada — RESUELTO, y abrio otra cosa

**Estado: corregido, con una correccion de seguridad encima.**

Lo que decia esta seccion dejo de ser cierto. La tabla `feedback` **si** la
consume el motor: `tenancy.sender_feedback()` la agrega por remitente y la capa
2 la usa (`layer2_graph.py`). Un remitente reportado suma una senal; uno
confirmado como legitimo apaga las senales de novedad del vinculo. Ademas
`retroalimentacion.reevaluar_remitente()` vuelve a puntuar los demas correos de
ese remitente para que el efecto sea inmediato.

El radio de ese efecto esta acotado por diseno y conviene decirlo: confirmar
como legitimo **no** blanquea el correo. Apaga la novedad del vinculo y nada
mas; las capas 1 (autenticacion), 3 (parecido de dominio) y 5 (semantica) lo
siguen evaluando. Un atacante que se blanquea a si mismo no se vuelve
invisible, se vuelve menos ruidoso.

**Pero cerrar el circuito abrio un agujero, y ese es el hallazgo que importa.**

Durante un tiempo la agregacion no miro **quien** habia dejado el feedback, ni
con que alcance, ni desde cuando. Un `lector` puede dejar feedback sobre los
correos de su propia casilla -lo cual esta bien: el empleado tiene que poder
reportar su propio correo-, pero esa confirmacion se agregaba por empresa. El
ataque completo:

> El atacante compromete la casilla de la persona de menor privilegio. Se manda
> un correo a si mismo. Aprieta "Es legitimo". Acaba de apagar las senales de
> novedad de su propio dominio **para toda la empresa**, al instante, sin
> aprobacion de nadie, sin vencimiento y sin forma de revertirlo: no habia
> `DELETE` de feedback en ningun lado.

**Corregido.** La asimetria entre acusar y absolver es ahora explicita:

- **Reportar** tiene efecto inmediato y lo puede hacer cualquiera. Acusar es
  barato: el costo de equivocarse es que Tero mire con mas atencion algo que
  estaba bien.
- **Confirmar como legitimo** nace con `scope="usuario"`: vale unicamente
  dentro de la casilla que la escribio. Blanquearse a uno mismo adentro de la
  casilla que ya se comprometio no da nada nuevo.
- El alcance de **empresa** lo decide quien tiene el rol para decidir por
  terceros: administrador o propietario.
- La confianza **vence a los 180 dias**. Una relacion comercial envejece y el
  dominio de un proveedor que cerro lo puede recomprar cualquiera; una lista
  blanca perpetua es deuda de seguridad que crece sola.
- **Se puede revocar** (`DELETE /api/feedback/{id}`), y revocar vuelve a
  puntuar los correos de ese remitente. La fila no se borra: queda con su
  `revoked_at`, porque el registro de que alguien confirmo a un impostor es la
  senal que sirve despues.

La migracion `0003` deja las filas preexistentes en `scope="usuario"`, que es
el valor seguro: si alguna fue parte de un abuso, pierde el alcance de empresa
en cuanto se aplica. Se prefiere eso a conservar un permiso que nunca se otorgo
de forma explicita.

**Lo que sigue abierto** y esta descripto en `docs/propuesta/circuito-de-correccion.md`:
la confianza no se invalida sola cuando un correo de un remitente confiable
falla DMARC; no hay limite de tasa sobre las confirmaciones; no hay pantalla
que muestre la confianza vigente ni la reincidencia que `higiene.py` ya
detecta; y el alcance por dominio entero -que seria el vector BEC servido en
bandeja- no se ofrece, que por ahora es la decision correcta.

### 3.3. La API no tiene autenticacion, y ahora crea clientes — RESUELTO

**Estado: corregido.** Se implemento exactamente la correccion que proponia esta
seccion: `resolve_tenant_id` se reemplazo por `get_current_user`, el tenant sale
de la sesion, y el borrado de la empresa exige rol propietario.

Lo que hay hoy: login con contrasena (argon2id, `seguridad.py`), sesiones con
token opaco cuyo hash es lo unico que vive en la base (revocables en el acto:
logout, suspension de la cuenta, cambio de contrasena, baja de la empresa),
invitaciones por link de un solo uso -el prototipo no envia correo, asi que el
link lo comparte quien administra-, y roles aplicados endpoint por endpoint con
un test guardian que recorre todas las rutas y falla si aparece una sin regla.

Quedan dos simplificaciones **declaradas**, no olvidadas: el token vive en
`localStorage` (en produccion iria en cookie `httpOnly` con CSRF), y el modo demo
`AP_DEMO_MODE` -apagado por defecto y denunciado por `warn_if_insecure()`- revive
el conmutador de empresas sin login para la exposicion.

### 3.4. La bandeja no pagina de verdad

**Severidad: baja hoy.** `GET /api/inbox` trae **todas** las filas visibles,
serializa todas, filtra por nivel en Python y recien despues aplica `limit`. Con
43 correos no se nota. Con una casilla real de noventa dias, si.

Ademas puntua todo lo pendiente en cada request, lo que hace que la primera carga
despues de sembrar tarde decenas de segundos. Ya esta mitigado -`score_pending`
confirma de a un mensaje para no bloquear la base- pero la mitigacion trata el
sintoma.

**Propuesta.** Filtro por nivel en SQL uniendo con `verdicts`, paginacion por
cursor sobre `received_at`, y mover la puntuacion pendiente a una tarea disparada
por la ingesta en lugar de por la lectura.

### 3.5. Los tipos del frontend se mantienen a mano

**Severidad: baja, ya se manifesto.** `lib/types.ts` declara en su comentario que
los esquemas "son pocos y estables". En esta misma pasada se desincronizaron:
`MailboxInfo` no tenia `id`, asi que la interfaz no podia editar ni borrar una
casilla aunque la API lo permitiera.

**Propuesta.** Generar `types.ts` desde el OpenAPI que FastAPI ya publica, con un
paso en `make dev`. Es media hora de trabajo y elimina una clase entera de
errores que solo aparecen en tiempo de ejecucion.

### 3.6. No hay migraciones de esquema — RESUELTO

**Estado: corregido.** Se introdujo Alembic
(`backend/antiphishing/migrations/`), y no por prolijidad: la entrega de
autenticacion agrega columnas a **tablas existentes** (`users`,
`tenant_profiles`), que es justo lo que `create_all()` no sabe hacer. El truco de
esquivarlo con tablas nuevas ya se habia usado una vez y no se podia usar dos.

El lifespan corre `alembic upgrade head` despues de `create_all()`, asi que una
base sembrada antes de esta entrega se actualiza sola al arrancar la API —
verificado sobre la base de desarrollo del equipo, con 3.200 correos reales
adentro. Las revisiones estan escritas con guardas de idempotencia (miran
`PRAGMA table_info` antes de agregar) porque sobre una base nueva las columnas ya
existen: las creo `create_all()` desde los modelos.

### 3.7. `NEXT_PUBLIC_API_URL` queda congelada en el build

**Severidad: baja.** `next.config.mjs` la inyecta por el bloque `env`, cuyo
comentario dice que es "para que el despliegue pueda apuntar a otro host sin
recompilar". Es exactamente al reves: `env` la **inlinea en tiempo de build**, de
modo que `next start` no puede apuntar a otro host sin volver a compilar. Las
variables con prefijo `NEXT_PUBLIC_` ya llegan al cliente sin ese bloque.

**Propuesta.** Borrar el bloque `env` y dejar el `process.env.NEXT_PUBLIC_API_URL`
que `lib/api.ts` ya lee. O, si se quiere configuracion en tiempo de ejecucion de
verdad, exponerla por un endpoint de la propia API.

### 3.8. Otros, menores

| Hallazgo | Severidad | Nota |
|---|---|---|
| `Verdict.tenant_id` no declara clave foranea contra `tenants` | baja | El resto de las tablas tampoco; por eso el borrado de empresa recorre `TENANT_SCOPED_TABLES` en vez de confiar en la cascada |
| `resolve_tenant_id` cae al primer tenant si falta el header | baja | Comodo para `/docs`, riesgoso con varias empresas: un cliente mal configurado escribe sobre la empresa equivocada en lugar de fallar |
| `Mailbox` no tiene `created_at` ni baja logica | baja | Quitar una casilla es un borrado fisico; el historial de correo se conserva, pero no queda registro de cuando se la dejo de vigilar |
| La lista de feriados esta embebida y es aproximada | baja | Ya documentado en el README. Correcto priorizar que la demo corra sin red |
| Interfaz pensada de 768 px para arriba | baja | Ya documentado. Vale la pena notar que la pantalla que mas se leeria en telefono es justamente la alerta al usuario final |

---

## 4. Lo que se construyo sobre la auditoria

El hallazgo 2.7 -no habia forma de dar de alta un cliente- se corrigio con una
capa de organizacion completa. Lo que sigue documenta las decisiones de diseno,
que son las que hay que poder defender.

### 4.1. El alta guiada se deriva de los datos, no de un casillero

El estado de cada paso se calcula preguntandole a la base -¿hay casillas?, ¿hay
contrapartes?, ¿ingreso algun correo?- en lugar de leer una bandera que alguien
marco. Si se borran todas las casillas, el paso vuelve a estar pendiente.

La razon es que un checklist que puede decir "listo" sobre algo que no esta hecho
es la forma mas eficiente de que un cliente **crea que esta protegido y no lo
este**, y en un alta autoasistida no hay nadie del otro lado para desmentirlo.
Test: `test_el_checklist_del_alta_se_deriva_de_los_datos`.

### 4.2. Declarar contrapartes es configurar el motor

Es el paso 3 del alta y responde al **arranque en frio**, que es el problema real
de una PyME que se conecta hoy. Las capas 2 y 3 comparan contra lo que el tenant
ya vio, y una empresa recien conectada no vio nada: `quimlcadelsur.com.ar` solo
es sospechoso si el sistema sabe que existe `quimicadelsur.com.ar`.

Lo declarado entra a `SqlTenantKnowledge` por tres vias, todas **estrictamente
aditivas**: los dominios se suman al conjunto de referencia de la capa 3 y a los
dominios conocidos de la capa 2, y el contacto declarado se registra como nombre
visible legitimo de su direccion.

Que sea aditivo importa para la defensa: **un tenant que no declara nada se
comporta exactamente igual que antes**, y el buzon sintetico no declara nada, asi
que los numeros de `docs/metricas.md` siguen siendo comparables. Se verifico
corriendo la suite completa antes y despues.

Ademas, el paso no arranca en blanco: `GET /api/counterparties/suggestions`
deriva del historial ya ingerido los dominios externos que le escriben a la
empresa y todavia no estan declarados, ordenados por volumen. Sobre el tenant
sembrado propone `arriba.com.ar` (63 correos), `pampalogistica.com.ar` (53),
`supermercadosmirasol.com.ar` (50) y `bancodelplata.com.ar` (38). Convierte el
paso mas tedioso del alta -escribir diez proveedores a mano- en confirmar una
lista que la plataforma ya dedujo.

### 4.3. Casilla y cuenta son cosas distintas

Una **casilla** es una direccion vigilada: el motor evalua lo que le llega. Una
**cuenta** es una persona que entra al panel. Se confunden porque en una PyME
chica suelen ser la misma persona, pero Diego, el tecnico de MSP de la Seccion
3.5, administra treinta clientes y no tiene casilla en ninguno.

Por eso son dos pantallas y dos tablas. La de cuentas ya **habilita el inicio de
sesion**: una cuenta nace sin contrasena y no puede entrar hasta que acepte una
invitacion. Como el prototipo no envia correo, la invitacion es un **link con
token de un solo uso** que el administrador copia y comparte por el canal que
quiera, en lugar de un boton de "enviar invitacion" que no enviaria nada y
dejaria a alguien creyendo que dio un acceso que nunca llego.

Las dos tablas ademas se vinculan: `User.mailbox_id` dice cual es *su* casilla, y
ese vinculo es el que le permite a un empleado ver sus propios correos completos
aunque la politica de visibilidad tape el resto del panel (ver
[`arquitectura.md`](arquitectura.md) 2.11). Diego, el tecnico del MSP, no tiene
casilla y queda en `None`: el modelo lo contempla sin casos especiales.

### 4.4. El perfil de sensibilidad traduce los umbrales a una decision de negocio

Ajustes tiene dos niveles de control sobre lo mismo: tres perfiles
-conservador, equilibrado, estricto- y los tres umbrales numericos.

El destinatario del primero es Martin, el socio gerente de la Seccion 3.5, que
"delega lo tecnico". Pedirle que elija un numero entre 0 y 100 para "sospechoso"
es pedirle una decision que no tiene como tomar; preguntarle si prefiere que le
avisen de mas o de menos es una decision de negocio que si puede tomar. Mover los
umbrales a mano deja el perfil en "personalizado" en lugar de seguir diciendo que
es el equilibrado con otros numeros.

### 4.5. El borrado de empresa recorre el registro de tablas

`DELETE /api/tenant` no confia en la cascada de la base: recorre
`TENANT_SCOPED_TABLES`, la misma tupla que usa el test de aislamiento. La cascada
solo alcanza a las tablas que declaran clave foranea contra `tenants`, y varias
-perfiles de remitente, aristas del grafo, auditoria- llevan `tenant_id` sin
foranea. Con cascada sola quedarian filas huerfanas con el historial de un cliente
borrado, que es justo lo que una politica de conservacion no puede permitir.

Usar el registro que ya existe significa ademas que **una tabla nueva queda
cubierta por el borrado el mismo dia que se agrega**. Test:
`test_borrar_la_empresa_exige_el_nombre_exacto_y_no_deja_huerfanos`.

Ese mismo registro es el que hizo mudar el token de Gmail a la base
(`ConnectorState.token_blob`, cifrado con la clave del tenant): mientras vivia en
un archivo bajo `data/gmail_tokens/`, borrar la empresa lo dejaba huerfano en el
disco. Un token de lectura de una casilla real sobreviviendo a la baja del
cliente es exactamente lo que una politica de conservacion no puede permitir.

### 4.6. La politica de conservacion ahora se ejecuta

`TenantProfile.retention_days` se declaraba en el alta citando la Ley 25.326, se
guardaba, se mostraba en pantalla... y **nada la aplicaba**. Era una politica de
conservacion sin purga detras: la pantalla prometia un plazo que el sistema no
cumplia.

`retencion.py` lo implementa. Corre al arrancar la API y a demanda por CLI
(`python -m antiphishing.cli purgar [--dry-run]`, el gancho para un cron), borra
los `Message` vencidos de cada tenant segun **su** plazo, y deja constancia en la
auditoria con el conteo. `Verdict` y `Feedback` caen por cascada de clave
foranea; los agregados (`SenderProfileRow`, `RelationshipRow`) se conservan a
proposito y esta documentado por que: son estadistica derivada -conteos,
histogramas, formas de firma-, no contenido. Borrarlos degradaria las capas 1 y 2
sin devolverle privacidad a nadie, porque el texto del correo ya no existe.

---

## 5. Estado de verificacion

```bash
ruff check backend tests     # sin errores
pytest -q                    # 197 pasan (151 previos + 46 nuevos)
cd frontend && npm run build # sin errores de tipos
cd extension && npx vitest run   # 8 pasan (parser del DOM de Gmail y banner)
```

Los 46 tests nuevos cubren la entrega de autenticacion y privacidad:
`test_auth_api.py` (login, revocacion, invitaciones, modo demo),
`test_roles_api.py` (matriz de roles y el guardian de rutas),
`test_visibilidad_contenido.py` (los tres niveles, la casilla propia y el
break-glass auditado), `test_retencion.py`, `test_gmail_web.py` (flujo OAuth del
panel, sin salir a la red) y `test_analyze_extension.py`.

Dos hallazgos de esta pasada que conviene registrar, porque los encontraron los
tests y no la lectura:

1. **El guardian de rutas pasaba en vacio.** Su primera version recorria
   `app.routes`, que en esta version de FastAPI **no aplana los routers
   incluidos**: veia cuatro rutas del propio app y ningun endpoint. Un test cuyo
   proposito es detectar endpoints sin proteccion no detectaba ninguno. Ahora
   entra a los routers por `original_router` -48 rutas- y ademas se
   autoverifica: si el recorrido encuentra menos de 35 rutas, falla por eso solo.
2. **`declare` dejaba el conector en "desconectado".** El `status` de una fila
   recien construida es `None`, no el `"desconectado"` del modelo: ese default es
   de columna y la base lo aplica en el INSERT. La condicion que lo comparaba
   nunca daba verdadera, asi que declarar una casilla por primera vez no marcaba
   "pendiente de autorizacion" y el paso 4 del alta parecia no haber hecho nada.

El recorrido del alta se probo de punta a punta en el navegador: crear la
empresa, importar casillas con una linea intencionalmente rota, declarar una
contraparte, anotar el conector, elegir sensibilidad estricta y cerrar con la
confirmacion de tratamiento de datos. La empresa nueva aparece en el conmutador y
la cinta de alta incompleta senala correctamente el unico paso que falta -no
ingreso ningun correo todavia-, que es la prueba de que el checklist lee la base
y no una bandera.
