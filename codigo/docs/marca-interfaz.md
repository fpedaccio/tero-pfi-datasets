# La marca de Tero en la interfaz

Guia operativa para escribir pantallas. Baja a reglas concretas el manual de
marca de la presentacion del PFI (2026). Si una pantalla contradice este
documento, la pantalla esta mal.

El sistema vive en `frontend/src/app/globals.css`. **Nunca se escribe un color
en hexadecimal dentro de una pantalla**: si hace falta un tono que no existe,
se agrega como token y se justifica ahi.

## 1. Los colores y que significan

| Token | Valor | Para que |
| --- | --- | --- |
| `lienzo` | `#F7F3E9` | El papel. Fondo de toda la aplicacion. |
| `hueso` | `#FBF8F1` | Lo que sube sobre el lienzo: el campo donde se escribe, la pildora de un control. |
| `panel` | `#F3EEE1` | Tarjetas. **Mas calido que el lienzo, no mas blanco.** |
| `panel-alto` | `#ECE5D4` | Pies de tarjeta, celdas, superficies hundidas. |
| `monte` | `#0A2616` | **El color primario.** Barra lateral, boton principal, bloques de marca. |
| `monte-alto` | `#15402A` | Hover del Monte. |
| `tinta` | `#1A150E` | Texto principal. Casi negro, pero calido. |
| `tinta-suave` | `#4E5A52` | Texto secundario. |
| `tinta-tenue` | `#646E63` | Metadatos, ayudas, antetitulos. |
| `acento` | `#1F6B45` | Foco, enlaces, seleccion. Un verde medio que si se ve sobre hueso. |
| `pampa` | `#A1CADD` | Celeste de marca. Ilustracion y datos neutros, **nunca un estado**. |
| `arena` / `arena-claro` | `#B9A38A` / `#EBDFCA` | Superficies calidas, ilustracion. |

Escala de riesgo, siempre con su etiqueta escrita al lado:

| Nivel | Vivo | Texto |
| --- | --- | --- |
| `limpio` | `#2F9E68` | `limpio-texto` |
| `sospechoso` | `#EB9E00` (Ambar Aviso) | `sospechoso-texto` |
| `riesgoso` | `#E2621F` | `riesgoso-texto` |
| `critico` | `#F34727` (**Rojo Tero**) | `critico-texto` |

Cada nivel trae ademas `-velo` para fondos y `-borde` para contornos. El vivo no
pasa contraste como texto sobre hueso: para texto va siempre la variante
`-texto`.

### Usar la paleta entera, no media

La marca tiene siete colores y la primera version de la interfaz uso dos: verde
y crema. Queda sobria y queda apagada, que no es lo mismo que elegante.

El reparto correcto es este:

- **Verde Monte** — lo solido y afirmativo: accion principal, barra lateral,
  bloques de marca.
- **Celeste Pampa** — el dato neutro. Volumenes, recuentos, barras de
  referencia, atributos que clasifican sin opinar (un rol, un tipo de
  contraparte). Es el color que mas falta hace y el que menos se usa.
- **Arena** y **Arena claro** — superficies calidas: una tarjeta que tiene que
  distinguirse sin gritar, el fondo de un bloque de ayuda, una franja.
- **Ambar, naranja y Rojo Tero** — **reservados para la escala de riesgo.** No
  se usan de acento aunque quede lindo.

Entonces: cuando una pantalla pide variedad, la variedad sale de **celeste y
arena**, nunca de gastar el ambar o el rojo. Una tarjeta de volumen en celeste y
una de contexto en arena hacen que la pantalla deje de ser monocroma sin tocar
un solo color que signifique peligro.

### La regla del rojo

El Rojo Tero es el ojo del isotipo y es el grito. **No se usa de adorno.** No va
en un encabezado, ni en una pestana activa, ni en un icono decorativo, ni para
"dar energia" a una pantalla. Si aparece donde no hay que gritar, la alerta que
de verdad importa deja de distinguirse. Vale lo mismo, con un escalon menos de
severidad, para el Ambar.

