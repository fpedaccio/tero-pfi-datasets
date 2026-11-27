// Service worker: el unico lugar de la extension que habla con la red.
//
// El content script jamas hace fetch. Dos razones que no son estilo:
// 1. El token de acceso vive en chrome.storage.local y solo se lee aca: nunca
//    entra al contexto de la pagina de la casilla (Gmail u Outlook), donde un
//    script hostil (o la propia casilla) podria observarlo.
// 2. Los host_permissions del manifest hacen que el fetch del service worker
//    no este sujeto a CORS, asi que el backend no necesita permitir el origen
//    chrome-extension:// en su middleware.

import {
  ABRIR_OPCIONES,
  ANALIZAR,
  ANALIZAR_LOTE,
  PROBAR_CONEXION,
  REPORTAR,
  type Pedido,
  type PedidoAnalizar,
  type PedidoAnalizarLote,
  type PedidoProbarConexion,
  type PedidoReportar,
  type RespuestaAnalizar,
  type RespuestaAnalizarLote,
  type RespuestaProbarConexion,
  type RespuestaReportar,
} from "./comun/mensajes";
import {
  CONFIGURACION_POR_DEFECTO,
  type AnalyzeLoteItemIn,
  type AnalyzeLoteItemOut,
  type AnalyzeLoteOut,
  type AnalyzeResponse,
  type CodigoDeError,
  type Configuracion,
  type ErrorDeAnalisis,
  type HealthOut,
} from "./comun/tipos";

const TIMEOUT_MS = 20000;
const TTL_DE_CACHE_MS = 30 * 60 * 1000;

/** Tope de filas por peticion. El esquema del backend admite 60; se manda de a
 * 50 para dejar margen y coincidir con TAMANO_DE_LOTE del observador. */
const MAXIMO_POR_LOTE = 50;

// ---------------------------------------------------------------------------
// Configuracion y cache
// ---------------------------------------------------------------------------

async function leerConfiguracion(): Promise<Configuracion> {
  try {
    const guardado = await chrome.storage.local.get(CONFIGURACION_POR_DEFECTO);
    return { ...CONFIGURACION_POR_DEFECTO, ...guardado } as Configuracion;
  } catch (error) {
    console.warn("[tero] no se pudo leer la configuracion", error);
    return { ...CONFIGURACION_POR_DEFECTO };
  }
}

interface EntradaDeCache<T> {
  datos: T;
  expira: number;
}

// chrome.storage.session: vive lo que la sesion del navegador y no toca disco,
// coherente con la promesa de analisis efimero. El TTL de 30 minutos evita
// servir un veredicto viejo si el tenant recalibro sus umbrales.
//
// Dos prefijos y no uno: "analisis:" guarda el veredicto completo del mensaje
// abierto y "lista:" el preliminar de la fila. Mezclarlos haria que una marca
// preliminar se sirviera como si fuera el analisis del cuerpo entero, que es
// exactamente la confusion que el resto del codigo se ocupa de evitar.
type PrefijoDeCache = "analisis" | "lista";

function claveDeCache(prefijo: PrefijoDeCache, clave: string): string {
  return `${prefijo}:${clave}`;
}

async function leerCache<T>(prefijo: PrefijoDeCache, clave: string): Promise<T | null> {
  try {
    const completa = claveDeCache(prefijo, clave);
    const registro = await chrome.storage.session.get(completa);
    const entrada = registro[completa] as EntradaDeCache<T> | undefined;
    if (entrada && entrada.expira > Date.now()) return entrada.datos;
  } catch (error) {
    console.warn("[tero] no se pudo leer el cache", error);
  }
  return null;
}

async function guardarCache<T>(
  prefijo: PrefijoDeCache,
  clave: string,
  datos: T,
): Promise<void> {
  try {
    const entrada: EntradaDeCache<T> = { datos, expira: Date.now() + TTL_DE_CACHE_MS };
    await chrome.storage.session.set({ [claveDeCache(prefijo, clave)]: entrada });
  } catch (error) {
    console.warn("[tero] no se pudo guardar el cache", error);
  }
}

