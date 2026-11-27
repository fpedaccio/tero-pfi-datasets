// Cliente de la API.
//
// **La limitacion del header X-Tenant-Id quedo saldada.** El prototipo elegia la
// empresa desde el cliente, que es exactamente lo que no debe poder hacer un
// cliente; ahora toda peticion viaja con `Authorization: Bearer tero_...` y el
// tenant sale de la sesion, del lado del servidor. Sobrevive un unico uso del
// header viejo: el conmutador de empresas de la exposicion, que solo funciona
// con `AP_DEMO_MODE` prendido y sin sesion iniciada, que es el camino que la API
// habilita a proposito para la demo.
//
// **El token vive en localStorage.** En produccion iria en una cookie httpOnly
// con SameSite: ahi un script inyectado en la pagina no puede leerlo, y aca si.
// Se eligio localStorage porque el panel es una aplicacion de una sola pagina
// que habla con una API en otro origen, y una cookie httpOnly obliga a resolver
// dominio compartido, CSRF y CORS con credenciales; nada de eso agrega al
// argumento del informe y todo eso agrega superficie para que la demo falle.
// Queda escrito como lo que es: una decision de prototipo, no un descuido.
//
// Ante un 401 -sesion vencida o revocada- se borra la sesion guardada y se
// vuelve al login. Es el unico manejo de error transversal: el resto de los
// codigos los interpreta cada pantalla, porque el motivo cambia el mensaje.

import type {
  MarcadoLegitimo,
  AltaDeEmpresa,
  AnalyzeResponse,
  AuditEntry,
  Connector,
  Contraparte,
  ContraparteInput,
  Dashboard,
  EstadoDeSincronizacion,
  InboxPage,
  Invitacion,
  InvitacionCreada,
  LoginOut,
  OAuthGmailInicio,
  ProveedorDeCorreo,
  MailboxImport,
  MailboxInfo,
  MailboxInput,
  MessageDetail,
  Onboarding,
  PrivacyView,
  Salud,
  Sesion,
  SugerenciaDeContraparte,
  Tenant,
  TenantCreate,
  TenantProfile,
  TenantProfileUpdate,
  Thresholds,
  TokenDeExtension,
  Usuario,
  UsuarioInput,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** Sesion iniciada. Reemplaza a la vieja clave `antiphishing.tenant`. */
export const SESION_STORAGE_KEY = "tero.sesion";

/**
 * Empresa elegida en el conmutador del modo demo.
 *
 * Va aparte de la sesion porque no es una sesion: es la empresa que el cliente
 * pide por header cuando no hay ninguna, que la API solo acepta en modo demo.
 */
export const EMPRESA_DEMO_STORAGE_KEY = "tero.empresa-demo";

export interface SesionGuardada {
  token: string;
  /** Se guardan para poder rotular la pantalla antes de que responda /auth/session. */
  email: string;
  tenant_id: string;
}

export function sesionGuardada(): SesionGuardada | null {
  if (typeof window === "undefined") return null;
  const crudo = window.localStorage.getItem(SESION_STORAGE_KEY);
  if (!crudo) return null;
  try {
    const dato = JSON.parse(crudo) as Partial<SesionGuardada>;
    if (typeof dato.token !== "string" || !dato.token) return null;
    return {
      token: dato.token,
      email: dato.email ?? "",
      tenant_id: dato.tenant_id ?? "",
    };
  } catch {
    // Quedo basura de una version anterior del formato: se descarta.
    window.localStorage.removeItem(SESION_STORAGE_KEY);
    return null;
  }
}

export function guardarSesion(sesion: SesionGuardada): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(SESION_STORAGE_KEY, JSON.stringify(sesion));
  // Iniciar sesion real deja sin efecto la empresa elegida a mano en la demo.
  window.localStorage.removeItem(EMPRESA_DEMO_STORAGE_KEY);
}

export function borrarSesion(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(SESION_STORAGE_KEY);
}

export function empresaDemoGuardada(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(EMPRESA_DEMO_STORAGE_KEY);
}

