// Gmail detras de la interfaz de plataforma. No agrega logica: reune los
// selectores que antes estaban repartidos entre el observador, el banner y la
// marca, y delega la lectura en el parser de siempre.

import type { Plataforma, PuntoDeInsercion } from "../plataforma";
import {
  extraerCasillaPropia,
  extraerDatosDeFila,
  extraerDatosDeTarjeta,
  extraerFilas,
  extraerTarjetas,
} from "./parser";

/** Punto de insercion de la marca dentro de la fila, del mejor al peor.
 *
 * Primero pegada al asunto, despues al arranque de la celda del asunto, y solo
 * como ultimo recurso al final de la ultima celda. Nunca la primera celda: ahi
 * viven la casilla de seleccion y la estrella (ver src/ui/marca.ts). */
function puntoDeLaMarca(fila: Element): PuntoDeInsercion | null {
  const asunto = fila.querySelector("span.bog");
  if (asunto?.parentElement) return { padre: asunto.parentElement, antesDe: asunto };
  const celda = fila.querySelector("td.xY, td.xT");
  if (celda) return { padre: celda, antesDe: celda.firstChild };
  const celdas = Array.from(fila.querySelectorAll("td"));
  if (celdas.length > 1) return { padre: celdas[celdas.length - 1], antesDe: null };
  return null;
}

export const GMAIL: Plataforma = {
  nombre: "gmail",
  regionPrincipal: (documento) => documento.querySelector('div[role="main"]'),
  tarjetas: (region) => extraerTarjetas(region),
  // Sin cuerpo no es un mensaje expandido: los colapsados de un hilo tambien
  // llevan data-message-id.
  tieneCuerpo: (tarjeta) => !!tarjeta.querySelector("div.a3s"),
  extraerDatosDeTarjeta,
  extraerFilas,
  extraerDatosDeFila,
  extraerCasillaPropia,
  puntoDelBanner(tarjeta) {
    const cuerpo = tarjeta.querySelector("div.a3s");
    if (!cuerpo?.parentElement) return null;
    return { padre: cuerpo.parentElement, antesDe: cuerpo };
  },
  puntoDeLaMarca,
};
