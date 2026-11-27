# Tero

**Plataforma antiphishing con arquitectura de IA multicapa para PyMEs.**
Prototipo funcional del Proyecto Final de Ingeniería — **Pedaccio, Facundo** y
**Prados, Ignacio** · Ingeniería Informática, UADE · Tutor: Farias, Pablo Lionel.

Detecta phishing y *Business Email Compromise* sobre correo corporativo mediante
un motor de cinco capas, con anonimización de información personal previa a toda
inferencia y aislamiento lógico multi-tenant.

> **Por qué Tero.** El tero vigila el campo y grita apenas alguien se acerca,
> antes de que pase nada. Es la misma promesa del producto: la Sección 2.1.2 del
> informe documenta que la mediana entre recibir un correo malicioso y hacer clic
> es **menor a un minuto**, así que avisar después no sirve de nada. El nombre
> también ancla el proyecto donde está su mercado: el tero es un pájaro del
> Río de la Plata, y el alcance es la PyME argentina.

---

## Puesta en marcha

Requiere Python ≥ 3.13, [uv](https://docs.astral.sh/uv/) y Node ≥ 20.

```bash
make setup        # entorno e instalación base (sin torch)
make seed         # buzón sintético determinista: 2 clientes, ~3.200 correos
make api          # API en http://localhost:8000/docs
```

Con eso ya hay demo: `make demo` recorre los escenarios en la terminal.

Para la capa semántica con transformer y la interfaz web:

```bash
make setup-beto     # agrega torch + transformers
make dataset        # descarga SpaPhish desde Mendeley (verifica SHA-256)
make train          # baseline (~30 s) y luego BETO (~10 min en Apple Silicon)
make eval           # docs/metricas.md + docs/metricas.json
cd frontend && npm install
make dev            # API + interfaz en http://localhost:3000
```

`make help` lista todos los comandos.

---

## Qué hace

```
Gmail / buzón sintético
        │
        ▼
Preprocesamiento MIME  →  Anonimización de PII  ─────┐
        │                 (CBU, CUIT, tarjetas,      │  mapa cifrado con clave
        │                  teléfonos, nombres)       │  derivada del tenant
        ▼                                            ▼
┌──────────────────────────────────────────┐   solo el texto anonimizado
│  Motor multicapa                         │   puede salir del perímetro
│  1 · Conductual del remitente            │
│  2 · Grafo de relaciones                 │
│  3 · Dominios homográficos               │
│  4 · Anomalías temporales                │
│  5 · Semántica de intención (BETO)       │
└──────────────────────────────────────────┘
        │
        ▼
Fusión ponderada por confianza + refuerzos de interacción
        │
        ▼
Alerta explicada en castellano  ·  Panel de administración
```

### Las cinco capas

| Capa | Qué mide | Qué detecta que las demás no |
|---|---|---|
| **1 · Conductual** | Desvío del remitente respecto de su propio historial: horarios, cliente de correo, firma, `Reply-To`, silencio previo | **Cuenta legítima comprometida**: el remitente y el dominio son reales y la autenticación aprueba; sólo cambia el comportamiento |
| **2 · Grafo** | Novedad y fragilidad del vínculo remitente↔casilla: primer contacto, reciprocidad, cuántas personas de la empresa alcanza | Contraparte desconocida que apunta a una sola víctima |
| **3 · Homográfico** | Parecido del dominio y del nombre visible con algo legítimo: homoglifos Unicode, distancia de edición, sustitución de sufijo, prefijo de marca | **Suplantación del nombre visible**, el único vector que SPF, DKIM y DMARC no alcanzan |
| **4 · Temporal** | Ritmo del *tenant*: hora inusual, feriados, desfasaje del header `Date`, ráfagas | Envíos en momentos en que no hay nadie para verificar |
| **5 · Semántica** | Intención del texto y adjuntos: urgencia artificial, suplantación de autoridad, cambio de datos bancarios, más las 5 dimensiones de persuasión de Ferreira | Qué pide el mensaje y con qué resorte psicológico lo pide |

## Documentación

| Documento | Para qué |
|---|---|
| [`docs/como-funciona.md`](docs/como-funciona.md) | **Empezá acá.** Cómo funciona todo: el recorrido del dato, cada capa con ejemplos, la fusión con un caso resuelto, y cómo verificar cada afirmación |
| [`docs/bitacora.md`](docs/bitacora.md) | Qué se construyó, en qué orden, y los 15 defectos que aparecieron con lo que enseñan. Material de defensa |
| [`docs/arquitectura.md`](docs/arquitectura.md) | Correspondencia con la Figura 1 del informe y las decisiones que se apartan de él, con su justificación |
| [`docs/auditoria.md`](docs/auditoria.md) | Revisión del código contra lo que promete el informe: qué resiste, qué se corrigió y qué queda pendiente con su razón |
| [`docs/guion-demo.md`](docs/guion-demo.md) | Guión de la exposición, doce minutos, con redes de seguridad por si algo falla en vivo |
| `docs/metricas.md` | Números. Lo genera `make eval`, no se edita a mano |

---

## Por qué la autenticación estándar no alcanza

El buzón sintético incluye **ataques que aprueban SPF, DKIM y DMARC**, porque es
la evidencia concreta de lo que argumenta la Sección 2.1.3 del informe:

| Escenario | Autenticación | Qué lo delata |
|---|---|---|
| `bec_display_name_gerente` | ✅ ✅ ✅ | El correo sale de una cuenta de Gmail **real**. El engaño es el nombre visible (capa 3) sobre un primer contacto (capa 2) |
| `cuenta_comprometida` | ✅ ✅ ✅ | Sale de la cuenta **verdadera** del proveedor, tomada por un tercero. Sólo el desvío conductual (capa 1) y la hora (capa 4) lo muestran |
| `homoglifo_cirilico_interno` | ✅ ✅ ✅ | El dominio propio escrito con una «а» cirílica (capa 3) |

---

## Alta de un cliente

La plataforma se administra desde la interfaz, sin tocar el código ni volver a
sembrar la base. `/onboarding` es un asistente de seis pasos:

| Paso | Qué configura | Qué gana la detección |
|---|---|---|
| **1 · La empresa** | Nombre, dominios propios, CUIT, rubro, horario laboral | Los dominios propios son la referencia de la capa 3; el horario alimenta la capa 4 |
| **2 · A quién protege** | Casillas del equipo, con importación pegando la lista | Cada casilla es una relación que la capa 2 observa: un proveedor real habla con varias personas, un impostor apunta a una sola |
| **3 · Con quién opera** | Proveedores, clientes, bancos y organismos | **Resuelve el arranque en frío**: le da a la capa 3 dominios contra los cuales medir parecidos desde el primer correo, sin esperar 90 días de tráfico |
| **4 · De dónde llega el correo** | Gmail o buzón de ejemplo | Autoriza Gmail con un botón (flujo OAuth web completo) y deja asentada la casilla. `make gmail-auth` queda como alternativa headless |
| **5 · Cuánto avisar** | Perfil de sensibilidad y política interna de pagos | Traduce los tres umbrales a una decisión que un socio gerente puede tomar |
| **6 · Datos personales** | Responsable, conservación y confirmación de tratamiento | Lo que la Ley 25.326 espera declarado |

**El estado de cada paso se deriva de los datos, no de un casillero marcado.** Si
se borran todas las casillas, el paso vuelve a estar pendiente. Un checklist que
puede decir «listo» sobre algo que no está hecho es la forma más eficiente de que
un cliente crea que está protegido y no lo esté.

El paso 3 no arranca en blanco: propone los dominios externos que ya le escriben
a la empresa, ordenados por volumen, deducidos del historial ya ingerido.

Después del alta, cada cosa vive en su pantalla: **Empresa** (datos, avisos,
privacidad y baja), **Equipo** (casillas vigiladas), **Cuentas** (quién
administra) y **Contexto** (contrapartes declaradas).

> **Casilla y cuenta no son lo mismo.** Una casilla es una dirección *vigilada*;
> una cuenta es una persona que *entra* al panel. En una PyME chica suelen
> coincidir, pero el técnico del MSP administra treinta clientes y no tiene
> casilla en ninguno. Las cuentas **no habilitan un inicio de sesión**: el
> prototipo no tiene autenticación, y la pantalla lo dice con todas las letras.

---

## Privacidad

Cinco propiedades verificables, no declarativas:

1. **Anonimización previa a toda inferencia.** El texto que evalúa la capa 5, y el
   que eventualmente viaja al modelo remoto, es la salida de
   `preprocess/pii.py`. `ml/contrast.py` recibe el texto anonimizado *por firma
   de método*: no tiene acceso al correo, ni a la sesión, ni a la bóveda.
2. **Marcadores semánticos, no borrado.** Un CBU se vuelve `[CBU_1]`: el marcador
   conserva la señal que la capa semántica necesita y oculta el valor.
3. **Validación real de identificadores.** CUIT y CBU por dígito verificador,
   tarjetas por Luhn. Un número de remito de once dígitos no es un CUIT.
4. **Clave de cifrado derivada por tenant** (HKDF sobre la clave maestra + el id
   del cliente). No hay una sola clave que abra todos los buzones.
5. **Se entrena sobre texto anonimizado**, el mismo que se ve en inferencia. Lo
   contrario sería un desajuste entre entrenamiento y servicio.

Verificable con `pytest tests/test_pii.py` y en la pantalla **Privacidad**, que
muestra original y anonimizado lado a lado.

---

## Aislamiento multi-tenant

Toda tabla lleva `tenant_id` indexado, y **el único acceso es `TenantScope`**, que
inyecta el filtro en cada consulta y valida la pertenencia de cada fila que
escribe.

Leer una fila de otro cliente devuelve exactamente lo mismo que leer una
inexistente: los dos casos son indistinguibles a propósito, para no filtrar la
existencia de datos ajenos por diferencia de respuesta.

```bash
pytest tests/test_tenancy.py -v
```

Incluye un test que recorre todas las tablas multi-tenant y falla si alguna nueva
no declara ni indexa `tenant_id`, para que el aislamiento no se degrade en
silencio al agregar entidades.

---

## Conjuntos de datos

| Conjunto | Origen | Volumen | Uso |
|---|---|---|---|
| **SpaPhish** | [Mendeley Data](https://data.mendeley.com/datasets/hz2d6gz7pc/4), DOI `10.17632/hz2d6gz7pc.4`, CC BY 4.0 | 1.395 correos en español (731 phishing / 664 legítimos), 47 variables | Ajuste y evaluación de la capa 5 |
| **Buzón sintético** | Generado (`make seed`), semilla 42 | ~3.200 correos, 2 clientes, 90 días de historial, 24 escenarios con ground truth | Evaluación del motor completo |

SpaPhish trae, además del label binario, las **cinco dimensiones de persuasión de
Ferreira, Coventry y Lenzini (2015)** anotadas por tres expertos con adjudicación
de un cuarto. El modelo aprende ambas cosas a la vez, y eso es lo que permite que
la alerta explique *por qué* funciona el engaño y no sólo que es sospechoso.

Citar el corpus como:

> BUSTIO-MARTÍNEZ, Lázaro, *et al.* SpaPhish: A Spanish Dataset for Phishing and
> Psychological Pattern Detection. Mendeley Data, v4, 2026. DOI
> 10.17632/hz2d6gz7pc.4. Licencia CC BY 4.0.

---

## Conector Gmail

El camino principal es **desde el panel**: el paso 4 del alta (y la pantalla de
Ajustes) tienen un botón *Conectar Gmail* que abre el consentimiento de Google y
vuelve con la casilla autorizada, más *Sincronizar ahora* y *Desconectar*. No
hace falta terminal.

Preparación en Google Cloud Console, una sola vez:

1. Crear un proyecto y habilitar la **API de Gmail**.
2. Configurar la pantalla de consentimiento (**Externo**, en modo *Testing*) y
   agregar como usuario de prueba la casilla que se va a conectar.
3. Crear credenciales *ID de cliente de OAuth* de tipo **Aplicación web**.
4. Registrar como URI de redirección autorizada, **exactamente**:
   `http://localhost:8000/api/connectors/gmail/callback`
   (es el error más común del flujo: si no coincide carácter por carácter,
   Google responde `redirect_uri_mismatch`).
5. Descargar el JSON y guardarlo como `credentials_web.json` en la raíz.

Variables relacionadas: `AP_GMAIL_WEB_CREDENTIALS_PATH`, `AP_GMAIL_REDIRECT_URI`,
`AP_FRONTEND_URL` (a dónde vuelve el navegador) y
`AP_GMAIL_SYNC_INTERVAL_MINUTES` (sincronización automática; `0` = apagada, que
es el default para que ni los tests ni `make api` salgan a Google por sorpresa).

**Alternativa por línea de comandos**, que sigue funcionando y no necesita el
cliente web (sirve headless, con credenciales de *Aplicación de escritorio* en
`credentials.json`):

```bash
make setup-gmail
make gmail-auth     # flujo OAuth de loopback, una vez por casilla
make gmail-sync     # ingesta incremental por historyId
```

Los dos caminos escriben el token en el mismo lugar y son intercambiables.

**Postura de seguridad.** El alcance por defecto es `gmail.readonly`: el conector
lee y no puede modificar nada. Escribir etiquetas sobre la casilla real exige dos
acciones deliberadas —poner `AP_GMAIL_ENABLE_LABELS=true` **y** volver a autorizar
con alcance `gmail.modify`—, porque el resultado es una escritura en el buzón real
de una persona y eso no debe poder ocurrir por un valor de configuración olvidado.
El token OAuth se guarda **cifrado con la clave derivada del tenant**, en
`connector_state.token_blob`: al vivir en la base, la baja de la empresa se lo
lleva con todo lo demás (antes quedaba huérfano en un archivo del disco). Un
token que hubiera quedado del camino viejo se migra solo al primer uso.

**Limitación conocida.** Una app en modo *Testing* pierde sus *refresh tokens* a
los 7 días: si la demo es más tarde, hay que reconectar (dos clics desde
Ajustes). Con una cuenta de Google Workspace se puede configurar la app como
**Interna** y ese límite desaparece.

---

## Estructura

```
backend/antiphishing/
├── main.py  config.py  db.py  models_db.py  tenancy.py  pipeline.py
├── calendar_ar.py  profiling.py  persistence.py  textutil.py  cli.py
├── seguridad.py  retencion.py    (hash argon2 + tokens · purga por conservación)
├── ingest/       base (protocolo) · gmail · gmail_web (OAuth del panel) · synthetic
├── preprocess/   mime · pii
├── engine/       contracts · layer1..layer5 · fusion · explain · multilayer
├── ml/           lexicon · dataset · train_baseline · train_beto · infer · contrast
├── api/          deps · schemas · serializers · routes_auth · routes_inbox
│                 routes_admin · routes_org · routes_connectors
├── migrations/   Alembic (versiones del esquema)
├── seed/         specs · attacks · generator
└── eval/         evaluate
frontend/src/
├── app/          bandeja · mensaje · panel · analizar · privacidad · login
│                 invitacion · onboarding · empresa · equipo · cuentas
│                 contexto · ajustes
├── components/   Shell · SesionProvider · ui (sistema de componentes)
└── lib/          api · types · riesgo (escala de color y formato)
extension/        extensión de Chrome (MV3): banner de alerta dentro de Gmail
docs/             auditoria.md · arquitectura.md · como-funciona.md · metricas.md (generado)
tests/            test_pii · test_tenancy · test_seed · test_engine · test_org_api
                  test_auth_api · test_roles_api · test_visibilidad_contenido
                  test_retencion · test_gmail_web · test_analyze_extension
```

---

## Limitaciones conocidas

Están acá y no escondidas porque son parte honesta del estado del prototipo.

1. **La sesión vive en `localStorage`, no en una cookie `httpOnly`.** La API ya
   tiene autenticación real —login con contraseña (argon2id), sesiones revocables
   y roles aplicados endpoint por endpoint— y el tenant sale de la sesión, no de
   un header que elige el cliente. Lo que queda simplificado es *dónde guarda el
   token el navegador*: en producción iría en una cookie `httpOnly` con
   protección CSRF; acá es `localStorage`, con lo cual un XSS en el panel podría
   robarlo. Queda además el **modo demo** (`AP_DEMO_MODE`, apagado por defecto),
   que revive el conmutador de empresas sin login para la exposición: es una
   puerta trasera deliberada, y `warn_if_insecure()` la denuncia al arrancar.
2. **El buzón sintético lo diseñó el mismo equipo que el motor.** Las cifras sobre
   él prueban que el sistema hace lo que se propuso, no estiman su desempeño
   frente a ataques reales no vistos.
3. **Las métricas de SpaPhish miden sólo la capa 5.** No hay corpus público con el
   contexto organizacional que necesitan las capas 1, 2 y 4.
4. **No hay conectores fuera de Gmail** (Microsoft 365, IMAP genérico, Postfix,
   Zimbra), ni endpoint de ingesta por reenvío, ni meta-clasificador entrenado
   para la fusión, ni despliegue en producción. Una PyME sin Gmail hoy solo puede
   entrar por archivos `.eml` desde la línea de comandos o por la extensión de
   Chrome, que analiza el correo abierto sin necesitar ningún conector. El
   informe ubica el resto como líneas de extensión.
5. **La retroalimentación se registra pero todavía no reentrena nada.** Reportar,
   ignorar o marcar como legítimo queda asentado en la tabla `feedback` y en la
   auditoría; ningún componente la consume aún. [`docs/auditoria.md`](docs/auditoria.md)
   propone las tres formas de cerrar ese circuito, por orden de costo.
6. **`Mailbox.is_high_value` no lo usa ninguna capa.** Se declara, se siembra y se
   muestra, pero el motor trata igual un pedido de transferencia a la operadora de
   pagos que a la casilla de recepción. La propuesta —un refuerzo de fusión— está
   en la auditoría; no se aplicó porque mueve los números de `docs/metricas.md`.
7. **La lista de feriados argentinos está embebida y es aproximada** (no incluye
   puentes turísticos ni el corrimiento de los trasladables). Se prefirió una
   lista local a un servicio externo para que la demo funcione sin red.
8. **La interfaz está pensada de 768 px de ancho para arriba** — proyector,
   notebook y tablet, que son los escenarios de una exposición. En pantalla de
   teléfono la barra lateral es de ancho fijo y el contenido queda estrangulado.
   Se dejó así a propósito: agregar navegación móvil es código nuevo sin uso
   previsto en esta entrega.

---

## Comandos

| Comando | Qué hace |
|---|---|
| `make setup` | Entorno e instalación base |
| `make dataset` | Descarga SpaPhish y verifica el hash |
| `make seed` | Genera el buzón sintético |
| `make train` | Entrena baseline y BETO |
| `make eval` | Métricas, ablación y latencias → `docs/metricas.md` |
| `make dev` | API + interfaz web |
| `make demo` | Recorre los escenarios en la terminal |
| `make test` | Suite de tests |
| `make reset` | Borra la base y el buzón (los modelos quedan) |