Lo solido y afirmativo se dibuja en **Verde Monte**. Esa es la respuesta a
"necesito que esto resalte".

## 2. Tipografia

Dos familias, servidas desde el build (`src/fuentes/`, declaradas en
`layout.tsx`). Nunca desde una CDN: la demo tiene que correr sin red.

Son las dos de la presentacion, confirmadas contra el archivo de diseno.

- **Bricolage Grotesque** (`font-display`, clase `.display`): titulos, cifras
  grandes y el logotipo. Es la voz alta de la marca. `h1`, `h2` y `h3` ya la
  toman solos desde `globals.css` — no hace falta pedirla.
- **Work Sans** (`font-sans`): toda la interfaz. Es lo que se lee a 12 px. La
  presentacion la compone con -5 % de tracking, pero a 30 y 40 px; la interfaz
  usa la mitad, porque a 13 px ese valor vuelve dudoso un dominio.
- **Delicious Handrawn** aparece en la presentacion como acento manuscrito (la
  cita del FBI, "Avance del 50 %"). **No entra al producto**: una manuscrita en
  una pantalla que avisa de un fraude le resta la seriedad que la alerta
  necesita. Queda para lamina y marketing.
- **Monoespaciada** (clase `.dato`): el dato literal. Un dominio, un CBU, un
  Message-ID, un marcador de anonimizacion.

Dos utilidades mas:

- `.cifra` — numeros en Bricolage, tabulares, para que una columna no baile.
- `.rotulo` — el texto chico que presenta un bloque: 11,5 px, peso medio, en
  minuscula.

### Nada en mayusculas

**No hay rotulos, taglines ni antetitulos en mayusculas en ninguna pantalla.**
Ni uno.

Hubo una utilidad `.antetitulo` que los dibujaba como la presentacion: chicos,
espaciados y en caja alta. Se corrigio en dos pasos. Primero se bajo la racion,
de mas de veinte por pantalla a uno o dos, porque apilados no ordenaban nada:
eran seis renglones compitiendo entre si. Despues se saco del todo, que es el
estado actual.

La razon del segundo paso es distinta de la del primero. En una lamina
proyectada el antetitulo funciona: hay uno, arriba de todo, con media pantalla
de aire alrededor. En una interfaz el mismo recurso se lee como una etiqueta de
sistema, y con un dato real al lado parece puesto por una maquina. La jerarquia
sale del tamanio y del color, que cuesta menos y envejece mejor.

Que usar en su lugar:

| Antes | Ahora |
| --- | --- |
| Rotulo de grupo en una lista o barra | Nada: el espacio y una linea fina alcanzan. El nombre del grupo va en `aria-label`. |
| Rotulo de un campo o una cifra | `.rotulo`, en minuscula. |
| Encabezado de tabla | `.rotulo`, en minuscula. |
| Titulo de una seccion con varias tarjetas | Un `h2` de verdad, que es lo que es. |
| Tagline arriba de un titulo de marca | `.rotulo`, en minuscula. |

### Sin rayas largas

**No se usa la raya larga para abrir un inciso.** «Cuatro capas leen cada correo
—el remitente, la relacion— y dejan escrito por que» es el tic mas reconocible
de un texto escrito por una maquina, y en un producto que le pide a la gente que
desconfie de lo que no suena humano, es caro.

En su lugar: dos oraciones, dos puntos, o un parentesis. La raya si sirve sola,
como marcador de dato vacio (`—` en una ficha sin valor), y ahi se queda.

Para separar dos cosas en una misma linea -un correo y un nombre, un nivel y su
descripcion- va el punto medio `·`, que ya es de la marca, o dos puntos.

