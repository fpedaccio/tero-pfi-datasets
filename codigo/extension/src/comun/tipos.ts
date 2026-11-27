// Espejo de los esquemas de la API.
//
// Fuente: backend/antiphishing/api/schemas.py (SignalOut, LayerOut, BoostOut,
// VerdictOut, AnalyzeRequest, AnalyzeResponse) y el endpoint GET /api/health de
// backend/antiphishing/main.py. Si cambia un esquema alla, cambiarlo aca: la
// extension no comparte codigo con el backend a proposito, para poder cargarse
// descomprimida sin ningun paso de generacion.

export type NivelDeRiesgo = "limpio" | "sospechoso" | "riesgoso" | "critico";

export interface SignalOut {
  code: string;
  weight: number;
  evidence: string;
  detail: Record<string, unknown>;
}

export interface LayerOut {
  layer: number;
  name: string;
  score: number;
  confidence: number;
  latency_ms: number;
  note: string;
  signals: SignalOut[];
}

export interface BoostOut {
  code: string;
  amount: number;
  evidence: string;
  layers: number[];
}

export interface VerdictOut {
  risk: number;
  level: NivelDeRiesgo;
  explanation: string;
  recommended_actions: string[];
  triggered_layers: number[];
  total_latency_ms: number;
  layers: LayerOut[];
  boosts: BoostOut[];
  semantic_backend: string;
}

export interface AnalyzeRequest {
  sender: string;
  subject: string;
  body: string;
  // La extension SIEMPRE manda la casilla del usuario: sin ella, un
  // tenant sin casillas registradas recibiria un 400 del backend.
  mailbox: string;
  // received_at NO se manda: la extension no puede leer con confianza la fecha
  // del DOM de Gmail. Limitacion documentada en el README (capa 4 sobre
  // correos viejos).
}

export interface AnalyzeResponse {
  verdict: VerdictOut;
  anonymized_text: string;
  pii_counts: Record<string, number>;
  /** "bandeja": el veredicto guardado del correo que ingirio el conector, el
   * mismo del panel. "efimero": calculado recien con lo que se leyo en la
   * pagina. Opcional porque un backend anterior no lo manda. */
  origen?: "bandeja" | "efimero";
  /** Id del correo en la bandeja, si se encontro: con el se responde. */
  message_id?: number | null;
}

/** Las tres respuestas de «Tu respuesta», las mismas del panel. */
export type AccionDeRespuesta = "reportar" | "legitimo" | "ignorar";

// Espejo de AnalyzeLoteItemIn / AnalyzeLoteItemOut. El lote existe porque una
// pantalla de Gmail son unas cincuenta filas y pedirlas de a una serian
// cincuenta arranques del motor.
export interface AnalyzeLoteItemIn {
  /** Id que elige el cliente; la respuesta lo devuelve para correlacionar. */
  id: string;
  sender: string;
  subject: string;
  /** En la lista esto es el fragmento visible, no el cuerpo completo. */
  body: string;
  mailbox: string;
}

export interface AnalyzeLoteItemOut {
  id: string;
  risk: number;
  level: NivelDeRiesgo;
  /** Una linea: en una fila del buzon no cabe la explicacion completa. */
  consigna: string;
  triggered_layers: number[];
  /** El backend lo devuelve siempre en true: el veredicto de la lista se
   * calculo con el fragmento y no con el cuerpo. */
  preliminar: boolean;
}

export interface AnalyzeLoteOut {
  resultados: AnalyzeLoteItemOut[];
}

export interface HealthOut {
  status: string;
  version: string;
  semantic_backend: string;
}

// ---------------------------------------------------------------------------
// Tipos propios de la extension
// ---------------------------------------------------------------------------

/** Datos que el parser extrae de una tarjeta de mensaje expandida (Gmail u
 * Outlook en la Web). */
export interface DatosDelMensaje {
  /** Clave estable del mensaje, para el cache (data-legacy-message-id). */
  clave: string;
  /** "Nombre <mail@dominio>" o solo la direccion. */
  remitente: string;
  asunto: string;
  cuerpo: string;
}

/** Datos que el parser extrae de UNA FILA de la vista de lista del buzon.
 *
 * Es mucho menos que DatosDelMensaje y eso no es un descuido: la lista del buzon
 * expone el nombre visible del remitente, el asunto y un fragmento de unos cien
 * caracteres. El veredicto que sale de aca es preliminar por construccion. */
export interface DatosDeFila {
  /** Clave estable de la fila, para el cache y para correlacionar la respuesta. */
  clave: string;
  /** "Nombre <mail@dominio>", o solo el nombre visible si la fila no expone la
   * direccion (el backend lo tolera: las capas de dominio no encuentran nada). */
  remitente: string;
  asunto: string;
  /** El snippet que la lista muestra despues del asunto, sin el " - " inicial. */
  fragmento: string;
}

export type CodigoDeError = "SIN_TOKEN" | "NO_AUTORIZADO" | "RED" | "TIMEOUT" | "HTTP";

export interface ErrorDeAnalisis {
  codigo: CodigoDeError;
  detalle: string;
}

/** Configuracion guardada en chrome.storage.local desde la pagina de opciones. */
export interface Configuracion {
  apiBase: string;
  token: string;
  casilla: string;
  /** Marcar el riesgo en la vista de lista del buzon.
   *
   * Existe como interruptor porque marcar la lista manda remitente, asunto y
   * fragmento de unos cincuenta correos por pantalla, y no solo del que el
   * usuario decidio abrir. El analisis es igual de efimero, pero la diferencia
   * de volumen es real y quien no la quiera tiene que poder apagarla. */
  marcarLista: boolean;
}

export const CONFIGURACION_POR_DEFECTO: Configuracion = {
  apiBase: "http://localhost:8000",
  token: "",
  casilla: "",
  // Activado por defecto: el valor de la extension es avisar ANTES de abrir el
  // correo, y una funcion apagada de fabrica no avisa a nadie.
  marcarLista: true,
};
