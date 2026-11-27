// Contratos de mensajes entre el content script, la pagina de opciones y el
// service worker.
//
// El fetch vive SOLO en el service worker: el token jamas entra al contexto de
// la página de la casilla (Gmail u Outlook), y los host_permissions hacen que
// CORS no aplique. Por eso hasta el "Probar conexión" de las opciones viaja como
// mensaje.

import type {
  AccionDeRespuesta,
  AnalyzeLoteItemOut,
  AnalyzeResponse,
  DatosDeFila,
  ErrorDeAnalisis,
  HealthOut,
} from "./tipos";

export const ANALIZAR = "tero:analizar";
export const ANALIZAR_LOTE = "tero:analizar-lote";
export const ABRIR_OPCIONES = "tero:abrir-opciones";
export const PROBAR_CONEXION = "tero:probar-conexion";

// REPORTAR: la respuesta del usuario desde el banner (reportar, confirmar como
// legitimo, ignorar). Viaja al mismo endpoint que el panel,
// POST /api/messages/{id}/feedback, con el id que devolvio el analisis cuando
// encontro el correo en la bandeja.
export const REPORTAR = "tero:reportar";

export interface PedidoAnalizar {
  tipo: typeof ANALIZAR;
  /** Clave de cache del mensaje (data-legacy-message-id). */
  clave: string;
  remitente: string;
  asunto: string;
  cuerpo: string;
  /** Casilla detectada en el DOM; puede venir vacia y el service worker
   * cae a la casilla manual de las opciones. */
  casilla: string;
}

/** Analisis de varias filas de la lista en UN solo viaje.
 *
 * El content script junta las filas visibles sin marcar y las manda todas
 * juntas; el service worker resuelve lo que tenga en cache y hace un unico
 * fetch con el resto. Que sea un lote y no N pedidos no es una optimizacion
 * cosmetica: una pantalla del buzon son unas cincuenta filas, y cincuenta
 * pedidos serian cincuenta arranques del motor multicapa. */
export interface PedidoAnalizarLote {
  tipo: typeof ANALIZAR_LOTE;
  filas: DatosDeFila[];
  /** Casilla detectada en el DOM; el service worker cae a la manual. */
  casilla: string;
}

export interface PedidoReportar {
  tipo: typeof REPORTAR;
  /** Id del correo en la bandeja (AnalyzeResponse.message_id). */
  messageId: number;
  accion: AccionDeRespuesta;
}

export interface PedidoAbrirOpciones {
  tipo: typeof ABRIR_OPCIONES;
}

export interface PedidoProbarConexion {
  tipo: typeof PROBAR_CONEXION;
  /** URL base a probar (la que esta escrita en el formulario, guardada o no). */
  apiBase: string;
}

export type Pedido =
  | PedidoAnalizar
  | PedidoAnalizarLote
  | PedidoAbrirOpciones
  | PedidoProbarConexion
  | PedidoReportar;

export type RespuestaAnalizar =
  | { ok: true; datos: AnalyzeResponse; deCache: boolean }
  | { ok: false; error: ErrorDeAnalisis };

/** Los resultados vuelven indexados por la clave de la fila y no como arreglo:
 * al content script le da lo mismo si un veredicto salio del cache o de la red,
 * y buscar por clave le evita correlacionar a mano dos listas de largo distinto
 * (el backend puede no devolver una fila que no pudo evaluar). */
export type RespuestaAnalizarLote =
  | { ok: true; resultados: Record<string, AnalyzeLoteItemOut> }
  | { ok: false; error: ErrorDeAnalisis };

export type RespuestaProbarConexion =
  | { ok: true; datos: HealthOut }
  | { ok: false; error: ErrorDeAnalisis };

export type RespuestaReportar = { ok: true } | { ok: false; error: ErrorDeAnalisis };
