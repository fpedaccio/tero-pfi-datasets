// Outlook en la Web detras de la interfaz de plataforma. Toda la lectura vive
// en ./parser.ts; aca solo se decide donde se pinta.

import type { Plataforma } from "../plataforma";
import {
  extraerCasillaPropia,
  extraerDatosDeFila,
  extraerDatosDeTarjeta,
  extraerFilas,
  extraerNodoDelAsuntoDeFila,
  extraerNodoDelCuerpo,
  extraerRegionPrincipal,
  extraerTarjetas,
} from "./parser";

export const OUTLOOK: Plataforma = {
  nombre: "outlook",
  regionPrincipal: extraerRegionPrincipal,
  tarjetas: (region) => extraerTarjetas(region),
  tieneCuerpo: (tarjeta) => extraerNodoDelCuerpo(tarjeta) !== null,
  extraerDatosDeTarjeta,
  extraerFilas,
  extraerDatosDeFila,
  extraerCasillaPropia,
  // El banner va arriba del cuerpo, debajo del encabezado del mensaje: igual
  // que en Gmail, lo primero que se lee del correo es la advertencia.
  puntoDelBanner(tarjeta) {
    const cuerpo = extraerNodoDelCuerpo(tarjeta);
    if (!cuerpo?.parentElement) return null;
    return { padre: cuerpo.parentElement, antesDe: cuerpo };
  },
  // Pegada al asunto. La fila de Outlook pone los controles (marcar, borrar,
  // fijar) al pasar el mouse sobre el extremo derecho: el asunto no se tapa.
  puntoDeLaMarca(fila) {
    const asunto = extraerNodoDelAsuntoDeFila(fila);
    if (!asunto?.parentElement) return null;
    return { padre: asunto.parentElement, antesDe: asunto };
  },
};