export function guardarEmpresaDemo(tenantId: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(EMPRESA_DEMO_STORAGE_KEY, tenantId);
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Rutas que se abren sin sesion: un 401 ahi es una respuesta, no una expulsion.
 *
 * El alta guiada esta en la lista porque su primer paso -crear la empresa-
 * ocurre necesariamente antes de que exista ninguna sesion.
 */
const RUTAS_PUBLICAS = ["/login", "/invitacion", "/onboarding"];

function volverAlLogin(): void {
  if (typeof window === "undefined") return;
  const donde = window.location.pathname;
  if (RUTAS_PUBLICAS.some((ruta) => donde.startsWith(ruta))) return;
  // Recarga completa a proposito: tira el estado en memoria de la sesion vieja.
  window.location.assign("/login");
}

interface Opciones extends RequestInit {
  /**
   * La llamada es parte de un flujo sin sesion (login, invitacion): su 401 o
   * 404 lo muestra la pantalla y no dispara la vuelta al login.
   */
  publica?: boolean;
}

async function request<T>(path: string, init: Opciones = {}): Promise<T> {
  const { publica = false, ...resto } = init;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((resto.headers as Record<string, string>) ?? {}),
  };

  const sesion = sesionGuardada();
  if (sesion) {
    headers["Authorization"] = `Bearer ${sesion.token}`;
  } else {
    // Sin sesion solo queda el camino del modo demo. Si la API no lo tiene
    // habilitado, responde 401 igual y la interfaz manda al login.
    const demo = empresaDemoGuardada();
    if (demo) headers["X-Tenant-Id"] = demo;
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...resto,
      headers,
      cache: "no-store",
    });
  } catch {
    // Distinguir "la API no esta levantada" de "la API dijo que no" importa: el
    // primer caso se resuelve corriendo make api, el segundo es un bug.
    throw new ApiError(
      `No se pudo contactar la API en ${API_URL}. ¿Esta levantada? (make api)`,
      0,
    );
  }

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail ?? detail;
    } catch {
      /* la respuesta no era JSON */
    }
    if (response.status === 401 && !publica) {
      borrarSesion();
      volverAlLogin();
    }
    throw new ApiError(detail, response.status);
  }

  return (await response.json()) as T;
}

