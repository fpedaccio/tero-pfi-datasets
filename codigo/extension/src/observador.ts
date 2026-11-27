// Deteccion de mensajes y de filas en el DOM vivo de la casilla web.
//
// Un MutationObserver acotado a la region principal que indica la plataforma
// (div[role="main"] en Gmail, el modulo de correo en Outlook en la Web) mas el
// evento hashchange, con un debounce de 300 ms: las dos casillas disparan
// rafagas de cientos de mutaciones al abrir un hilo y barrer el DOM en cada una
// congelaria la bandeja. El observador no conoce ningun selector: todo lo que
// lee del DOM pasa por la plataforma (src/plataforma.ts). Lo ya procesado queda marcado con un
// atributo (data-tero-estado para las tarjetas, data-tero-fila para las filas)
// y no se vuelve a visitar.
//
// Hay dos observadores porque son dos vistas distintas: el de tarjetas trabaja
// sobre el mensaje abierto y pide de a uno, el de lista trabaja sobre el buzon y
// pide de a lotes. Comparten la maquinaria de anclaje y debounce (vigilarMain) y
// nada mas.

import type { Plataforma } from "./plataforma";

export const ATRIBUTO_DE_ESTADO = "data-tero-estado";
export type EstadoDeTarjeta = "analizando" | "listo" | "error";

export const ATRIBUTO_DE_FILA = "data-tero-fila";
export type EstadoDeFila = "pendiente" | "listo" | "sin-dato" | "error";

const RETRASO_MS = 300;
const REINTENTO_SIN_MAIN_MS = 1000;

/** Filas por pedido. El backend acepta 60 (AnalyzeLoteIn.mensajes tiene
 * max_length=60) y una pantalla de la lista son unas 50: se deja el margen para
 * que un buzon con la vista compacta no rebote con un 422. */
export const TAMANO_DE_LOTE = 50;

/** Cuanto mas alla del borde de la ventana se considera "visible" una fila. Un
 * poco de anticipacion evita que la marca aparezca recien cuando el usuario ya
 * esta leyendo la fila. */
const MARGEN_VISIBLE_PX = 300;

// ---------------------------------------------------------------------------
// Maquinaria comun
// ---------------------------------------------------------------------------

interface Vigilancia {
  documento: Document;
  plataforma: Plataforma;
  /** Se invoca (con debounce) cada vez que algo cambio dentro de main. */
  alBarrer: (principal: Element) => void;
  /** Eventos de la ventana que ademas de las mutaciones disparan un barrido. */
  eventos: Array<{ nombre: string; captura?: boolean }>;
}

/** Ancla un MutationObserver a la region principal y llama a alBarrer con debounce.
 * Devuelve una funcion para detener la observacion (la usan los tests y el
 * interruptor de las opciones). */
function vigilarMain(vigilancia: Vigilancia): () => void {
  const { documento } = vigilancia;
  let temporizador: ReturnType<typeof setTimeout> | null = null;
  let regionObservada: Element | null = null;
  let detenido = false;

  const observador = new MutationObserver(() => programar());

  function barrer(): void {
    try {
      const principal = vigilancia.plataforma.regionPrincipal(documento);
      if (!principal) {
        // La casilla todavia esta cargando: reintentar hasta que exista la region.
        if (!detenido) setTimeout(() => programar(), REINTENTO_SIN_MAIN_MS);
        return;
      }
      // Al navegar, la casilla puede reemplazar la region entera: reanclar.
      if (principal !== regionObservada) {
        observador.disconnect();
        observador.observe(principal, { childList: true, subtree: true });
        regionObservada = principal;
      }
      vigilancia.alBarrer(principal);
    } catch (error) {
      console.warn("[tero] fallo el barrido del DOM de la casilla", error);
    }
  }

  function programar(): void {
    if (detenido) return;
    if (temporizador) clearTimeout(temporizador);
    temporizador = setTimeout(() => {
      temporizador = null;
      barrer();
    }, RETRASO_MS);
  }

  const ventana = documento.defaultView;
  const oyente = () => programar();
  for (const evento of vigilancia.eventos) {
    ventana?.addEventListener(evento.nombre, oyente, evento.captura ?? false);
  }

  barrer();

  return () => {
    detenido = true;
    if (temporizador) clearTimeout(temporizador);
    observador.disconnect();
    for (const evento of vigilancia.eventos) {
      ventana?.removeEventListener(evento.nombre, oyente, evento.captura ?? false);
    }
  };
}

// ---------------------------------------------------------------------------
// Observador de tarjetas (mensaje abierto)
// ---------------------------------------------------------------------------

export interface OpcionesDelObservador {
  /** Se invoca una vez por tarjeta de mensaje sin data-tero-estado. */
  alEncontrarTarjeta: (tarjeta: Element) => void;
  plataforma: Plataforma;
  raiz?: Document;
}

