# Puesta en marcha real: Loybox

Guia del entorno con **correo real** de una empresa, para la demo de la
presentacion. Vive aparte del buzon sintetico: base propia
(`data/loybox.db`), clave maestra propia (`.env.loybox`, no versionada) y
ninguna mezcla con los datos que sostienen las metricas del informe.

Por que separado: la clave maestra deriva por HKDF las claves con las que se
cifran los mapas de PII, asi que cambiarla vuelve **ilegibles** los mapas ya
guardados. El buzon sembrado se cifro con la clave publica de desarrollo, y el
correo real no puede usar esa clave. Dos claves distintas, dos bases distintas.

---

## 1. Lo que hay que hacer en Google Cloud (una sola vez)

Requiere la cuenta de Google de la empresa; no se puede automatizar.

1. Crear un proyecto en [Google Cloud Console](https://console.cloud.google.com/)
   y habilitar la **API de Gmail**.
2. Pantalla de consentimiento OAuth: con Workspace pago, elegir **Interna**.
   Es mejor que "Externa en modo Testing" por una razon concreta: en modo
   Testing Google invalida los *refresh tokens* a los **7 dias**, y una demo
   preparada con una semana de anticipacion aparece desconectada el dia de la
   presentacion. Interna no tiene ese limite y tampoco muestra la pantalla de
   "app no verificada".
3. Credenciales -> *Crear credenciales* -> **ID de cliente de OAuth** -> tipo
   **Aplicacion web**.
4. En *URI de redireccion autorizados*, agregar **exactamente**:

   ```
   http://localhost:8000/api/connectors/gmail/callback
   ```

   Si no coincide caracter por caracter, Google responde
   `redirect_uri_mismatch`. Es el error mas comun del flujo.
5. Descargar el JSON y guardarlo en la raiz del repositorio como
   **`credentials_web.json`** (esta en `.gitignore`).

El alcance que pide la plataforma es `gmail.readonly`: lee y no puede modificar
nada. Escribir etiquetas sobre la casilla real exigiria `AP_GMAIL_ENABLE_LABELS=true`
**y** volver a autorizar; en `.env.loybox` queda en `false`.

---

## 2. Levantar el entorno

```bash
make loybox-alta    # crea la empresa y devuelve el link de acceso (ya corrido)
make loybox-api     # API contra data/loybox.db
make web            # frontend en :3000
```

`make api` y `make dev` siguen apuntando al buzon sintetico de la tesis. Se
corre **uno a la vez** en el puerto 8000, porque el frontend habla con ese
puerto.

Primer acceso: abrir el link de invitacion que imprime `make loybox-alta`,
elegir contrasena y entrar. La contrasena no pasa por ningun archivo ni por el
log; si el link vence, `make loybox-alta` genera otro.

---

## 3. Completar el alta en el panel

El script crea la empresa; el motor lo configura la pantalla, porque son
decisiones de la empresa y no de quien despliega.

- **Casillas del equipo** (paso 2 / pantalla Equipo). Cargar las direcciones
  reales. Sirven aunque no se ingieran: son las que el motor reconoce como
  internas, y alimentan el grafo de la capa 2 y el panel de "casillas mas
  atacadas".
- **Contrapartes** (paso 3). Es el paso que mas cambia la calidad de la
  deteccion sobre correo real: los proveedores, clientes y bancos con los que
  Loybox opera son la referencia contra la que la capa 3 mide dominios
  parecidos. Sin eso, un homografo de un proveedor real no se parece a nada
  conocido. Despues de la primera sincronizacion, la pantalla **sugiere** los
  dominios que ya le escriben a la empresa, ordenados por volumen.
- **Datos personales** (paso 6). La confirmacion de tratamiento de datos
  (Ley 25.326) queda deliberadamente pendiente para que la marque la empresa.
  Si se conectan casillas de otras personas, **avisarles antes**: es lo que esa
  casilla declara.

---

## 4. Conectar Gmail

En **Ajustes -> Conectores de correo**, boton *Conectar Gmail*: se elige la
casilla, se aprueba en la pantalla de Google y el navegador vuelve al panel.
Despues, *Sincronizar ahora* trae el historial (90 dias por defecto).

Que hace la primera sincronizacion: lo mas viejo que dos dias entra como
**historial** -alimenta los perfiles de la capa 1 y el grafo de la capa 2, pero
no genera alertas, porque no tiene sentido alertar sobre correo de hace meses- y
lo reciente se puntua. Con `AP_GMAIL_SYNC_INTERVAL_MINUTES=15` sigue entrando
correo solo, sin apretar nada.

### Limitacion a tener en cuenta: una casilla por empresa

El modelo actual tiene una restriccion `UNIQUE (tenant_id, provider)`, asi que
**se puede ingerir una sola casilla de Gmail por empresa**. Las demas se pueden
declarar como vigiladas -y cuentan para el contexto, el grafo y el panel- pero
su correo no entra.

Tres caminos, de menor a mayor esfuerzo:

1. **Conectar una casilla generica** (`info@`, `ventas@`, `administracion@`) y
   declarar el resto del equipo como casillas vigiladas. Es lo que recomiendo
   para la presentacion: correo real de negocio -proveedores, clientes, bancos-
   sin exponer la conversacion personal de nadie, y el panel muestra direcciones
   reales.
2. **Varios conectores por empresa**: cambiar la restriccion a
   `(tenant_id, provider, account)` y que el token viva por casilla. Es trabajo
   acotado y conocido; cada persona igual tiene que autorizar la suya.
3. **Delegacion a nivel dominio** (lo que hace un producto real con Workspace
   pago): una cuenta de servicio con consentimiento del administrador del
   dominio, que puede leer cualquier casilla sin pedirle a cada persona que
   apruebe. Es la arquitectura correcta para el caso de uso y la mas ambiciosa;
   requiere accion en la consola de administracion de Workspace.

---

## 5. La extension sobre el Gmail real

```bash
cd extension && npm install && npm run build
```

`chrome://extensions` -> modo desarrollador -> *Cargar descomprimida* ->
carpeta `extension/`. En las opciones: `http://localhost:8000` y el token que
genera **Ajustes -> Token para la extension** (se muestra una sola vez, vence a
los 90 dias).

Detalle util: la extension analiza el correo que se tiene abierto, **sin
depender del conector**. O sea que funciona sobre cualquier casilla del equipo
-incluso las que no se ingieren- porque el analisis es efimero y no pasa por la
base. Es el argumento mas fuerte del componente: llega al momento en que la
persona decide si hace clic.

---

## 6. Guion sugerido para la presentacion

1. **El problema, con datos propios.** Abrir la bandeja de Loybox: correo real,
   veredictos reales. Mostrar el panel con volumen por dia y casillas mas
   atacadas.
2. **La privacidad como arquitectura.** Senalar que los correos legitimos dicen
   "contenido oculto por politica" y las alertas se ven anonimizadas con
   marcadores. Explicar por que se puede: el motor casi no necesita el cuerpo
   original. Cambiar el nivel a `minimo` en vivo y volver a la bandeja.
3. **La vista del empleado.** Entrar con una cuenta de rol lector vinculada a su
   casilla: ve sus propios correos completos y los ajenos ocultos.
4. **Break-glass.** Abrir el original de una alerta con un motivo, y mostrar la
   entrada en el registro de auditoria con nombre y motivo. "Se puede mirar,
   pero no en silencio."
5. **La deteccion en detalle.** Abrir una alerta y recorrer las cinco capas con
   su evidencia. Si hay un caso real de suplantacion, es el mejor momento de la
   demo.
6. **La extension.** Abrir Gmail y mostrar el banner sobre un correo real.
7. **El analisis en vivo.** Pegar un correo en la pantalla Analizar y mostrar
   que no queda nada guardado.

**Red de seguridad.** Si algo falla en vivo, `make demo` recorre los escenarios
del buzon sintetico por terminal, sobre el mismo motor. Y si el token de Gmail
expiro, reconectar son dos clics desde Ajustes.

---

## 7. Cosas que conviene revisar antes

- `make loybox-estado` muestra si el conector esta vivo y cuantos correos entraron.
- La politica de conservacion arranca en 180 dias. `make purgar DRY=1` dice que
  borraria, sin borrar (ojo: usa `.env`, no `.env.loybox`; para la base real hay
  que exportar el entorno primero).
- El contraste con un LLM remoto queda **apagado** en `.env.loybox`: sobre correo
  real de la empresa, que ni el texto anonimizado salga de la maquina es la
  postura mas defendible frente a un jurado.
