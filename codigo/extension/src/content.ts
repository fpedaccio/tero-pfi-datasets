// Orquestador del content script.
//
// Une las piezas: el observador detecta tarjetas, la plataforma (Gmail u
// Outlook en la Web, elegida por el host de la pestania) las lee, el banner
// pinta y el service worker consulta a la API. Regla de oro del archivo entero:
// toda excepcion se traga con console.warn("[tero] ...") - la extension JAMAS
// rompe la casilla. Un usuario sin backend corriendo tiene que poder seguir
// leyendo su correo como si la extension no existiera.

import {
  ABRIR_OPCIONES,
  ANALIZAR,
  ANALIZAR_LOTE,
  REPORTAR,
  type RespuestaAnalizar,
  type RespuestaAnalizarLote,
  type RespuestaReportar,
} from "./comun/mensajes";
import {
  CONFIGURACION_POR_DEFECTO,
  type AccionDeRespuesta,
  type DatosDeFila,
  type DatosDelMensaje,
} from "./comun/tipos";
import {
  ATRIBUTO_DE_ESTADO,
  ATRIBUTO_DE_FILA,
  crearCola,
  iniciarObservador,
  iniciarObservadorDeLista,
  type EstadoDeFila,
  type EstadoDeTarjeta,
} from "./observador";
import { elegirPlataforma, type Plataforma } from "./plataforma";
import { asegurarFuentes } from "./ui/fuentes";
import { montarBanner, type Banner, type Responder } from "./ui/banner";
import { montarMarca, quitarMarcas } from "./ui/marca";

const cola = crearCola(2);

// El manifest solo inyecta este script en Gmail y en Outlook en la Web, asi que
// la plataforma siempre deberia resolverse; si no, principal() no arranca nada.
const plataforma: Plataforma | null = elegirPlataforma(location.hostname);

// Consentimiento del primer uso: hasta que el flag no este guardado, NADA
// viaja al backend. El parser corre localmente (necesita el DOM para saber que
// hay un mensaje), pero el pedido de analisis recien se encola tras el click
// en "Activar el analisis".
let consentimiento = false;
const esperandoConsentimiento: Array<{ datos: DatosDelMensaje; banner: Banner; tarjeta: Element }> =
  [];

async function leerConsentimiento(): Promise<boolean> {
  try {
    const guardado = await chrome.storage.local.get({ privacidadAceptada: false });
    return Boolean(guardado.privacidadAceptada);
  } catch (error) {
    console.warn("[tero] no se pudo leer el consentimiento", error);
    return false;
  }
}

async function aceptarConsentimiento(): Promise<void> {
  consentimiento = true;
  try {
    await chrome.storage.local.set({ privacidadAceptada: true });
  } catch (error) {
    console.warn("[tero] no se pudo guardar el consentimiento", error);
  }
  // Todas las tarjetas que quedaron mostrando el aviso pasan a analizarse.
  while (esperandoConsentimiento.length > 0) {
    const pendiente = esperandoConsentimiento.shift()!;
    encolarAnalisis(pendiente.tarjeta, pendiente.banner, pendiente.datos);
  }
  // El consentimiento tambien habilita la lista: el unico lugar donde se puede
  // aceptar es el banner, asi que hasta este momento el buzon no se toco.
  sincronizarObservadorDeLista();
}

// ---------------------------------------------------------------------------
// Casilla propia
// ---------------------------------------------------------------------------

let casillaMemo = "";

/** Casilla del usuario: cacheada en storage tras la primera deteccion, porque
 * el control de cuenta puede no estar renderizado en todas las vistas. La clave
 * lleva el nombre de la plataforma: quien usa Gmail y Outlook tiene dos
 * casillas, y la de una no sirve para analizar el correo de la otra. */
