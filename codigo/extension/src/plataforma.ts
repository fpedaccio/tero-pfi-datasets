// Abstraccion de la casilla web sobre la que corre el content script.
//
// La extension hace lo mismo en Gmail y en Outlook en la Web: un banner sobre el
// mensaje abierto y una marca en cada fila de la lista. Lo unico que cambia es
// COMO se lee el DOM y DONDE se inserta lo que se pinta. Esta interfaz junta
// todo eso; el observador, el banner, la marca y el orquestador (content.ts) no
// conocen ni un selector de ninguna de las dos casillas.
//
// Mismo contrato que los parsers: ninguna funcion lanza. Ante un DOM inesperado
// devuelven null o una lista vacia, y la extension simplemente no pinta.

import type { DatosDeFila, DatosDelMensaje } from "./comun/tipos";
import { GMAIL } from "./gmail/plataforma";
import { OUTLOOK } from "./outlook/plataforma";

/** Donde insertar un nodo: dentro de `padre`, antes de `antesDe` (al final si
 * es null). Es la forma de insertBefore, para que la UI no tenga que saber nada
 * mas del DOM ajeno. */
export interface PuntoDeInsercion {
  padre: Element;
  antesDe: Node | null;
}

export interface Plataforma {
  nombre: "gmail" | "outlook";
  /** Region que vigila el MutationObserver. Null si la casilla todavia carga. */
  regionPrincipal(documento: Document): Element | null;
  /** Tarjetas de mensaje de la region, expandidas o no. El observador filtra
   * las que ya proceso. */
  tarjetas(region: Element): Element[];
  /** Si la tarjeta esta expandida (tiene cuerpo). Las colapsadas se dejan sin
   * marcar: al expandirlas, la mutacion las trae de nuevo. */
  tieneCuerpo(tarjeta: Element): boolean;
  extraerDatosDeTarjeta(tarjeta: Element, documento: Document): DatosDelMensaje | null;
  /** Filas de la vista de lista del buzon. */
  extraerFilas(documento: Document): Element[];
  extraerDatosDeFila(fila: Element): DatosDeFila | null;
  /** Direccion de la casilla del usuario, si la pagina la deja ver. */
  extraerCasillaPropia(documento: Document): string | null;
  /** Donde va el banner: antes del cuerpo del mensaje. */
  puntoDelBanner(tarjeta: Element): PuntoDeInsercion | null;
  /** Donde va la marca de la fila. Null: la UI la agrega al final de la fila. */
  puntoDeLaMarca(fila: Element): PuntoDeInsercion | null;
}

/** Hosts de Outlook en la Web: cuentas personales (outlook.live.com) y de
 * trabajo o escuela de Microsoft 365 (los otros tres). Tienen que coincidir con
 * los `matches` del manifest. */
const HOSTS_DE_OUTLOOK = [
  "outlook.live.com",
  "outlook.office.com",
  "outlook.office365.com",
  "outlook.cloud.microsoft",
];

/** Plataforma segun el host de la pestania. Null fuera de las casillas
 * soportadas: el content script no hace nada. */
export function elegirPlataforma(host: string): Plataforma | null {
  const normalizado = (host || "").toLowerCase();
  if (normalizado === "mail.google.com") return GMAIL;
  if (HOSTS_DE_OUTLOOK.includes(normalizado)) return OUTLOOK;
  return null;
}
