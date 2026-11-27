// Tipos que reflejan los esquemas de la API (backend/antiphishing/api/schemas.py).
// Se mantienen a mano y no se generan: son pocos y estables, y generarlos
// agregaria un paso de compilacion mas para vigilar antes de la exposicion.

export type RiskLevel = "limpio" | "sospechoso" | "riesgoso" | "critico";

export interface Signal {
  code: string;
  weight: number;
  evidence: string;
  detail: Record<string, unknown>;
}

export interface Layer {
  layer: number;
  name: string;
  score: number;
  confidence: number;
  latency_ms: number;
  note: string;
  signals: Signal[];
}

export interface Boost {
  code: string;
  amount: number;
  evidence: string;
  layers: number[];
}

export interface Verdict {
  risk: number;
  level: RiskLevel;
  explanation: string;
  recommended_actions: string[];
  triggered_layers: number[];
  total_latency_ms: number;
  layers: Layer[];
  boosts: Boost[];
  semantic_backend: string;
}

/**
 * Que version del texto de un correo trae la respuesta.
 *
 * Lo decide el servidor segun la politica del tenant (ver `NivelDeVisibilidad`),
 * y viene declarado en cada mensaje para que la interfaz no tenga que adivinar
 * por que un asunto llego vacio: "no hay asunto" y "no me toca verlo" son cosas
 * distintas y se dibujan distinto.
 */
export type ContenidoVisible = "original" | "anonimizado" | "oculto";

export interface MessageSummary {
  id: number;
  message_id: string;
  mailbox: string;
  sender_email: string;
  sender_display: string;
  subject: string;
  preview: string;
  contenido: ContenidoVisible;
  received_at: string;
  source: string;
  has_attachments: boolean;
  risk: number | null;
  level: RiskLevel | null;
  triggered_layers: number[];
  explanation: string;
  ground_truth: string | null;
  scenario: string | null;
}

export interface Attachment {
  filename: string;
  content_type: string;
  size_bytes: number;
}

export interface AuthResults {
  spf: string;
  dkim: string;
  dmarc: string;
  all_pass: boolean;
}

export interface MessageDetail extends MessageSummary {
  body_text: string;
  reply_to: string;
  recipients: string[];
  cc: string[];
  thread_id: string | null;
  headers: Record<string, string>;
  attachments: Attachment[];
  auth: AuthResults;
  pii_counts: Record<string, number>;
  expected_layers: number[];
  verdict: Verdict | null;
}

export interface InboxPage {
  tenant_id: string;
  total: number;
  messages: MessageSummary[];
}

export interface Tenant {
  id: string;
  name: string;
  domains: string[];
  plan: string;
  mailboxes: number;
  business_hours: number[];
}

/** Lo minimo que el panel necesita saber de la empresa de la sesion. */
export interface TenantResumen {
  id: string;
  name: string;
  domains: string[];
}

export interface Salud {
  status: string;
  version: string;
  semantic_backend: string;
  /**
   * Con el modo demo prendido la API acepta peticiones sin sesion y resuelve la
   * empresa por header. Es lo unico que habilita el conmutador de empresas.
   */
  demo_mode: boolean;
}

export interface MailboxInfo {
  id: number;
  email: string;
  display_name: string;
  role: string;
  is_high_value: boolean;
  messages: number;
  alerts: number;
  /** El dominio de la casilla no figura entre los de la empresa. */
  domain_outside_tenant: boolean;
}

export interface PrivacyView {
  message_id: number;
  original: string;
  anonymized: string;
  pii_counts: Record<string, number>;
  markers: string[];
  reconstructible: boolean;
  note: string;
}

export interface Dashboard {
  tenant_id: string;
  tenant_name: string;
  total_messages: number;
  history_messages: number;
  scored_messages: number;
  alerts: number;
  by_level: { level: RiskLevel; count: number }[];
  layer_activity: { layer: number; name: string; triggered: number; mean_score: number }[];
  top_mailboxes: {
    mailbox: string;
    display_name: string;
    total: number;
    alerts: number;
    max_risk: number;
  }[];
  daily: { day: string; total: number; alerts: number }[];
  top_scenarios: {
    escenario: string;
    verdad: string;
    riesgo: number;
    nivel: string;
    acierto: boolean;
  }[];
  semantic_backend: string;
  mean_latency_ms: number;
  pii_markers_total: Record<string, number>;
}

