// Marca de riesgo que se inserta en una fila de la lista del buzon.
//
// Misma tecnica que el banner (ver src/ui/banner.ts): Shadow DOM con
// mode:"closed" para que ni los estilos de Gmail ni los scripts de la pagina
// puedan tocar la marca, y una factory que devuelve `raiz` para que los tests
// rendericen sobre esa referencia sin tener que abrir el shadow root.
//
// Lo que cambia respecto del banner es la escala del problema. El banner ocupa
// un mensaje abierto y puede darse el lujo de explicar; la marca vive en una
// fila de 20 px de alto, compartida con la casilla de seleccion, la estrella,
// el remitente, el asunto y -al pasar el mouse- los botones de archivar y
// borrar. Tres restricciones salen de ahi:
//
// 1. No puede cambiar el alto de la fila: font-size chico, line-height 1 y nada
//    de padding vertical.
// 2. No puede ocupar los extremos. Gmail pone los controles a la izquierda y
//    reemplaza la celda de la fecha por los botones de accion al hacer hover;
//    una marca en cualquiera de esos dos lugares pelearia con ellos. El ancla
//    preferida es el arranque de la celda del asunto, que es el unico lugar de
//    la fila que Gmail no le saca al usuario. En Outlook en la Web pasa lo
//    mismo con el extremo derecho, asi que el ancla tambien es el asunto. Donde
//    va exactamente lo decide cada plataforma (src/*/plataforma.ts).
// 3. No puede prometer mas de lo que sabe. El veredicto de la lista se calculo
//    con el fragmento visible, no con el cuerpo: el tooltip lo dice con todas
//    las letras.

import type { AnalyzeLoteItemOut } from "../comun/tipos";
import { GMAIL } from "../gmail/plataforma";
import type { Plataforma } from "../plataforma";
import { estiloDeNivel, FUENTE_DISPLAY } from "./niveles";

// `all: initial` corta la herencia de la tabla de Gmail; el display se vuelve a
// declarar despues porque initial lo dejaria en inline.
//
// La marca de fila es el unico lugar de la extension donde la marca no se
// presenta: no hay isotipo ni cabecera de Monte. Es deliberado. A lo ancho de
// cincuenta filas, cincuenta teros chiquitos serian ruido de marca encima del
// buzon del usuario; lo que la fila necesita es el dato -nivel y riesgo- en el
// color correcto. La marca ya se presenta donde corresponde: en el banner del
// mensaje abierto. Lo que si se comparte con el es la escala y la tipografia
// de cifras, para que el 72 de la fila y el 72 del banner sean el mismo 72.
const ESTILOS = `
  .marca {
    all: initial;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    vertical-align: middle;
    margin: 0 6px 0 0;
    font-family: ${FUENTE_DISPLAY};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: -0.02em;
    line-height: 1;
    /* La marca SI recibe el mouse -sin eso el title no aparece nunca- pero el
       click no se pierde: burbujea desde el host hasta el tr, que es donde Gmail
       tiene el manejador que abre el correo. Clickear la marca abre el mensaje,
       que es lo menos sorprendente que podia pasar. */
    user-select: none;
  }
  .punto {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex: none;
  }
  .punto.discreto { width: 6px; height: 6px; opacity: 0.45; }
  .riesgo { font-variant-numeric: tabular-nums; }
`;

const ACLARACION_PRELIMINAR =
  "Lectura preliminar: se calculó solo con el remitente, el asunto y el fragmento " +
  "visible. Al abrir el correo, Tero analiza el cuerpo completo y el resultado " +
  "puede cambiar.";

export interface Marca {
  /** Nodo a insertar en la fila (el host del shadow root). */
  host: HTMLElement;
  /** Contenedor interno del contenido. Expuesto para los tests. */
  raiz: HTMLElement;
}

/** Tooltip de la marca: nivel, riesgo, consigna y la aclaracion de que esto es
 * preliminar. Se arma aparte porque va en el host (donde el mouse lo alcanza) y
 * los tests lo leen desde ahi. */
export function tooltipDeMarca(resultado: AnalyzeLoteItemOut): string {
  const estilo = estiloDeNivel(resultado.level);
  const riesgo = Math.round(Number.isFinite(resultado.risk) ? resultado.risk : 0);
  const consigna = resultado.consigna || estilo.consigna;
  return `Tero: ${estilo.etiqueta} (${riesgo}/100). ${consigna} ${ACLARACION_PRELIMINAR}`;
}

/** Crea la marca sin insertarla. Nunca lanza: si el navegador no soporta shadow
 * roots, degrada a un nodo comun. */
