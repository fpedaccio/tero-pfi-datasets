# Ilustraciones

Los ocho dibujos de esta carpeta son de **The Thiings Collection**
(<https://www.thiings.co>), la misma coleccion que usa la presentacion del PFI.

## Atribucion

> Ilustraciones 3D de The Thiings Collection — https://www.thiings.co

La atribucion **no es opcional**: la licencia gratuita de Thiings la exige.

## La licencia, y por que importa

Thiings ofrece cuatro niveles. Los archivos de esta carpeta se bajaron bajo el
gratuito, que segun los terminos del sitio (leidos el 6/11/2026) permite:

- descargar iconos de a uno,
- **uso personal y no comercial**,
- **con atribucion**.

Y no permite: descargar la coleccion completa, **uso comercial**, ni revender
los iconos como recurso.

**La consecuencia practica:** para el PFI -un trabajo academico, sin fin
comercial, con la atribucion puesta- el nivel gratuito alcanza. **El dia que
Tero se venda a una PyME, no.** Ahi hace falta el nivel Indie (USD 49 de pago
unico, uso comercial sin atribucion, hasta USD 200 mil de facturacion anual) o
Business (USD 199, hasta USD 2 millones). Es una decision barata, pero hay que
tomarla antes de cobrar el primer peso, no despues.

## Los archivos

Los originales son PNG de 1024 px y pesaban 10,9 MB entre los ocho. Se
recortaron al contenido, se centraron en un cuadrado y se redujeron a 256 px
WebP: 105 KB en total, para dibujos que nunca se muestran a mas de 96 px.

| Archivo | Original en Thiings | Donde se usa |
| --- | --- | --- |
| `empresa.webp` | Building | Alta, paso 1 |
| `equipo.webp` | Team | Alta, paso 2 · Equipo sin casillas |
| `contrapartes.webp` | Handshake | Alta, paso 3 · Contexto sin contrapartes |
| `conector.webp` | Email Mailbox | Alta, paso 4 |
| `sensibilidad.webp` | Bellhop Bell | Alta, paso 5 |
| `datos-personales.webp` | Locked | Alta, paso 6 |
| `cuentas.webp` | Key | Cuentas sin cuentas |
| `sin-resultados.webp` | Binoculars | Bandeja sin resultados |

## Donde entran y donde no

Solo en el alta guiada y en los estados vacios: pantallas sin datos, donde el
dibujo da calor y no compite con nada. En la bandeja, el panel y el detalle de
un correo **no entran**, porque ahi el unico elemento que tiene que ganar la
mirada es el color de la escala de riesgo. Ver `Ilustracion.tsx`.