/** Lee muchas claves de un tiro. Con cincuenta filas por pantalla, cincuenta
 * lecturas sueltas de storage.session serian cincuenta viajes al proceso del
 * navegador antes de poder pintar la primera marca. */
async function leerCacheEnLote(
  prefijo: PrefijoDeCache,
  claves: string[],
): Promise<Map<string, AnalyzeLoteItemOut>> {
  const encontrados = new Map<string, AnalyzeLoteItemOut>();
  if (claves.length === 0) return encontrados;
  try {
    const completas = claves.map((clave) => claveDeCache(prefijo, clave));
    const registro = await chrome.storage.session.get(completas);
    const ahora = Date.now();
    for (const clave of claves) {
      const entrada = registro[claveDeCache(prefijo, clave)] as
        | EntradaDeCache<AnalyzeLoteItemOut>
        | undefined;
      if (entrada && entrada.expira > ahora) encontrados.set(clave, entrada.datos);
    }
  } catch (error) {
    console.warn("[tero] no se pudo leer el cache del lote", error);
  }
  return encontrados;
}

async function guardarCacheEnLote(
  prefijo: PrefijoDeCache,
  resultados: AnalyzeLoteItemOut[],
): Promise<void> {
  if (resultados.length === 0) return;
  try {
    const expira = Date.now() + TTL_DE_CACHE_MS;
    const registro: Record<string, EntradaDeCache<AnalyzeLoteItemOut>> = {};
    for (const resultado of resultados) {
      registro[claveDeCache(prefijo, resultado.id)] = { datos: resultado, expira };
    }
    await chrome.storage.session.set(registro);
  } catch (error) {
    console.warn("[tero] no se pudo guardar el cache del lote", error);
  }
}

// ---------------------------------------------------------------------------
// Cliente de la API
// ---------------------------------------------------------------------------

function error(codigo: CodigoDeError, detalle: string): ErrorDeAnalisis {
  return { codigo, detalle };
}

async function llamarApi(
  url: string,
  init: RequestInit,
): Promise<{ respuesta: Response } | { fallo: ErrorDeAnalisis }> {
  const control = new AbortController();
  const temporizador = setTimeout(() => control.abort(), TIMEOUT_MS);
  try {
    const respuesta = await fetch(url, { ...init, signal: control.signal });
    return { respuesta };
  } catch (excepcion) {
    if (excepcion instanceof Error && excepcion.name === "AbortError") {
      return { fallo: error("TIMEOUT", `El servidor no respondió en ${TIMEOUT_MS / 1000} s.`) };
    }
    return { fallo: error("RED", String(excepcion)) };
  } finally {
    clearTimeout(temporizador);
  }
}

function baseNormalizada(apiBase: string): string {
  return apiBase.replace(/\/+$/, "");
}

function encabezadosDe(config: Configuracion): Record<string, string> {
  const encabezados: Record<string, string> = { "Content-Type": "application/json" };
  if (config.token) encabezados.Authorization = `Bearer ${config.token}`;
  return encabezados;
}

/** Traduce una respuesta HTTP a un ErrorDeAnalisis, o null si vino bien.
 * Compartida por el analisis individual y el de lote para que los dos caminos
 * digan lo mismo ante el mismo codigo: un 401 sin token configurado es "falta
 * configurar", no "la sesion expiro". */
async function fallaDeHttp(
  respuesta: Response,
  config: Configuracion,
): Promise<ErrorDeAnalisis | null> {
  if (respuesta.status === 401 || respuesta.status === 403) {
    return config.token
      ? error("NO_AUTORIZADO", `HTTP ${respuesta.status}`)
      // "Clave" y no "token": es el nombre que le dan tanto el panel como la
      // propia pagina de opciones a la que este texto manda.
      : error("SIN_TOKEN", "No hay clave configurada en las opciones.");
  }
  if (!respuesta.ok) {
    const detalle = await respuesta.text().catch(() => "");
    return error("HTTP", `HTTP ${respuesta.status}: ${detalle.slice(0, 300)}`);
  }
  return null;
}