export function crearMarca(resultado: AnalyzeLoteItemOut): Marca {
  const host = document.createElement("span");
  host.className = "tero-marca";
  host.setAttribute("title", tooltipDeMarca(resultado));
  // El Shadow DOM protege lo de ADENTRO, no al host: el CSS de Gmail si alcanza
  // a este span y puede colapsarlo (la fila de la lista es una tabla con reglas
  // propias, alturas fijas y overflow oculto). Sin estos estilos en linea -que
  // ganan contra cualquier regla de hoja de estilos que no sea !important- la
  // marca se inserta bien, el analisis corre, y no se ve nada. Paso.
  host.style.setProperty("display", "inline-flex");
  host.style.setProperty("align-items", "center");
  host.style.setProperty("vertical-align", "middle");
  host.style.setProperty("width", "auto");
  host.style.setProperty("height", "auto");
  host.style.setProperty("min-width", "8px");
  host.style.setProperty("max-width", "none");
  host.style.setProperty("overflow", "visible");
  host.style.setProperty("visibility", "visible");
  host.style.setProperty("opacity", "1");
  host.style.setProperty("position", "relative");
  host.style.setProperty("z-index", "1");
  host.style.setProperty("flex", "none");
  host.style.setProperty("margin", "0 6px 0 0");
  // La marca es informacion visual redundante con el correo mismo: se oculta a
  // los lectores de pantalla, que ya leen el asunto y no ganan nada con un
  // "punto naranja 42" intercalado. El veredicto accesible es el del banner.
  host.setAttribute("aria-hidden", "true");

  const raiz = document.createElement("span");
  raiz.className = "marca";

  const estilo = estiloDeNivel(resultado.level);
  raiz.dataset.nivel = resultado.level;

  const punto = document.createElement("span");
  punto.className = "punto";
  punto.style.backgroundColor = estilo.vivo;

  // Decision de diseno sobre los `limpio`: punto chico y translucido, sin el
  // numero. Cuarenta y cinco puntos verdes con "12" al lado son ruido y le
  // ensenan al usuario a ignorar la columna entera, justo la columna donde algun
  // dia va a aparecer un rojo. Pero tampoco se deja la fila sin nada: la
  // ausencia de marca tiene que seguir significando "Tero todavia no miro este
  // correo" y no "Tero dice que está bien". Distinguir las dos cosas importa
  // mas que ahorrar un punto de tinta.
  if (resultado.level === "limpio") {
    punto.classList.add("discreto");
    raiz.appendChild(punto);
  } else {
    raiz.appendChild(punto);
    const riesgo = document.createElement("span");
    riesgo.className = "riesgo";
    riesgo.textContent = String(Math.round(Number.isFinite(resultado.risk) ? resultado.risk : 0));
    riesgo.style.color = estilo.texto;
    raiz.appendChild(riesgo);
  }

  try {
    const sombra = host.attachShadow({ mode: "closed" });
    const estilos = document.createElement("style");
    estilos.textContent = ESTILOS;
    sombra.appendChild(estilos);
    sombra.appendChild(raiz);
  } catch {
    host.appendChild(raiz);
  }

  return { host, raiz };
}

/** Inserta la marca donde la plataforma indique (pegada al asunto) y, si no
 * encuentra donde, al final de la fila: mejor una marca mal ubicada que una
 * fila analizada sin marca. */
function anclar(fila: Element, host: HTMLElement, plataforma: Plataforma): void {
  const punto = plataforma.puntoDeLaMarca(fila);
  if (punto) {
    punto.padre.insertBefore(host, punto.antesDe);
    return;
  }
  fila.appendChild(host);
}

/** Crea la marca y la inserta en la fila. Null si no se pudo insertar.
 *
 * Idempotente por el lado del DOM: si la fila ya tenia una marca, se reemplaza
 * en lugar de acumularse. El estado de "ya analizada" lo lleva el atributo
 * data-tero-fila, que administra el content script (ver src/content.ts). */
export function montarMarca(
  fila: Element,
  resultado: AnalyzeLoteItemOut,
  plataforma: Plataforma = GMAIL,
): Marca | null {
  try {
    fila.querySelectorAll(".tero-marca").forEach((vieja) => vieja.remove());
    const marca = crearMarca(resultado);
    anclar(fila, marca.host, plataforma);
    return marca;
  } catch (error) {
    console.warn("[tero] no se pudo montar la marca de la fila", error);
    return null;
  }
}

/** Saca todas las marcas del documento. La usa el content script cuando el
 * usuario apaga el interruptor: apagarlo tiene que limpiar lo ya pintado, no
 * solo dejar de pintar lo que viene. */
export function quitarMarcas(raiz: ParentNode | null | undefined): void {
  try {
    if (!raiz || typeof raiz.querySelectorAll !== "function") return;
    raiz.querySelectorAll(".tero-marca").forEach((marca) => marca.remove());
  } catch (error) {
    console.warn("[tero] no se pudieron quitar las marcas", error);
  }
}