export interface Connector {
  provider: string;
  status: string;
  account: string;
  last_sync_at: string | null;
  messages_ingested: number;
  last_error: string;
  writes_labels: boolean;
}

/** Proveedores con conector real: los que se autorizan por OAuth desde el panel. */
export type ProveedorDeCorreo = "gmail" | "outlook";

/** Respuesta del arranque del flujo OAuth: a donde mandar el navegador. */
export interface OAuthGmailInicio {
  authorization_url: string;
  expires_in: number;
}

export interface EstadoDeSincronizacion {
  provider: string;
  status: string;
  account: string;
}

export interface Thresholds {
  suspicious: number;
  risky: number;
  critical: number;
  weights: Record<string, number>;
  rescored?: number;
}

export interface AnalyzeResponse {
  verdict: Verdict;
  anonymized_text: string;
  pii_counts: Record<string, number>;
}

/** Un remitente que alguien de la empresa marco como legitimo.
 *
 * Marcar un remitente como legitimo apaga las senales de novedad del vinculo
 * (capa 2) para los correos que lleguen de el. Esta lista es la unica forma de
 * ver cuales estan activas y darlas de baja; sin ella la baja existe en la API
 * y no la puede usar nadie.
 */
export interface MarcadoLegitimo {
  id: number;
  sender_email: string;
  /** "usuario" vale solo en esa casilla; "empresa", para todos. */
  scope: string;
  mailbox: string;
  actor: string;
  created_at: string;
  expires_at: string | null;
}

export interface AuditEntry {
  at: string;
  actor: string;
  action: string;
  target: string;
  detail: Record<string, unknown>;
}


// --------------------------------------------------------------------------- //
// Organizacion: empresa, casillas, cuentas, contexto y alta guiada
// --------------------------------------------------------------------------- //

export type RolDeCuenta = "propietario" | "administrador" | "analista" | "lector";
export type EstadoDeCuenta = "activo" | "invitado" | "suspendido";
export type TipoDeContraparte =
  | "proveedor"
  | "cliente"
  | "banco"
  | "organismo"
  | "logistica"
  | "servicio";
export type Sensibilidad = "conservador" | "equilibrado" | "estricto" | "personalizado";

/**
 * Cuanto contenido de los correos muestra el panel.
 *
 * - `completo`: siempre el texto original.
 * - `intermedio`: solo las alertas muestran asunto y texto anonimizado; una
 *   conversacion legitima no expone contenido. Es el valor por omision.
 * - `minimo`: nunca hay contenido; quedan los metadatos y el veredicto.
 *
 * En los tres niveles cada cuenta ve completos los correos de su propia casilla
 * vinculada: la politica protege a los empleados del panel, no de si mismos.
 */
export type NivelDeVisibilidad = "minimo" | "intermedio" | "completo";

export interface OnboardingCheck {
  key: string;
  label: string;
  done: boolean;
  detail: string;
  optional: boolean;
}

export interface Onboarding {
  step: number;
  total_steps: number;
  completed: boolean;
  completed_at: string | null;
  checklist: OnboardingCheck[];
}

export interface TenantProfile {
  id: string;
  name: string;
  domains: string[];
  plan: string;
  business_hours: number[];
  created_at: string | null;

  cuit: string;
  industry: string;
  size_range: string;
  province: string;
  contact_name: string;
  contact_email: string;
  contact_phone: string;

  sensitivity: Sensibilidad;
  notify_email: string;
  notify_min_level: "sospechoso" | "riesgoso" | "critico";
  weekly_digest: boolean;

  bank_changes_by_email: boolean;
  payment_verification_note: string;

  data_owner_email: string;
  retention_days: number;
  accepted_terms_at: string | null;
  /** Lo cambia unicamente el propietario: es una decision sobre la privacidad del equipo. */
  content_visibility: NivelDeVisibilidad;

  thresholds: Thresholds;
  onboarding: Onboarding;
  counts: Record<string, number>;
}

/**
 * Cuerpo del alta de una empresa.
 *
 * El correo del responsable y la contrasena no son opcionales: quien crea la
 * empresa queda como propietario con acceso real. Sin eso la empresa naceria
 * sin nadie que pueda entrar a administrarla.
 */
