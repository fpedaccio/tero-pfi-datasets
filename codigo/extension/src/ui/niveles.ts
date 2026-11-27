// Espejo de la escala visual del panel.
//
// Fuentes: frontend/src/lib/riesgo.ts (NIVELES, colorPorPuntaje, NOMBRES_DE_CAPA,
// RESPALDOS) y la seccion "escala de riesgo" de frontend/src/app/globals.css
// (los hex). Los colores estan hardcodeados porque el banner vive en un Shadow
// DOM dentro de Gmail y no puede leer las variables CSS del panel. Si cambia la
// escala alla, cambiarla aca: un usuario que aprendio que el naranja significa
// "verificar antes de actuar" no debe encontrarse otro naranja en Gmail.
//
// Las cuatro consignas son **palabra por palabra** las de lib/riesgo.ts, en
// voseo y en segunda persona. Es la unica linea que alguien apurado lee entera,
// y leer una consigna distinta en Gmail y en el panel para el mismo nivel es
// peor que no leerla: deja la duda de si son dos sistemas distintos.
//
// Los valores de este archivo son los del manual de marca (PFI 2026), no los
// del sistema anterior: el verde de la posta, el Ambar Aviso, el naranja
// intermedio y el Rojo Tero. La regla del rojo (docs/marca-interfaz.md) manda
// sobre todo lo demas: #F34727 aparece UNICAMENTE en el nivel critico, nunca
// como adorno, nunca en un estado de error.

import type { NivelDeRiesgo } from "../comun/tipos";

export interface EstiloDeNivel {
  etiqueta: string;
  descripcion: string;
  /** Que hacer, en una linea, para quien no sabe de seguridad. */
  consigna: string;
  /** Color vivo: puntos y barras. No pasa contraste como texto. */
  vivo: string;
  /** Version oscura, apta para texto. */
  texto: string;
  /** Velo para fondos. */
  velo: string;
  borde: string;
}

export const NIVELES: Record<NivelDeRiesgo, EstiloDeNivel> = {
  limpio: {
    etiqueta: "Limpio",
    descripcion: "Sin indicios de fraude",
    consigna: "Podés tratarlo como un correo normal.",
    vivo: "#2f9e68",
    texto: "#1b6342",
    velo: "rgba(47, 158, 104, 0.12)",
    borde: "rgba(47, 158, 104, 0.34)",
  },
  sospechoso: {
    etiqueta: "Sospechoso",
    descripcion: "Algo fuera de lo habitual",
    consigna: "Leelo con atención antes de responder.",
    vivo: "#eb9e00",
    texto: "#8a5d05",
    velo: "rgba(235, 158, 0, 0.14)",
    borde: "rgba(235, 158, 0, 0.4)",
  },
  riesgoso: {
    etiqueta: "Riesgoso",
    descripcion: "Probablemente sea un fraude",
    consigna: "Llamá por teléfono para confirmar antes de hacer nada.",
    vivo: "#e2621f",
    texto: "#9e3c0a",
    velo: "rgba(226, 98, 31, 0.12)",
    borde: "rgba(226, 98, 31, 0.38)",
  },
  critico: {
    etiqueta: "Crítico",
    descripcion: "Indicios graves de fraude",
    consigna: "No respondas ni hagas lo que pide.",
    // Rojo Tero: el ojo del isotipo y el grito. Solo aca.
    vivo: "#f34727",
    texto: "#b82f14",
    velo: "rgba(243, 71, 39, 0.12)",
    borde: "rgba(243, 71, 39, 0.38)",
  },
};

/* -------------------------------------------------------------------------- */
/* Paleta de marca                                                             */
/* -------------------------------------------------------------------------- */