async function obtenerCasilla(): Promise<string> {
  if (casillaMemo) return casillaMemo;
  if (!plataforma) return "";
  // Gmail conserva la clave historica para no perder lo ya detectado.
  const claveDeCache =
    plataforma.nombre === "gmail" ? "casillaDetectada" : `casillaDetectada:${plataforma.nombre}`;
  try {
    const guardado = await chrome.storage.local.get({ [claveDeCache]: "" });
    if (guardado[claveDeCache]) {
      casillaMemo = String(guardado[claveDeCache]);
      return casillaMemo;
    }
  } catch (error) {
    console.warn("[tero] no se pudo leer la casilla cacheada", error);
  }
  const detectada = plataforma.extraerCasillaPropia(document);
  if (detectada) {
    casillaMemo = detectada;
    try {
      await chrome.storage.local.set({ [claveDeCache]: detectada });
    } catch (error) {
      console.warn("[tero] no se pudo cachear la casilla", error);
    }
    return detectada;
  }
  // Vacia: el service worker cae al campo manual "Tu casilla" de las opciones.
  return "";
}

// ---------------------------------------------------------------------------
// Analisis de una tarjeta
// ---------------------------------------------------------------------------

function marcar(tarjeta: Element, estado: EstadoDeTarjeta): void {
  try {
    tarjeta.setAttribute(ATRIBUTO_DE_ESTADO, estado);
  } catch (error) {
    console.warn("[tero] no se pudo marcar la tarjeta", error);
  }
}

function abrirOpciones(): void {
  try {
    void chrome.runtime.sendMessage({ tipo: ABRIR_OPCIONES });
  } catch (error) {
    console.warn("[tero] no se pudieron abrir las opciones", error);
  }
}

/** Responder por un correo de la bandeja: el pedido lo hace el service worker,
 * que es el unico que tiene el token. Devuelve null si quedo registrado. */
function responderPor(messageId: number): Responder {
  return async (accion: AccionDeRespuesta) => {
    try {
      const respuesta = (await chrome.runtime.sendMessage({
        tipo: REPORTAR,
        messageId,
        accion,
      })) as RespuestaReportar | undefined;
      if (respuesta?.ok) return null;
      if (respuesta && !respuesta.ok && respuesta.error.codigo === "NO_AUTORIZADO") {
        return "Tero no te dejó registrar la respuesta: revisá la clave en las opciones.";
      }
      return "No se pudo registrar tu respuesta. Probá de nuevo.";
    } catch (error) {
      console.warn("[tero] fallo el envio de la respuesta", error);
      return "No se pudo registrar tu respuesta. Probá de nuevo.";
    }
  };
}

function encolarAnalisis(tarjeta: Element, banner: Banner, datos: DatosDelMensaje): void {
  cola.encolar(async () => {
    try {
      banner.mostrarCargando();
      const casilla = await obtenerCasilla();
      const respuesta = (await chrome.runtime.sendMessage({
        tipo: ANALIZAR,
        clave: datos.clave,
        remitente: datos.remitente,
        asunto: datos.asunto,
        cuerpo: datos.cuerpo,
        casilla,
      })) as RespuestaAnalizar | undefined;

      if (respuesta && respuesta.ok) {
        const { message_id: messageId } = respuesta.datos;
        banner.mostrarVeredicto(
          respuesta.datos,
          typeof messageId === "number" ? responderPor(messageId) : undefined,
        );
        marcar(tarjeta, "listo");
        return;
      }

      const error = respuesta && !respuesta.ok
        ? respuesta.error
        : { codigo: "RED" as const, detalle: "El service worker no respondio." };
      banner.mostrarError(error, {
        reintentar: () => encolarAnalisis(tarjeta, banner, datos),
        abrirOpciones,
      });
      marcar(tarjeta, "error");
    } catch (excepcion) {
      console.warn("[tero] fallo el analisis de una tarjeta", excepcion);
      try {
        banner.mostrarError(
          { codigo: "RED", detalle: String(excepcion) },
          { reintentar: () => encolarAnalisis(tarjeta, banner, datos), abrirOpciones },
        );
      } catch (otra) {
        console.warn("[tero] tampoco se pudo pintar el error", otra);
      }
      marcar(tarjeta, "error");
    }
  });
}