export const api = {
  health: () => request<Salud>("/api/health", { publica: true }),

  // ---- Sesion ------------------------------------------------------------ //

  login: (email: string, password: string, tenantId?: string) =>
    request<LoginOut>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, tenant_id: tenantId ?? null }),
      publica: true,
    }),

  logout: () => request<{ revocada: boolean }>("/api/auth/logout", { method: "POST" }),

  sesion: () => request<Sesion>("/api/auth/session"),

  cambiarContrasena: (actual: string, nueva: string) =>
    request<{ actualizada: boolean }>("/api/auth/password", {
      method: "POST",
      body: JSON.stringify({ actual, nueva }),
    }),

  /** Token de 90 dias para la extension de Chrome. Se muestra una sola vez. */
  tokenDeExtension: () =>
    request<TokenDeExtension>("/api/auth/tokens/extension", { method: "POST" }),

  // ---- Invitaciones (publicas: la identidad sale del token del link) ----- //

  invitacion: (token: string) =>
    request<Invitacion>(`/api/invitaciones/${encodeURIComponent(token)}`, {
      publica: true,
    }),

  aceptarInvitacion: (
    token: string,
    payload: { password: string; full_name?: string },
  ) =>
    request<LoginOut>(`/api/invitaciones/${encodeURIComponent(token)}/aceptar`, {
      method: "POST",
      body: JSON.stringify(payload),
      publica: true,
    }),

  /** Genera el link de una cuenta. Se devuelve una sola vez. */
  generarInvitacion: (userId: number) =>
    request<InvitacionCreada>(`/api/users/${userId}/invitacion`, { method: "POST" }),

  // ---- Bandeja ----------------------------------------------------------- //

  /** Solo existe en modo demo: fuera de el la API responde 404. */
  tenants: () => request<Tenant[]>("/api/tenants", { publica: true }),

  inbox: (options: { level?: string; mailbox?: string; onlyAlerts?: boolean } = {}) => {
    const params = new URLSearchParams();
    if (options.level) params.set("level", options.level);
    if (options.mailbox) params.set("mailbox", options.mailbox);
    if (options.onlyAlerts) params.set("only_alerts", "true");
    const query = params.toString();
    return request<InboxPage>(`/api/inbox${query ? `?${query}` : ""}`);
  },

  mailboxes: () => request<MailboxInfo[]>("/api/mailboxes"),

  message: (id: number) => request<MessageDetail>(`/api/messages/${id}`),

  rescore: (id: number) =>
    request<MessageDetail>(`/api/messages/${id}/rescore`, { method: "POST" }),

  /**
   * Break-glass: el contenido original de un mensaje puntual, con constancia.
   *
   * Cada apertura queda en el registro de auditoria con el correo de quien abrio
   * y el motivo declarado. No hay desbloqueo persistente: mirar dos veces es
   * auditar dos veces.
   */
  abrirOriginal: (id: number, motivo = "") =>
    request<MessageDetail>(`/api/messages/${id}/abrir-original`, {
      method: "POST",
      body: JSON.stringify({ motivo }),
    }),

  privacy: (id: number) => request<PrivacyView>(`/api/messages/${id}/privacy`),

  feedback: (id: number, action: string, comment = "") =>
    // El actor no viaja en el cuerpo: lo saca el servidor de la sesion. Un
    // cliente que pudiera declararse "administrador" haria mentir la auditoria.
    request<{ id: number; action: string }>(`/api/messages/${id}/feedback`, {
      method: "POST",
      body: JSON.stringify({ action, comment }),
    }),

  marcadosLegitimos: () =>
    request<MarcadoLegitimo[]>("/api/feedback/legitimos"),

  darDeBajaMarcado: (id: number) =>
    // Devuelve 204 sin cuerpo: no hay nada que leer.
    request<void>(`/api/feedback/${id}`, { method: "DELETE" }),

  analyze: (payload: {
    sender: string;
    subject: string;
    body: string;
    mailbox?: string;
  }) =>
    request<AnalyzeResponse>("/api/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  dashboard: () => request<Dashboard>("/api/dashboard"),

  connectors: () => request<Connector[]>("/api/connectors"),

  thresholds: () => request<Thresholds>("/api/settings/thresholds"),

  updateThresholds: (payload: {
    suspicious: number;
    risky: number;
    critical: number;
  }) =>
    request<Thresholds>("/api/settings/thresholds", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  audit: () => request<AuditEntry[]>("/api/audit"),

  // ---- Organizacion ------------------------------------------------------ //

  // El alta de la empresa es la unica llamada sin sesion: es la que la crea, y
  // devuelve el token que deja al propietario logueado para seguir con el alta.
  crearEmpresa: (payload: TenantCreate) =>
    request<AltaDeEmpresa>("/api/tenants", {
      method: "POST",
      body: JSON.stringify(payload),
      publica: true,
    }),

  empresa: () => request<TenantProfile>("/api/tenant"),

  actualizarEmpresa: (payload: TenantProfileUpdate) =>
    request<TenantProfile>("/api/tenant", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  eliminarEmpresa: (nombre: string) =>
    request<{ deleted: string }>("/api/tenant", {
      method: "DELETE",
      body: JSON.stringify({ confirm_name: nombre }),
    }),

  onboarding: () => request<Onboarding>("/api/onboarding"),

  avanzarOnboarding: (payload: { step?: number; complete?: boolean }) =>
    request<Onboarding>("/api/onboarding", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  crearCasilla: (payload: MailboxInput) =>
    request<MailboxInfo>("/api/mailboxes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  actualizarCasilla: (id: number, payload: MailboxInput) =>
    request<MailboxInfo>(`/api/mailboxes/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  eliminarCasilla: (id: number) =>
    request<{ deleted: string }>(`/api/mailboxes/${id}`, { method: "DELETE" }),

  importarCasillas: (texto: string, rol = "empleado") =>
    request<MailboxImport>("/api/mailboxes/import", {
      method: "POST",
      body: JSON.stringify({ text: texto, default_role: rol }),
    }),

  usuarios: () => request<Usuario[]>("/api/users"),

  crearUsuario: (payload: UsuarioInput) =>
    request<Usuario>("/api/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  actualizarUsuario: (id: number, payload: UsuarioInput) =>
    request<Usuario>(`/api/users/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  eliminarUsuario: (id: number) =>
    request<{ deleted: string }>(`/api/users/${id}`, { method: "DELETE" }),

  contrapartes: () => request<Contraparte[]>("/api/counterparties"),

  sugerenciasDeContraparte: () =>
    request<SugerenciaDeContraparte[]>("/api/counterparties/suggestions"),

  crearContraparte: (payload: ContraparteInput) =>
    request<Contraparte>("/api/counterparties", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  actualizarContraparte: (id: number, payload: ContraparteInput) =>
    request<Contraparte>(`/api/counterparties/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  eliminarContraparte: (id: number) =>
    request<{ deleted: string }>(`/api/counterparties/${id}`, { method: "DELETE" }),

  importarContrapartes: (texto: string, tipo = "proveedor") =>
    request<Contraparte[]>("/api/counterparties/import", {
      method: "POST",
      body: JSON.stringify({ text: texto, default_kind: tipo }),
    }),

  // ---- Conectores de correo ---------------------------------------------- //

  // La casilla va en el cuerpo y no en la query string: es un dato personal, y
  // la URL queda en los logs de acceso y en el historial del navegador.
  declararConector: (proveedor: string, casilla: string) =>
    request<{ provider: string; status: string; account: string }>(
      `/api/connectors/${proveedor}/declare`,
      { method: "POST", body: JSON.stringify({ account: casilla }) },
    ),

  // Arranca el flujo OAuth: devuelve la URL de consentimiento del proveedor
  // (Google o Microsoft) a la que hay que mandar el navegador. `return_to` es
  // la pantalla a la que el proveedor devuelve al usuario cuando termina.
  iniciarOAuth: (
    proveedor: ProveedorDeCorreo,
    payload: { account?: string; return_to: "onboarding" | "ajustes" },
  ) =>
    request<OAuthGmailInicio>(`/api/connectors/${proveedor}/authorize/start`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  iniciarOAuthGmail: (payload: { account?: string; return_to: "onboarding" | "ajustes" }) =>
    api.iniciarOAuth("gmail", payload),

  sincronizarConector: (proveedor: ProveedorDeCorreo = "gmail") =>
    request<EstadoDeSincronizacion>(`/api/connectors/${proveedor}/sync`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  desconectarConector: (proveedor: ProveedorDeCorreo = "gmail") =>
    request<EstadoDeSincronizacion>(`/api/connectors/${proveedor}`, { method: "DELETE" }),
};