/** Arranca la observacion. Devuelve una funcion para detenerla (tests). */
export function iniciarObservador(opciones: OpcionesDelObservador): () => void {
  return vigilarMain({
    documento: opciones.raiz ?? document,
    plataforma: opciones.plataforma,
    eventos: [{ nombre: "hashchange" }],
    alBarrer(principal) {
      const nuevas = opciones.plataforma
        .tarjetas(principal)
        .filter((tarjeta) => !tarjeta.hasAttribute(ATRIBUTO_DE_ESTADO));
      nuevas.forEach((tarjeta) => {
        try {
          opciones.alEncontrarTarjeta(tarjeta);
        } catch (error) {
          console.warn("[tero] fallo el procesamiento de una tarjeta", error);
        }
      });
    },
  });
}

// ---------------------------------------------------------------------------
// Observador de la lista (buzon)
// ---------------------------------------------------------------------------

/** Si la fila esta a la vista (con margen).
 *
 * Ante la duda, visible. Un rect en cero significa que el navegador todavia no
 * hizo el layout -o que estamos en jsdom, que nunca lo hace-, y en ese caso no
 * hay informacion para descartar la fila: descartarla dejaria la lista sin
 * marcar por una medicion que no existe. */
export function esFilaVisible(fila: Element, ventana: Window | null | undefined): boolean {
  try {
    const medir = (fila as HTMLElement).getBoundingClientRect;
    if (typeof medir !== "function") return true;
    const rect = medir.call(fila as HTMLElement);
    if (!rect || (rect.width === 0 && rect.height === 0)) return true;
    const alto = ventana?.innerHeight ?? 0;
    if (!alto) return true;
    return rect.bottom > -MARGEN_VISIBLE_PX && rect.top < alto + MARGEN_VISIBLE_PX;
  } catch {
    return true;
  }
}

export interface OpcionesDelObservadorDeLista {
  /** Se invoca con un lote de hasta TAMANO_DE_LOTE filas visibles sin marcar. */
  alEncontrarFilas: (filas: Element[]) => void;
  plataforma: Plataforma;
  raiz?: Document;
}

/** Arranca la observacion de la vista de lista. Devuelve una funcion para
 * detenerla: la usa el interruptor "Marcar el riesgo en la lista del buzon"
 * cuando el usuario lo apaga en caliente.
 *
 * Escucha scroll ademas de hashchange porque en la lista el scroll SI trae
 * trabajo nuevo: la casilla agrega filas al final y el usuario espera que se marquen.
 * Va en fase de captura porque el scroll de la lista no burbujea hasta window. */
export function iniciarObservadorDeLista(opciones: OpcionesDelObservadorDeLista): () => void {
  const documento = opciones.raiz ?? document;

  return vigilarMain({
    documento,
    plataforma: opciones.plataforma,
    eventos: [{ nombre: "hashchange" }, { nombre: "scroll", captura: true }],
    alBarrer() {
      const pendientes = opciones.plataforma.extraerFilas(documento).filter((fila) => {
        try {
          if (fila.hasAttribute(ATRIBUTO_DE_FILA)) return false;
          return esFilaVisible(fila, documento.defaultView);
        } catch {
          return false;
        }
      });
      if (pendientes.length === 0) return;

      for (let desde = 0; desde < pendientes.length; desde += TAMANO_DE_LOTE) {
        const lote = pendientes.slice(desde, desde + TAMANO_DE_LOTE);
        try {
          opciones.alEncontrarFilas(lote);
        } catch (error) {
          console.warn("[tero] fallo el procesamiento de un lote de filas", error);
        }
      }
    },
  });
}

// ---------------------------------------------------------------------------
// Cola con concurrencia acotada
// ---------------------------------------------------------------------------

export interface Cola {
  encolar(tarea: () => Promise<void>): void;
}

/** Cola simple con concurrencia maxima. Abrir un hilo largo encola muchas
 * tarjetas de golpe; limitar a 2 pedidos simultaneos evita castigar a la API
 * (la capa semantica puede tardar cientos de ms por correo). */
export function crearCola(concurrencia = 2): Cola {
  const pendientes: Array<() => Promise<void>> = [];
  let activas = 0;

  function drenar(): void {
    while (activas < concurrencia && pendientes.length > 0) {
      const tarea = pendientes.shift()!;
      activas += 1;
      tarea()
        .catch((error) => console.warn("[tero] fallo una tarea de la cola", error))
        .finally(() => {
          activas -= 1;
          drenar();
        });
    }
  }

  return {
    encolar(tarea) {
      pendientes.push(tarea);
      drenar();
    },
  };
}
