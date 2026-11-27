# Guión de demo — exposición del 50 %

Doce minutos, con una narrativa que va de la amenaza a la garantía. Cada tramo
tiene su **red de seguridad** por si algo falla en vivo.

## Antes de entrar

```bash
make seed                      # regenera el buzón con fechas frescas
make api                       # terminal 1
cd frontend && npm run dev     # terminal 2
```

Verificaciones de 30 segundos:

- `curl -s localhost:8000/api/health` devuelve `semantic_backend`. Si dice
  `lexicon` en lugar de `beto`, el checkpoint no está: la demo funciona igual,
  pero conviene saberlo antes de que lo pregunten.
- Abrir `localhost:3000` y confirmar que la bandeja carga con las dos empresas en
  el conmutador.
- **Sin internet**: todo corre local. No hay ninguna llamada de red en el camino
  de la demo (el contraste con Gemini está apagado por defecto).

---

## 1 · El problema, en la bandeja (2 min)

Abrir la **bandeja** de Distribuidora Andina.

> «Esto es la casilla de una PyME de 45 empleados. Hay 43 correos de los últimos
> dos días: la mayoría son remitos, facturas y consultas de proveedores reales.
> Entre ellos hay dieciséis ataques.»

Filtrar por **Solo alertas**. Señalar que cada fila trae el motivo escrito, no un
puntaje suelto.

> «La Sección 2.1.2 del informe documenta que la mediana entre recibir un correo
> malicioso y hacer clic es menor a un minuto. Por eso el motivo va en la fila:
> si hay que abrir el mensaje para entender la alerta, ya es tarde.»

---

## 2 · El caso que justifica el proyecto (3 min)

Abrir **`bec_display_name_gerente`**.

La pantalla abre con el veredicto, la consigna y los botones de respuesta. Todo
lo técnico vive abajo, detrás de **«Ver cómo lo revisamos»**: hay que abrirlo
antes de seguir. Vale decir por qué, porque es un hallazgo de la prueba de
usabilidad y no una decisión estética:

> «Esto antes estaba todo a la vista. En la prueba con usuarios, cuatro de los
> cinco participantes saltearon la evidencia por capa por la jerga, y los cinco
> le hicieron clic al consejo escrito creyendo que era el botón, porque el botón
> real estaba dos pantallas y media más abajo. Así que lo invertimos: primero qué
> hacer, después por qué. No se borró nada: está todo acá adentro.»

Abrir el pliegue. Primero el bloque de autenticación: **SPF, DKIM y DMARC en
verde**.

> «Este correo aprueba las tres verificaciones estándar del correo electrónico. Y
> es un fraude. No hay contradicción: sale de una cuenta de Gmail real, así que la
> autenticación es legítima. El engaño no está en el sobre, está en la etiqueta.»

Ahora las barras por capa:

- **Capa 3** detecta que el nombre visible dice «Martín Bilbao» pero la dirección
  no es la suya.
- **Capa 2** detecta que es el primer correo de esa dirección a esa casilla.
- **Capa 5** detecta el pedido de transferencia y el pedido de secreto.

Y el bloque de **refuerzos**:

> «Acá está la decisión de diseño que más me importa. Un primer contacto es
> normalísimo: toda relación comercial empieza con uno. Un cambio de CBU también
> es rutinario en una PyME. Ninguna de las dos cosas, por separado, justifica una
> alarma. Las dos juntas son la firma del BEC. Una combinación lineal no puede
> expresar esa conjunción, así que la modelamos aparte, y queda registrada en el
> veredicto para que se pueda auditar.»

Cerrar con la explicación y las acciones sugeridas.

> «Fijate que la acción no es un consejo genérico. Dice: llamá al proveedor al
> teléfono que ya tenías registrado, nunca al que figura en este correo.»

---

## 3 · Lo que sólo ve el comportamiento (1,5 min)

Abrir **`cuenta_comprometida`**.

> «Este es el caso difícil. El remitente es real, el dominio es real, la
> autenticación aprueba. Es la cuenta verdadera del proveedor, tomada por un
> tercero con credenciales robadas. Ninguna señal de dominio puede verlo.»

Mostrar la capa 1: escribe a las 3 de la mañana cuando siempre escribe a las 9,
desde otro programa de correo, sin su firma habitual. Y la capa 3 en cero.

> «Para que esta capa funcione hacen falta 90 días de historial. Por eso el buzón
> sintético tiene 2.000 correos que no se muestran en la bandeja: existen sólo
> para que las capas 1, 2 y 4 tengan contra qué comparar. Sin historial, una demo
> sólo puede lucir la capa semántica.»

---

## 4 · Privacidad (2 min)

Ir a **Privacidad**. Elegir `homografo_proveedor`.

> «Izquierda: el correo como llegó. Derecha: el único texto que esta plataforma
> enviaría a una inferencia remota.»

Señalar los marcadores resaltados.

> «Y acá está el punto que no es obvio: **no borramos, enmascaramos**. `[CBU_1]`
> conserva el hecho de que había una cuenta bancaria, que es exactamente la señal
> que la capa semántica necesita para detectar un pedido de cambio de datos de
> pago. Borrarlo destruiría la señal. Enmascararlo la preserva.»

Bajar al bloque *Por qué no se anonimiza todo*.