function procesarTarjeta(tarjeta: Element): void {
  try {
    if (!plataforma) return;
    // Sin cuerpo no es un mensaje expandido (en un hilo, los colapsados tambien
    // son tarjetas). Se deja SIN marcar: cuando el usuario lo expanda, la
    // mutacion lo trae de nuevo.
    if (!plataforma.tieneCuerpo(tarjeta)) return;

    const datos = plataforma.extraerDatosDeTarjeta(tarjeta, document);
    if (!datos) {
      // DOM inesperado: se marca para no reintentar en loop con cada mutacion.
      console.warn("[tero] tarjeta con estructura desconocida; se omite");
      marcar(tarjeta, "error");
      return;
    }

    const banner = montarBanner(tarjeta, plataforma);
    if (!banner) {
      console.warn("[tero] no hubo donde montar el banner; se omite");
      marcar(tarjeta, "error");
      return;
    }

    marcar(tarjeta, "analizando");

    if (!consentimiento) {
      esperandoConsentimiento.push({ tarjeta, banner, datos });
      banner.mostrarConsentimiento(() => {
        void aceptarConsentimiento();
      });
      return;
    }

    encolarAnalisis(tarjeta, banner, datos);
  } catch (error) {
    console.warn("[tero] fallo el procesamiento de la tarjeta", error);
  }
}

// ---------------------------------------------------------------------------
// Marcado de la lista del buzon
// ---------------------------------------------------------------------------
//
// El veredicto de la fila se calcula con el remitente, el asunto y un fragmento
// de unos cien caracteres: es una lectura preliminar y mas debil que la del
// mensaje abierto. Cuando el usuario abre el correo, el banner analiza el cuerpo
// completo y manda. Que el banner diga algo distinto de la marca de la lista es
// esperado -mas evidencia, mejor veredicto- y no un bug.

let marcarLista = CONFIGURACION_POR_DEFECTO.marcarLista;
let detenerObservadorDeLista: (() => void) | null = null;

function marcarFila(fila: Element, estado: EstadoDeFila): void {
  try {
    fila.setAttribute(ATRIBUTO_DE_FILA, estado);
  } catch (error) {
    console.warn("[tero] no se pudo marcar la fila", error);
  }
}

/** Deja las filas del lote en un estado terminal cuando el analisis no llego.
 *
 * Se marcan igual -y no se dejan libres para reintentar- porque el observador
 * las volveria a juntar con la proxima mutacion y una API caida se convertiria
 * en un bucle de pedidos fallidos sobre la bandeja del usuario. Al navegar,
 * la casilla rearma las filas desde cero y el intento se renueva solo. */
function marcarLoteComo(filas: Element[], estado: EstadoDeFila): void {
  for (const fila of filas) marcarFila(fila, estado);
}

async function procesarFilas(filas: Element[]): Promise<void> {
  if (!plataforma || !marcarLista || !consentimiento || filas.length === 0) return;

  // Marcar ANTES de pedir: el fetch tarda cientos de ms y en el medio entran
  // mutaciones que volverian a juntar las mismas filas.
  const legibles: Array<{ fila: Element; datos: DatosDeFila }> = [];
  for (const fila of filas) {
    const datos = plataforma.extraerDatosDeFila(fila);
    if (!datos) {
      // DOM inesperado o fila que no es un correo (encabezado, separador).
      marcarFila(fila, "sin-dato");
      continue;
    }
    marcarFila(fila, "pendiente");
    legibles.push({ fila, datos });
  }
  if (legibles.length === 0) {
    console.warn("[tero] ninguna fila de la lista se pudo leer; revisar los selectores");
    return;
  }

  try {
    const casilla = await obtenerCasilla();
    const respuesta = (await chrome.runtime.sendMessage({
      tipo: ANALIZAR_LOTE,
      filas: legibles.map((entrada) => entrada.datos),
      casilla,
    })) as RespuestaAnalizarLote | undefined;

    if (!respuesta || !respuesta.ok) {
      // Sin banner donde explicarlo, el error de la lista solo se registra: una
      // fila no es lugar para pedirle nada al usuario, y el mensaje completo lo
      // va a ver igual en cuanto abra un correo.
      const detalle = respuesta && !respuesta.ok ? respuesta.error.detalle : "sin respuesta";
      console.warn(`[tero] no se pudo analizar el lote de la lista (${detalle})`);
      marcarLoteComo(
        legibles.map((entrada) => entrada.fila),
        "error",
      );
      return;
    }

    for (const { fila, datos } of legibles) {
      const veredicto = respuesta.resultados[datos.clave];
      if (!veredicto) {
        marcarFila(fila, "sin-dato");
        continue;
      }
      montarMarca(fila, veredicto, plataforma);
      marcarFila(fila, "listo");
    }
  } catch (excepcion) {
    console.warn("[tero] fallo el analisis de la lista", excepcion);
    marcarLoteComo(
      legibles.map((entrada) => entrada.fila),
      "error",
    );
  }
}