async function analizar(pedido: PedidoAnalizar): Promise<RespuestaAnalizar> {
  // Solo se sirve del cache lo que se encontro en la bandeja. Un analisis que no
  // encontro el correo se repite: la casilla se sincroniza cada pocos minutos, y
  // en cuanto el correo entra el banner tiene que pasar a mostrar el veredicto
  // del panel y dejar responder, sin esperar a que venza el cache.
  const enCache = await leerCache<AnalyzeResponse>("analisis", pedido.clave);
  if (enCache?.message_id) return { ok: true, datos: enCache, deCache: true };

  const config = await leerConfiguracion();
  const encabezados = encabezadosDe(config);

  const resultado = await llamarApi(`${baseNormalizada(config.apiBase)}/api/analyze`, {
    method: "POST",
    headers: encabezados,
    body: JSON.stringify({
      sender: pedido.remitente,
      subject: pedido.asunto,
      body: pedido.cuerpo,
      // La casilla detectada en la pagina manda; la manual de las opciones es el
      // fallback. Sin ninguna, el backend decide (400 si el tenant no tiene
      // casillas registradas).
      mailbox: pedido.casilla || config.casilla,
      // received_at NO se manda: ver la limitacion en el README.
      // Si el correo ya lo ingirio el conector, el backend devuelve su veredicto
      // guardado y su id, en lugar de analizar lo que se leyo en la pagina.
      buscar_en_bandeja: true,
    }),
  });
  if ("fallo" in resultado) return { ok: false, error: resultado.fallo };

  const { respuesta } = resultado;
  const falla = await fallaDeHttp(respuesta, config);
  if (falla) return { ok: false, error: falla };

  try {
    const datos = (await respuesta.json()) as AnalyzeResponse;
    await guardarCache("analisis", pedido.clave, datos);
    return { ok: true, datos, deCache: false };
  } catch (excepcion) {
    return { ok: false, error: error("HTTP", `Respuesta ilegible: ${String(excepcion)}`) };
  }
}

/** La respuesta del usuario sobre un correo de la bandeja, por el mismo
 * endpoint que usa el panel: queda asentada con su nombre y, si es reportar o
 * confirmar, Tero reevalua los demas correos del remitente. */
async function reportar(pedido: PedidoReportar): Promise<RespuestaReportar> {
  if (!Number.isInteger(pedido.messageId)) {
    return { ok: false, error: error("HTTP", "Id de mensaje invalido.") };
  }
  const config = await leerConfiguracion();
  const resultado = await llamarApi(
    `${baseNormalizada(config.apiBase)}/api/messages/${pedido.messageId}/feedback`,
    {
      method: "POST",
      headers: encabezadosDe(config),
      body: JSON.stringify({ action: pedido.accion }),
    },
  );
  if ("fallo" in resultado) return { ok: false, error: resultado.fallo };
  const falla = await fallaDeHttp(resultado.respuesta, config);
  if (falla) return { ok: false, error: falla };
  return { ok: true };
}

/** Analisis de un lote de filas de la lista.
 *
 * Un solo fetch a POST /api/analyze/lote con lo que no estaba en cache. Si el
 * content script mandara mas de MAXIMO_POR_LOTE filas -no deberia, el observador
 * ya corta en TAMANO_DE_LOTE-, se parte en varias peticiones antes que recibir
 * un 422 del backend y perder la pantalla entera. */