// Los tokens del sistema visual, copiados a mano de frontend/src/app/globals.css.
// En la extension no hay Tailwind ni variables heredadas -el Shadow DOM dentro
// de Gmail arranca con `all: initial`-, asi que el unico contrato posible es
// que estos hexadecimales sean exactamente los de alla. Si se tocan en
// globals.css, se tocan aca.
export const MARCA = {
  /** El papel de la marca. Fondo de toda superficie de Tero. */
  hueso: "#f9f6ed",
  /** Tarjetas: sube apenas sobre el hueso, nunca a blanco puro. */
  panel: "#fffdf8",
  /** Pies de tarjeta y superficies hundidas. */
  panelAlto: "#f2ede1",
  /** Verde Monte: el color primario. Lo solido y afirmativo se dibuja aca. */
  monte: "#0a2616",
  monteAlto: "#15402a",
  /** Texto principal: casi negro, pero calido. */
  tinta: "#1a150e",
  tintaSuave: "#4e5a52",
  tintaTenue: "#646e63",
  /** Verde medio para foco, enlaces y seleccion. */
  acento: "#1f6b45",
  borde: "rgba(26, 21, 14, 0.14)",
  bordeSuave: "rgba(26, 21, 14, 0.08)",
  /** Sombra escasa y verdosa, nunca gris. */
  sombra: "0 1px 2px rgba(10, 38, 22, 0.18)",
} as const;

/** La pila tipografica de la marca.
 *
 * Bricolage para la voz alta y Work Sans para la interfaz, igual que el panel.
 * Las dos vienen en el paquete y las carga `ui/fuentes.ts` bajo nombres
 * propios -"Tero Display" y "Tero Texto"- para no encimarse con nada que Gmail
 * pueda estar usando. Detras quedan las familias reales, por si el usuario las
 * tiene instaladas, y despues el sistema: si la carga falla, el banner se
 * dibuja igual y la marca se sostiene con el color, la forma y el isotipo. */
export const FUENTE_TEXTO =
  '"Tero Texto", "Work Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
export const FUENTE_DISPLAY = `"Tero Display", "Bricolage Grotesque", ${FUENTE_TEXTO}`;

export function estiloDeNivel(nivel: string | null | undefined): EstiloDeNivel {
  return NIVELES[(nivel ?? "limpio") as NivelDeRiesgo] ?? NIVELES.limpio;
}

/** Color vivo de una barra segun su puntaje crudo, con los mismos cortes que
 * colorPorPuntaje de frontend/src/lib/riesgo.ts (0.8 / 0.6 / 0.35). */
export function colorPorPuntaje(puntaje: number): string {
  if (puntaje >= 0.8) return NIVELES.critico.vivo;
  if (puntaje >= 0.6) return NIVELES.riesgoso.vivo;
  if (puntaje >= 0.35) return NIVELES.sospechoso.vivo;
  return NIVELES.limpio.vivo;
}

/* -------------------------------------------------------------------------- */
/* El isotipo                                                                  */
/* -------------------------------------------------------------------------- */