export interface TenantCreate {
  name: string;
  domains: string[];
  contact_email: string;
  password: string;
  plan?: string;
  business_hours_start?: number;
  business_hours_end?: number;
  cuit?: string;
  industry?: string;
  size_range?: string;
  province?: string;
  contact_name?: string;
  contact_phone?: string;
}

/**
 * Respuesta del alta de empresa: el perfil creado mas la sesion del propietario.
 *
 * El token es imprescindible y no una comodidad: los pasos 2 a 6 del alta
 * llaman endpoints que exigen sesion, asi que sin auto-login el alta quedaria
 * trabada en el paso 1.
 */
export interface AltaDeEmpresa {
  perfil: TenantProfile;
  token: string;
  usuario: Usuario;
}

/**
 * Actualizacion parcial del perfil.
 *
 * Todos los campos son opcionales a proposito: cada pantalla manda solo su
 * seccion, de modo que guardar en "Notificaciones" no pueda pisar lo que otra
 * persona acaba de cambiar en "Datos de la empresa".
 */
export type TenantProfileUpdate = Partial<
  Omit<TenantProfile, "id" | "thresholds" | "onboarding" | "counts" | "created_at" | "business_hours" | "accepted_terms_at">
> & {
  business_hours_start?: number;
  business_hours_end?: number;
  accept_terms?: boolean;
};

export interface MailboxInput {
  email: string;
  display_name?: string;
  role?: string;
  is_high_value?: boolean;
}

export interface MailboxImport {
  created: number;
  updated: number;
  rejected: string[];
  mailboxes: MailboxInfo[];
}

export interface Usuario {
  id: number;
  email: string;
  full_name: string;
  role: RolDeCuenta;
  status: EstadoDeCuenta;
  invited_by: string;
  /** Casilla vigilada de esta persona, si tiene una. Habilita su vista de empleado. */
  mailbox_id: number | null;
  mailbox_email: string;
  /** La cuenta ya activo su acceso, es decir tiene contrasena. */
  has_access: boolean;
  created_at: string;
  last_access_at: string | null;
}

export interface UsuarioInput {
  email: string;
  full_name?: string;
  role: RolDeCuenta;
  status: EstadoDeCuenta;
  mailbox_id?: number | null;
}

export interface Contraparte {
  id: number;
  name: string;
  domain: string;
  email: string;
  contact_name: string;
  kind: TipoDeContraparte;
  handles_payments: boolean;
  notes: string;
  origin: string;
  created_at: string;
  observed_messages: number;
}

export interface ContraparteInput {
  name: string;
  domain?: string;
  email?: string;
  contact_name?: string;
  kind: TipoDeContraparte;
  handles_payments?: boolean;
  notes?: string;
}

export interface SugerenciaDeContraparte {
  name: string;
  domain: string;
  email: string;
  messages: number;
  mailboxes: number;
  first_seen: string | null;
  last_seen: string | null;
}


// --------------------------------------------------------------------------- //
// Autenticacion y sesiones
// --------------------------------------------------------------------------- //

/** Quien soy: lo que devuelve GET /api/auth/session. */
export interface Sesion {
  usuario: Usuario;
  tenant: TenantResumen;
  rol: RolDeCuenta;
  visibilidad: NivelDeVisibilidad;
  /** Casilla propia: sobre sus correos siempre se ve el contenido original. */
  casilla_vinculada: string | null;
  /** La sesion es la implicita del modo demo, sin login real. */
  demo: boolean;
}

/**
 * Resultado del login.
 *
 * O trae la sesion (`token` + `usuario` + `tenant`), o trae
 * `requiere_empresa` con las candidatas para reintentar eligiendo una. Nunca
 * las dos cosas: el mismo correo puede existir en varias empresas, y si la
 * contrasena valida en mas de una hay que preguntar.
 */
export interface LoginOut {
  token: string | null;
  usuario: Usuario | null;
  tenant: TenantResumen | null;
  requiere_empresa: boolean;
  empresas: TenantResumen[];
}

/** Lo que se ve detras de un link de invitacion, antes de aceptarlo. */
export interface Invitacion {
  email: string;
  full_name: string;
  empresa: string;
  vence: string;
}

/** Se devuelve una sola vez: el token del link no se puede reconstruir despues. */
export interface InvitacionCreada {
  link: string;
  vence: string;
}

/** Token de larga vida para la extension de Chrome. Se muestra una sola vez. */
export interface TokenDeExtension {
  token: string;
  vence: string;
}