async function analizarLote(pedido: PedidoAnalizarLote): Promise<RespuestaAnalizarLote> {
  const config = await leerConfiguracion();

  // El interruptor se chequea tambien aca, y no solo en el content script: es la
  // red la que hay que cortar, no la pintura. Si alguna vez un camino nuevo
  // llega hasta este mensaje sin pasar por el content script, tiene que chocar
  // con el mismo "no" que el usuario configuro.
  if (!config.marcarLista) {
    console.warn("[tero] marcado de la lista desactivado: no se consulta al backend");
    return { ok: true, resultados: {} };
  }

  const filas = pedido.filas.filter((fila) => fila && fila.clave);
  const resultados: Record<string, AnalyzeLoteItemOut> = {};
  if (filas.length === 0) return { ok: true, resultados };

  const enCache = await leerCacheEnLote(
    "lista",
    filas.map((fila) => fila.clave),
  );
  for (const [clave, veredicto] of enCache) {
    resultados[clave] = veredicto;
  }

  const pendientes = filas.filter((fila) => !enCache.has(fila.clave));
  if (pendientes.length === 0) return { ok: true, resultados };

  const casilla = pedido.casilla || config.casilla;
  const encabezados = encabezadosDe(config);
  const url = `${baseNormalizada(config.apiBase)}/api/analyze/lote`;

  for (let desde = 0; desde < pendientes.length; desde += MAXIMO_POR_LOTE) {
    const tanda = pendientes.slice(desde, desde + MAXIMO_POR_LOTE);
    const mensajes: AnalyzeLoteItemIn[] = tanda.map((fila) => ({
      id: fila.clave,
      sender: fila.remitente,
      subject: fila.asunto,
      // El fragmento hace de cuerpo: es todo lo que la lista deja ver. Por eso
      // el backend marca el veredicto como preliminar.
      body: fila.fragmento,
      mailbox: casilla,
    }));

    const resultado = await llamarApi(url, {
      method: "POST",
      headers: encabezados,
      body: JSON.stringify({ mensajes }),
    });
    if ("fallo" in resultado) return { ok: false, error: resultado.fallo };

    const falla = await fallaDeHttp(resultado.respuesta, config);
    if (falla) return { ok: false, error: falla };

    try {
      const datos = (await resultado.respuesta.json()) as AnalyzeLoteOut;
      const devueltos = Array.isArray(datos?.resultados) ? datos.resultados : [];
      for (const veredicto of devueltos) {
        if (veredicto && typeof veredicto.id === "string") resultados[veredicto.id] = veredicto;
      }
      await guardarCacheEnLote("lista", devueltos);
    } catch (excepcion) {
      return { ok: false, error: error("HTTP", `Respuesta ilegible: ${String(excepcion)}`) };
    }
  }

  return { ok: true, resultados };
}

async function probarConexion(pedido: PedidoProbarConexion): Promise<RespuestaProbarConexion> {
  const config = await leerConfiguracion();
  const base = baseNormalizada(pedido.apiBase || config.apiBase);
  const resultado = await llamarApi(`${base}/api/health`, { method: "GET" });
  if ("fallo" in resultado) return { ok: false, error: resultado.fallo };
  if (!resultado.respuesta.ok) {
    return { ok: false, error: error("HTTP", `HTTP ${resultado.respuesta.status}`) };
  }
  try {
    const datos = (await resultado.respuesta.json()) as HealthOut;
    return { ok: true, datos };
  } catch (excepcion) {
    return { ok: false, error: error("HTTP", `Respuesta ilegible: ${String(excepcion)}`) };
  }
}

// ---------------------------------------------------------------------------
// Router de mensajes
// ---------------------------------------------------------------------------

chrome.runtime.onMessage.addListener((pedido: Pedido, remitente, responder) => {
  // Solo se atienden mensajes de la propia extension: un mensaje forjado desde
  // otra extension no puede disparar pedidos con el token del usuario.
  if (remitente.id !== chrome.runtime.id) return undefined;

  if (pedido?.tipo === ANALIZAR) {
    analizar(pedido)
      .then(responder)
      .catch((excepcion) => {
        console.warn("[tero] fallo el analisis", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
    return true; // respuesta asincronica
  }

  if (pedido?.tipo === ANALIZAR_LOTE) {
    analizarLote(pedido)
      .then(responder)
      .catch((excepcion) => {
        console.warn("[tero] fallo el analisis del lote", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
    return true;
  }

  if (pedido?.tipo === PROBAR_CONEXION) {
    probarConexion(pedido)
      .then(responder)
      .catch((excepcion) => {
        console.warn("[tero] fallo la prueba de conexion", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
    return true;
  }

  if (pedido?.tipo === REPORTAR) {
    reportar(pedido)
      .then(responder)
      .catch((excepcion) => {
        console.warn("[tero] fallo la respuesta", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
    return true;
  }

  if (pedido?.tipo === ABRIR_OPCIONES) {
    chrome.runtime.openOptionsPage();
    responder({ ok: true });
    return undefined;
  }

  return undefined;
});

// La extension no tiene popup: el icono de la barra abre la configuracion.
chrome.action.onClicked.addListener(() => {
  chrome.runtime.openOptionsPage();
});