// Los trazados son los del manual de marca, transcritos de
// frontend/src/components/Marca.tsx (que a su vez los toma de isotypetero.svg).
// Viven en este archivo -y no en banner.ts- por la misma razon que los colores:
// es el espejo del sistema visual del panel, y tener dos teros distintos -uno en
// el panel y otro en Gmail- es tener dos marcas.
//
// Tres cosas que no se pueden tocar sin romper el isotipo:
//
// 1. Es **apaisado** (252x111, 2,27:1). Se mide por el ancho y la altura sale
//    sola. Encerrarlo en una caja cuadrada lo deja flotando chiquito en el medio.
// 2. El ojo es un **hueco** (fill-rule evenodd sobre el trazado de la cabeza),
//    no un punto pintado: asi el mismo dibujo sirve sobre Monte, sobre hueso y
//    sobre lo que sea.
// 3. Se dibuja en `currentColor`, para que lo tine el contenedor.
const TRAZADOS_DEL_ISOTIPO = [
  // Arranque del copete, sobre el lomo.
  "M72.0713 45.31C75.2467 27.5813 86.8446 12.7933 102.545 5.2983C103.182 4.99034 103.827 4.69837 104.476 4.42041L72.0713 45.31Z",
  // La cabeza. El subtrazado interior es el ojo: con evenodd queda calado.
  "M126.016 0C149.391 0 169.349 14.722 177.233 35.4603C179.553 41.5805 180.829 48.2196 180.829 55.1617C180.829 58.5212 180.529 61.8178 179.956 65.0123C175.34 90.7779 152.944 110.326 126.016 110.326C95.7436 110.326 71.2021 85.6286 71.2021 55.1617C71.2021 51.8001 71.4991 48.5065 72.071 45.31L104.476 4.42041C111.091 1.57379 118.37 0 126.016 0ZM133.084 19.7054C123.777 20.1853 116.372 27.9303 116.372 37.415C116.372 47.2077 124.263 55.1467 133.992 55.1467C143.723 55.1467 151.609 47.2077 151.609 37.415C151.609 27.9273 144.207 20.1823 134.897 19.7054L133.992 19.6824L133.084 19.7054Z",
  // El copete tendido hacia atras: el rasgo que distingue al tero.
  "M72.0714 45.31C75.2468 27.5814 86.8447 12.7933 102.545 5.29834L3.23518 51.3012C0.54568 52.5251 -1.38196 57.0804 1.25955 58.4083C12.0066 63.8186 26.3899 63.6006 37.5448 59.1022L72.0714 45.31Z",
  // El pico.
  "M177.233 35.4605C179.554 41.5807 180.83 48.2198 180.83 55.1619C180.83 58.5214 180.53 61.818 179.957 65.0126L223.081 41.4297C226.71 39.448 225.211 33.8967 221.083 34.0297L177.233 35.4605Z",
];

/** El isotipo como SVG, listo para insertar.
 *
 * `ojo: "grito"` rellena el hueco del ojo con Rojo Tero. Es el unico caso en
 * que la marca se pinta y esta reservado a la alerta critica: ver la regla del
 * rojo en docs/marca-interfaz.md.
 *
 * Devuelve un elemento ya construido (no una cadena para innerHTML) por la
 * misma disciplina que el resto del banner: nada se interpola como HTML dentro
 * de Gmail. Aca no habria dato del correo que interpolar, pero la regla vale
 * mas cuando no admite excepciones comodas. */
export function crearIsotipo(ancho: number, ojo: "hueco" | "grito" = "hueco"): SVGElement {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 252 111");
  svg.setAttribute("fill", "none");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  // Solo el ancho: la altura la resuelve el viewBox y la proporcion queda sana.
  svg.setAttribute("width", String(ancho));
  svg.style.setProperty("width", `${ancho}px`);
  svg.style.setProperty("height", "auto");
  svg.style.setProperty("flex", "none");
  svg.style.setProperty("display", "block");

  for (const d of TRAZADOS_DEL_ISOTIPO) {
    const trazo = document.createElementNS(NS, "path");
    trazo.setAttribute("d", d);
    trazo.setAttribute("fill-rule", "evenodd");
    trazo.setAttribute("clip-rule", "evenodd");
    trazo.setAttribute("fill", "currentColor");
    svg.appendChild(trazo);
  }

  if (ojo === "grito") {
    const pupila = document.createElementNS(NS, "circle");
    pupila.setAttribute("cx", "133.99");
    pupila.setAttribute("cy", "37.42");
    pupila.setAttribute("r", "17.62");
    pupila.setAttribute("fill", NIVELES.critico.vivo);
    svg.appendChild(pupila);
  }

  return svg;
}

export const NOMBRES_DE_CAPA: Record<number, string> = {
  1: "Cómo escribe habitualmente",
  2: "Con quién se escribe tu empresa",
  3: "Dominios que imitan a otro",
  4: "Horarios fuera de lo normal",
  5: "Qué pide el mensaje",
};

export const RESPALDOS: Record<string, string> = {
  beto: "BETO afinado",
  baseline: "TF-IDF + reg. logistica",
  lexicon: "lexico (sin modelo entrenado)",
};

export function nombreDeRespaldo(backend: string): string {
  return RESPALDOS[backend] ?? backend;
}