**La regla que ordena la mezcla:** lo interpretado va en Figtree y esquina
redondeada; lo literal va en monoespaciada y esquina dura (`rounded-dato`). Un
puntaje de riesgo es una lectura de la plataforma; un Message-ID es un hecho del
correo. Que se vean distinto ayuda a no confundirlos.

## 3. Forma

- `rounded-tarjeta` (18 px) para tarjetas, `rounded-bloque` (24 px) para
  dialogos y bloques de marca, `rounded-campo` (11 px) para controles,
  `rounded-full` para pildoras, `rounded-dato` (4 px) para el dato literal.

### Una tarjeta se separa por su superficie, no por su contorno

**El borde no es el recurso por defecto.** Lo fue, y el resultado era que una
pantalla con seis tarjetas tenia seis rectangulos identicos: el contorno marcaba
los limites y no decia cual importaba.

El tono de `Tarjeta` hace las dos cosas a la vez, y significa:

| Tono | Superficie | Para que |
| --- | --- | --- |
| `papel` | `panel` + borde fino | Lo normal. Es el unico que conserva contorno, porque el papel casi no contrasta con el lienzo. |
| `arena` | `arena-claro` | Lo que explica o acompania: una ayuda, un por-que, una nota al margen. |
| `pampa` | `pampa-velo` | El dato neutro: un volumen, un recuento, algo que clasifica sin opinar. |
| `monte` | `monte` + texto hueso | El bloque de marca. Uno por pantalla como mucho, o deja de destacar. |

Si hay que destacar algo, se cambia la **superficie**, no se agrega un borde mas
grueso. El ambar, el naranja y el Rojo Tero no son tonos de tarjeta: son la
escala de riesgo.

**Contorno o superficie, nunca los dos.** Es la regla que ordena la tabla y vale
para cualquier caja, no solo para `Tarjeta`:

- Lo que **contiene** -una seccion con cosas adentro- lleva contorno y deja ver
  el lienzo.
- Lo que **dice** algo -una cifra, una etiqueta, una ayuda, una garantia- lleva
  superficie y no lleva contorno.
- Lo que se **toca** -un campo, una pildora, un boton secundario, una fila de la
  bandeja- lleva contorno y se pinta recien al pasar por encima o al recibir el
  foco.

Las dos cosas juntas convierten todo en una cajita, que es como se veia esto
antes de la regla.

**La lista principal de una pantalla va en papel.** El tono destaca una pieza
contra las demas, y en la pantalla cuya razon de ser es esa lista no hay demas:
pintarla deja la pantalla entera de un color y el recurso deja de significar.
Por eso la tabla de Equipo y la de Cuentas no llevan tono, y la del panel si:
ahi compite con un grafico al lado.

**Nada blanco.** El hueso (`#FBF8F1`) es **el texto sobre Verde Monte**, no una
superficie: usado de fondo vuelve a traer el blanco que la marca no quiere. Lo
que sube sobre el lienzo es el propio lienzo con el contorno marcado, o el velo.

Las pastillas chicas -las de 20 px de alto- si conservan su contorno: a ese
tamanio el velo solo no alcanza para que se lean como una pieza aparte.
- Botones y pestanas son pildoras. La accion principal es Monte solido; las
  demas, contorno sobre papel.
- Las sombras son escasas y verdosas, no grises:
  `shadow-[0_1px_2px_rgba(10,38,22,0.18)]`.

## 3 bis. Movimiento

Tres reglas, y de ellas sale todo lo demas.

1. **Solo `opacity` y `transform`.** Son las dos propiedades que el navegador
   anima en el compositor, sin recalcular layout ni repintar. Animar `height`,
   `top` o `margin` en una lista de cincuenta correos se nota en la maquina de
   oficina de una PyME, que es donde Tero corre.
2. **Corto.** 180 ms la entrada de un elemento, 240 ms el cambio de pantalla.
   Lo suficiente para que el ojo siga de donde salio algo; no tanto como para
   esperarlo. Una herramienta que se usa todos los dias no puede cobrar medio
   segundo por clic.
