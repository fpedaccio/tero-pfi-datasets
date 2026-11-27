// Presentacion de los niveles de riesgo.
//
// Vive en un solo lugar para que la escala de color sea consistente en toda la
// interfaz. Un usuario que aprendio que el naranja significa "verificar antes de
// actuar" no debe encontrarse el mismo naranja significando otra cosa dos
// pantallas despues.
//
// Cada nivel lleva ademas etiqueta y descripcion en texto: el color por si solo
// no comunica a quien no lo distingue, y la alerta tiene que entenderse sin
// formacion en seguridad.
//
// Las consignas estan en voseo y en segunda persona -"No respondas ni hagas lo
// que pide"- y no en infinitivo. Son la unica linea que alguien apurado lee
// entera, y un infinitivo suena a manual de procedimiento: hay que decirle a la
// persona que haga algo, no describir lo que corresponde hacer. Ojo que estas
// cuatro cadenas se ven en dos pantallas -la bandeja y el panel-, asi que un
// cambio aca se nota en las dos.
//
// Los cuatro tonos salen de la paleta de estado de la referencia visual, y cada
// uno se declara en tres registros -vivo, texto y velo- porque el vivo no pasa
// contraste como texto sobre papel. Ver globals.css.

import type { RiskLevel } from "./types";

interface LevelStyle {
  etiqueta: string;
  descripcion: string;
  /** Que hacer, en una linea, para quien no sabe de seguridad. */
  consigna: string;
  texto: string;
  fondo: string;
  borde: string;
  punto: string;
  barra: string;
}

export const NIVELES: Record<RiskLevel, LevelStyle> = {
  limpio: {
    etiqueta: "Limpio",
    descripcion: "Sin indicios de fraude",
    consigna: "Podés tratarlo como un correo normal.",
    texto: "text-limpio-texto",
    fondo: "bg-limpio-velo",
    borde: "border-limpio-borde",
    punto: "bg-limpio",
    barra: "bg-limpio",
  },
  sospechoso: {
    etiqueta: "Sospechoso",
    descripcion: "Algo fuera de lo habitual",
    consigna: "Leelo con atención antes de responder.",
    texto: "text-sospechoso-texto",
    fondo: "bg-sospechoso-velo",
    borde: "border-sospechoso-borde",
    punto: "bg-sospechoso",
    barra: "bg-sospechoso",
  },
  riesgoso: {
    etiqueta: "Riesgoso",
    descripcion: "Probablemente sea un fraude",
    consigna: "Llamá por teléfono para confirmar antes de hacer nada.",
    texto: "text-riesgoso-texto",
    fondo: "bg-riesgoso-velo",
    borde: "border-riesgoso-borde",
    punto: "bg-riesgoso",
    barra: "bg-riesgoso",
  },
  critico: {
    etiqueta: "Crítico",
    descripcion: "Indicios graves de fraude",
    consigna: "No respondas ni hagas lo que pide.",
    texto: "text-critico-texto",
    fondo: "bg-critico-velo",
    borde: "border-critico-borde",
    punto: "bg-critico",
    barra: "bg-critico",
  },
};

export function nivelStyle(level: RiskLevel | null | undefined): LevelStyle {
  return NIVELES[level ?? "limpio"];
}

/** Color de una barra segun su puntaje crudo, en la misma escala que los niveles. */
export function colorPorPuntaje(score: number): string {
  if (score >= 0.8) return "bg-critico";
  if (score >= 0.6) return "bg-riesgoso";
  if (score >= 0.35) return "bg-sospechoso";
  return "bg-limpio";
}

/** Como se llama cada capa en pantalla.
 *
 * Son los nombres de la arquitectura dichos en castellano. Los tecnicos
 * -"Conductual del remitente", "Grafo de relaciones", "Dominios
 * homograficos"- describen el mecanismo; estos describen lo que la capa mira,
 * que es lo unico que le sirve a quien lee una alerta.
 *
 * **Este es el unico lugar donde se escriben.** Llegaron a existir tres juegos
 * distintos a la vez -uno aca, otro en la pantalla de Ajustes y otro en la
 * extension- y que la misma capa se llame de tres formas segun donde se la
 * mire es peor que la jerga: hace dudar de si son el mismo sistema. */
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

export function fechaCorta(iso: string): string {
  const date = new Date(iso);
  return date.toLocaleString("es-AR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fechaLarga(iso: string): string {
  const date = new Date(iso);
  return date.toLocaleString("es-AR", {
    weekday: "long",
    day: "numeric",
    month: "long",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fechaDia(iso: string): string {
  return new Date(iso).toLocaleDateString("es-AR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

/** Solo el dia y el mes, para el eje de un grafico diario.
 *
 * El panel cortaba la fecha a mano -`"2026-11-06".slice(5)`- y mostraba
 * "11-06", o sea mes y dia, debajo de columnas que el resto del producto
 * fechaba al reves: en la misma pantalla convivian el 06/11 de fechaCorta y el
 * 11-06 del grafico. Se parte la cadena en lugar de construir una fecha: el
 * dia llega sin hora y `new Date("2026-11-06")` lo lee en UTC, asi que en
 * Argentina la columna pasaria a rotularse con el dia anterior. */
export function fechaDiaMes(dia: string): string {
  const [, mes, numero] = dia.split("-");
  return mes && numero ? `${numero}/${mes}` : dia;
}

/** Un recuento, con el separador de miles de es-AR.
 *
 * Existe porque las cifras del producto se formateaban cada una por su cuenta:
 * Empresa escribia 12.480 y la misma clase de recuento aparecia como 12480 en
 * Equipo, en Contexto y en el Panel. Un numero que cambia de forma segun la
 * pantalla se lee como si fuera otro numero. */
export function cifra(valor: number): string {
  return valor.toLocaleString("es-AR");
}