> «Anonimizar de más también rompe cosas. Si "Banco Nación" se convirtiera en un
> marcador, el modelo perdería el indicio de que el mensaje suplanta a una entidad
> financiera. La precisión de la anonimización y la del detector tiran en sentidos
> opuestos, y hay que elegir un punto de equilibrio.»

Dato para el que pregunte: CUIT y CBU se validan **por dígito verificador**, no
por forma. Un número de remito de once dígitos no es un CUIT.

---

## 5 · Aislamiento multi-tenant (1 min)

Cambiar el conmutador a **Estudio Contable Rivas**.

> «Otro cliente, otra bandeja, otros contactos, otro grafo. Los modelos
> contextuales no se comparten: el mismo remitente que para Andina es un proveedor
> de años, para Rivas es un desconocido.»

Si preguntan cómo se garantiza:

```bash
pytest tests/test_tenancy.py -v
```

> «Hay un test que toma el identificador de un correo de un cliente e intenta
> leerlo como el otro. Tiene que devolver exactamente lo mismo que un correo
> inexistente: los dos casos son indistinguibles a propósito, para no filtrar la
> existencia de datos ajenos por diferencia de respuesta.»

---

## 6 · El momento interactivo (2 min)

Ir a **Analizar** e invitar al tribunal a escribir un correo.

Si no se animan, usar el ejemplo *Correo legítimo* primero —para mostrar que no
marca todo— y después *BEC del gerente*.

> «Se evalúa en el momento y no se guarda nada. Abajo está el texto anonimizado,
> así que se ve en el mismo lugar el veredicto y exactamente qué habría salido del
> perímetro.»

---

## 7 · Las métricas, sin maquillaje (1 min)

Abrir `docs/metricas.md`.

Los dos umbrales operativos:

> «Reportamos dos definiciones y no una, porque el sistema tiene dos respuestas
> distintas. *Señalización* marca el correo sin molestar a nadie: conviene que sea
> sensible. *Alerta* dispara una notificación: conviene que sea específica. Un
> cambio de CBU legítimo **debe** quedar en señalización y no en alerta, y con una
> sola métrica ese comportamiento correcto se contaría como error.»

La tabla **baseline contra BETO**:

> «Tenemos las dos familias que la Sección 2.1.5 distingue, medidas sobre la misma
> partición. Sin el baseline, decir que el transformer alcanza un F1 de 0,9x sería
> un número sin referencia.»

La **ablación**:

> «Y acá está la prueba de que las cinco capas aportan: apagamos cada una y
> medimos la caída. "Motor multicapa" sin ablación es una afirmación
> arquitectónica sin respaldo empírico.»

Cerrar con las **limitaciones**, en voz propia y antes de que las pregunten:

> «El buzón sintético lo diseñamos nosotros, así que sus cifras prueban que el
> sistema hace lo que nos propusimos, no estiman cómo se comporta frente a ataques
> reales no vistos. Las cifras de SpaPhish sí son sobre una partición aislada, pero
> miden sólo la capa 5: no hay corpus público con el contexto organizacional que
> necesitan las otras. Y la API todavía no tiene autenticación.»

---

## Preguntas probables y respuesta corta

**¿Por qué no usan sólo un LLM para todo?**
Porque el LLM ve el texto y nada más. Las capas 1, 2 y 4 miden contexto
organizacional que no está en el mensaje: quién es este remitente para esta
empresa, si alguna vez habló con esta persona, si esta hora es normal acá. La
cuenta comprometida es el caso claro: el texto puede ser impecable.

**¿Cuánto tarda?**
La suma de medianas de las cinco capas está en `docs/metricas.md`. El motor sin
transformer corre en milisegundos; BETO agrega decenas de milisegundos en CPU.

**¿Cómo evitan los falsos positivos?**
Tres cosas. Los umbrales se calibran con techo de FPR del 5 %. El motor incluye
controles negativos —correos legítimos que a un motor mal calibrado le parecerían
sospechosos— y se miden. Y la fusión pondera por confianza: una capa sin datos no
vota, en lugar de aportar un cero.

**BETO no le gana al baseline. ¿Entonces para qué?**
(Ver la tabla antes de responder; puede haber cambiado.) Con 978 ejemplos de
entrenamiento no sorprende: un transformer de 110 millones de parámetros necesita
más datos para justificarse. Es exactamente para eso que existe el baseline, y es
un resultado reportable, no un fracaso. Lo que BETO sí aporta son las dimensiones
de persuasión, que son las que permiten explicar el mecanismo del engaño. Y el
conjunto propio que la plataforma genera en operación es lo que cambiaría el
balance.

**¿El modelo puede leer todo el correo de la empresa?**
El conector pide permiso de sólo lectura. Escribir etiquetas exige dos acciones
deliberadas y separadas. El token OAuth se guarda cifrado con la clave derivada
del cliente.

---

## Redes de seguridad

| Si falla | Hacer |
|---|---|
| El frontend no compila o no levanta | `make demo` — recorre los mismos escenarios en la terminal con el detalle por capa, sobre el mismo motor |
| La API no arranca | `uv run python -m antiphishing.cli demo -v` no necesita servidor |
| Falta el checkpoint de BETO | La cascada cae al baseline sola. Si tampoco está, al léxico. La capa 5 nunca queda muda |
| Se rompió la base | `make reset && make seed` (~20 s) |
| Preguntan por un caso que no está sembrado | Escribirlo en **Analizar** en vivo |
| No hay red | Todo es local. Nada del camino de la demo sale a internet |