/** Arranca o detiene el observador de la lista segun el interruptor y el
 * consentimiento. Idempotente: se la puede llamar cada vez que cambia algo. */
function sincronizarObservadorDeLista(): void {
  try {
    if (!plataforma) return;
    const debeCorrer = marcarLista && consentimiento;
    if (debeCorrer && !detenerObservadorDeLista) {
      detenerObservadorDeLista = iniciarObservadorDeLista({
        plataforma,
        alEncontrarFilas: (filas) => {
          void procesarFilas(filas);
        },
      });
      return;
    }
    if (!debeCorrer && detenerObservadorDeLista) {
      detenerObservadorDeLista();
      detenerObservadorDeLista = null;
      // Apagar el interruptor limpia lo ya pintado: si quedaran las marcas de
      // antes, el usuario creeria que la funcion sigue encendida. Tambien se
      // sueltan los atributos, para que volver a encenderla vuelva a analizar.
      quitarMarcas(document);
      document
        .querySelectorAll(`[${ATRIBUTO_DE_FILA}]`)
        .forEach((fila) => fila.removeAttribute(ATRIBUTO_DE_FILA));
    }
  } catch (error) {
    console.warn("[tero] no se pudo sincronizar el observador de la lista", error);
  }
}

async function leerInterruptorDeLista(): Promise<boolean> {
  try {
    const guardado = await chrome.storage.local.get({
      marcarLista: CONFIGURACION_POR_DEFECTO.marcarLista,
    });
    return Boolean(guardado.marcarLista);
  } catch (error) {
    console.warn("[tero] no se pudo leer el interruptor de la lista", error);
    return CONFIGURACION_POR_DEFECTO.marcarLista;
  }
}

// ---------------------------------------------------------------------------
// Arranque
// ---------------------------------------------------------------------------

async function principal(): Promise<void> {
  if (!plataforma) {
    console.warn(`[tero] casilla no soportada en ${location.hostname}; la extension no actua`);
    return;
  }
  // Sin await: que una fuente tarde no puede demorar el primer analisis.
  asegurarFuentes();

  consentimiento = await leerConsentimiento();
  marcarLista = await leerInterruptorDeLista();

  iniciarObservador({ plataforma, alEncontrarTarjeta: procesarTarjeta });
  sincronizarObservadorDeLista();

  // Cambiar el interruptor en las opciones tiene efecto sin recargar la casilla:
  // apagar una funcion de privacidad no puede depender de un F5.
  try {
    chrome.storage.onChanged.addListener((cambios, area) => {
      if (area !== "local") return;
      if (cambios.marcarLista) marcarLista = Boolean(cambios.marcarLista.newValue);
      if (cambios.privacidadAceptada) {
        consentimiento = Boolean(cambios.privacidadAceptada.newValue);
      }
      if (cambios.marcarLista || cambios.privacidadAceptada) sincronizarObservadorDeLista();
    });
  } catch (error) {
    console.warn("[tero] no se pudieron escuchar los cambios de configuracion", error);
  }
}

principal().catch((error) => console.warn("[tero] fallo el arranque", error));