3. **Nada entra desde invisible y se queda ahi.** La animacion arranca en
   `opacity: 0` pero el estado final es el normal: si no corre, la pantalla se
   ve igual.

Las utilidades estan en `globals.css`: `.entra` (sube 6 px y aparece), `.aparece`
(solo opacidad), `.escalera` (los hijos entran uno atras de otro, con tope en el
octavo) y `.entra-pantalla` (el cambio de ruta, ya aplicada en `Shell.tsx`).

### Lo que no se mueve

- **La escala de riesgo.** Un nivel no parpadea, no pulsa y no entra con
  desplazamiento. Una alerta que se mueve se lee como un cartel, y es
  justamente el elemento que no puede perder autoridad. Donde un bloque
  pintado con el nivel tiene que acusar que llego, va `.aparece`.
- **Nada debajo del dedo de la persona.** Si un campo toma el foco, lo que lo
  rodea no entra ni sale. Por eso el contenido de los pasos del alta usa
  `.aparece` y no `.entra`: varios pasos tienen `autoFocus` y el campo se
  movia mientras el cursor caia adentro.
- **Lo que ya estaba.** Cuando una cifra cambia de numero pero el bloque es el
  mismo, no se anima: no llego de ningun lado.
- **Las filas de una tabla.** Escalonar `tr` es fragil y en una tabla el ritmo
  se lee como relleno. La tarjeta entra, el contenido no.

Y la condicion de siempre: quien pidio menos movimiento en su sistema operativo
no recibe ninguno. No es un extra de accesibilidad -a gente real el movimiento
le da nauseas o le dispara una migrania-, y `globals.css` lo desactiva entero
con `prefers-reduced-motion`.

## 4. El isotipo

Esta en `src/components/Marca.tsx` y **los trazados son los del manual**, no un
dibujo propio de la interfaz. Tres piezas:

- `Isotipo` — la cabeza sola. Es **apaisada (2,27:1)**: se mide por el ancho
  (`w-6`) y la altura sale sola. Meterla en una caja cuadrada la deja flotando
  chiquita en el medio.
- `Logotipo` — isotipo mas la palabra, dibujada. Para presentar la marca.
- `Insignia` — el isotipo en su cuadro de Monte. Para cuando compite con
  contenido.

El ojo es un **hueco**, no un punto de color: asi el mismo trazado sirve sobre
Monte, sobre hueso y sobre una foto. `ojo="grito"` lo rellena de Rojo Tero, y es
el unico caso en que la marca se pinta: la alerta critica.

## 5. Sobre superficie Monte

La barra lateral es verde. Ahi las piezas de `ui.tsx` -dibujadas para papel- no
sirven: el texto va en `text-hueso` con opacidades (`/70`, `/50`, `/40`), los
bordes en `border-hueso/12`, y el contenedor lleva la clase `sobre-monte` para
que el anillo de foco pase a hueso.

## 6. Lo que Tero nunca es, visualmente

- **Sin candados ni escudos** como icono de marca. Son el uniforme de la
  categoria enterprise. Tero avisa, no encierra.
- **Sin capuchas, matrix ni calaveras.** El miedo no es el vendedor.
- **Sin blanco quirurgico, y sin tarjetas blancas.** No alcanza con que el fondo
  sea crema: la primera version lo tenia y aun asi se veia blanca, porque las
  tarjetas iban en `#FFFDF8`. El resultado era el contrario del buscado -rectangulos
  blancos recortados sobre un fondo que de golpe parecia sucio- y el crema dejaba de
  ser el color de la marca para pasar a ser el hueco entre las tarjetas. La tarjeta
  va **mas calida que el lienzo, nunca mas blanca**: se lee como una zona del mismo
  papel y no como una hoja apoyada encima. Lo unico que sube es el campo de
  formulario, y sube a hueso.
- **Sin gris neutro.** Los grises de Tero tienen verde adentro.
