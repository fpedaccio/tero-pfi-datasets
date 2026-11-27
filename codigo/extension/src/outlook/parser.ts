// Lectura del DOM de Outlook en la Web (outlook.live.com y Microsoft 365).
//
// Misma filosofia que src/gmail/parser.ts: funciones puras (Element -> datos),
// sin chrome.* ni estado global, testeadas con jsdom sobre fixtures. Ante un DOM
// inesperado devuelven null o una lista vacia, JAMAS lanzan: Outlook no puede
// dejar de funcionar por la extension.
//
// Hay que decirlo de entrada: estos selectores NO se calibraron contra un
// Outlook en la Web real. Las fixtures (tests/fixtures/outlook_*.html)
// reproducen el patron conocido de la pagina, con datos inventados. Outlook
// ofusca sus clases CSS y las rota con cada version, asi que aca no se usa
// ninguna: cada dato se busca por atributos semanticos o de accesibilidad
// (role, aria-label, title, data-app-section, data-convid, id de prefijo
// estable) y, cuando esos faltan, por una regla estructural explicita. Cada
// lista de selectores va del mas semantico al mas arriesgado.

import { esElemento, huella, primeraDireccion, REGEX_DE_CORREO, textoVisible } from "../comun/dom";
import type { DatosDeFila, DatosDelMensaje } from "../comun/tipos";
import { LIMITE_DE_CUERPO, LIMITE_DE_FRAGMENTO } from "../gmail/parser";

// ---------------------------------------------------------------------------
// Region observada
// ---------------------------------------------------------------------------

/** A diferencia de Gmail, en Outlook la lista y el panel de lectura no viven
 * dentro de un mismo div[role="main"]: el role="main" suele ser solo el panel
 * de lectura. Se observa el modulo que contiene a los dos y, si no aparece, el
 * body: el MutationObserver lleva debounce, asi que observar de mas cuesta
 * barridos, no congelamientos. */
const SELECTORES_DE_REGION = [
  "#MainModule",
  '[data-app-section="MainModule"]',
  "#app",
  'div[role="main"]',
];

export function extraerRegionPrincipal(documento: Document | null | undefined): Element | null {
  try {
    if (!documento || typeof documento.querySelector !== "function") return null;
    for (const selector of SELECTORES_DE_REGION) {
      const region = documento.querySelector(selector);
      if (region) return region;
    }
    return documento.body ?? null;
  } catch (error) {
    console.warn("[tero] no se pudo ubicar la region de Outlook", error);
    return null;
  }
}

// ---------------------------------------------------------------------------
// Mensaje abierto
// ---------------------------------------------------------------------------

/** Cuerpo de cada mensaje expandido. Outlook le pone al contenedor un id con
 * prefijo estable (UniqueMessageBody_N) y una etiqueta de accesibilidad que
 * depende del idioma de la interfaz. Un mensaje colapsado no tiene ninguno. */
const SELECTORES_DE_CUERPO = [
  'div[id^="UniqueMessageBody"]',
  'div[aria-label="Message body"]',
  'div[aria-label="Cuerpo del mensaje"]',
];

/** Inicio del historial citado. Outlook reescribe los ids del HTML del correo
 * con el prefijo "x_" al mostrarlo, por eso se buscan por sufijo o por
 * contenido y no por igualdad: divRplyFwdMsg es el encabezado "De: ... Enviado:
 * ..." de la respuesta, y appendonsend la marca que Outlook deja justo antes. */
const SELECTORES_DE_INICIO_DE_CITA = '[id$="divRplyFwdMsg"], [id*="appendonsend"]';

/** Citas que no tienen un inicio marcado (correos que vienen de otros
 * clientes): se quitan sueltas. */
const SELECTORES_DE_CITA = "blockquote, div.gmail_quote";

/** Cuantos niveles subir desde el cuerpo buscando la tarjeta. El encabezado de
 * un mensaje esta a pocos niveles de su cuerpo; si hay que subir mas, lo que se
 * encuentra ya no es la tarjeta. */
const PROFUNDIDAD_MAXIMA = 15;

function cuerposDe(raiz: ParentNode): Element[] {
  for (const selector of SELECTORES_DE_CUERPO) {
    const cuerpos = Array.from(raiz.querySelectorAll(selector));
    if (cuerpos.length > 0) return cuerpos;
  }
  return [];
}

/** El cuerpo del mensaje de una tarjeta, o null si esta colapsada. */
export function extraerNodoDelCuerpo(tarjeta: Element | null | undefined): Element | null {
  try {
    if (!esElemento(tarjeta)) return null;
    return cuerposDe(tarjeta)[0] ?? null;
  } catch (error) {
    console.warn("[tero] no se pudo ubicar el cuerpo del mensaje de Outlook", error);
    return null;
  }
}

/** "Nombre <mail>" con lo que haya. */
function armarRemitente(nombre: string, direccion: string): string {
  const limpio = nombre.replace(/<[^>]*>/g, "").replace(/^\s*(De|From)\s*:\s*/i, "").trim();
  return limpio && !limpio.includes("@") && limpio !== direccion
    ? `${limpio} <${direccion}>`
    : direccion;
}

/** Remitente de un nodo de encabezado, segun el selector que lo encontro. */
function remitenteDeNodo(nodo: Element): string | null {
  const titulo = nodo.getAttribute("title") ?? "";
  const etiqueta = nodo.getAttribute("aria-label") ?? "";
  const direccion = primeraDireccion([titulo, etiqueta]);
  if (!direccion) return null;
  // Con title, el texto visible es el nombre. Con aria-label, el nombre viaja
  // en la misma etiqueta ("De: Marisa Lopez <marisa@...>").
  const nombre = titulo.includes("@") ? textoVisible(nodo) : etiqueta.split("<")[0];
  return armarRemitente(nombre, direccion);
}

const REGEX_NOMBRE_Y_DIRECCION = new RegExp(
  `([^<>\\n]{1,80})<\\s*(${REGEX_DE_CORREO.source})\\s*>`,
  "u",
);

/** Remitente del encabezado de una tarjeta, sin mirar adentro del cuerpo (ahi
 * puede haber cualquier direccion, incluida la que el atacante quiera).
 *
 * El ultimo recurso es la primera direccion del texto del encabezado: el "De"
 * va antes que el "Para" en el orden del documento. */
export function extraerRemitenteDeTarjeta(
  tarjeta: Element | null | undefined,
  cuerpo?: Element | null,
): string | null {
  try {
    if (!esElemento(tarjeta)) return null;
    const delCuerpo = cuerpo ?? extraerNodoDelCuerpo(tarjeta);
    const fuera = (nodo: Element) => !delCuerpo || !delCuerpo.contains(nodo);

    for (const selector of ['span[title*="@"]', '[title*="@"]', '[aria-label*="@"]']) {
      for (const nodo of Array.from(tarjeta.querySelectorAll(selector))) {
        if (!fuera(nodo)) continue;
        const remitente = remitenteDeNodo(nodo);
        if (remitente) return remitente;
      }
    }

    const copia = tarjeta.cloneNode(true) as Element;
    cuerposDe(copia).forEach((nodo) => nodo.remove());
    const texto = textoVisible(copia);
    const completo = texto.match(REGEX_NOMBRE_Y_DIRECCION);
    if (completo) return armarRemitente(completo[1], completo[2]);
    const suelta = texto.match(REGEX_DE_CORREO);
    return suelta ? suelta[0] : null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el remitente en Outlook", error);
    return null;
  }
}

/** La tarjeta de un cuerpo: el contenedor mas chico que, ademas del cuerpo,
 * tiene un remitente.
 *
 * Outlook no marca el contenedor de cada mensaje con nada estable, asi que se
 * usa una regla estructural en lugar de un selector. Si al subir se encuentra
 * un contenedor con mas de un cuerpo, ya se paso a la conversacion entera: null,
 * porque una tarjeta con dos mensajes mezclaria remitentes. */
export function tarjetaDeCuerpo(cuerpo: Element | null | undefined): Element | null {
  try {
    if (!esElemento(cuerpo)) return null;
    let nodo = cuerpo.parentElement;
    for (let nivel = 0; nodo && nivel < PROFUNDIDAD_MAXIMA; nivel += 1) {
      if (cuerposDe(nodo).length > 1) return null;
      if (extraerRemitenteDeTarjeta(nodo, cuerpo)) return nodo;
      nodo = nodo.parentElement;
    }
    return null;
  } catch (error) {
    console.warn("[tero] no se pudo ubicar la tarjeta del mensaje en Outlook", error);
    return null;
  }
}

/** Tarjetas de los mensajes expandidos del panel de lectura. */
export function extraerTarjetas(raiz: ParentNode | null | undefined): Element[] {
  try {
    if (!raiz || typeof raiz.querySelectorAll !== "function") return [];
    const tarjetas: Element[] = [];
    for (const cuerpo of cuerposDe(raiz)) {
      const tarjeta = tarjetaDeCuerpo(cuerpo);
      if (tarjeta && !tarjetas.includes(tarjeta)) tarjetas.push(tarjeta);
    }
    return tarjetas;
  } catch (error) {
    console.warn("[tero] no se pudieron listar los mensajes de Outlook", error);
    return [];
  }
}

/** Asunto de la conversacion: el encabezado del panel de lectura. Se prefiere
 * el de la conversacion que contiene a la tarjeta, por si hay mas de un panel
 * abierto (lectura y ventana emergente). */
const SELECTORES_DE_ASUNTO = [
  '[data-app-section="ConversationContainer"] [role="heading"]',
  'div[role="main"] [role="heading"][aria-level="2"]',
  'div[role="main"] h1',
  'div[role="main"] h2',
  'div[role="main"] [role="heading"]',
];

export function extraerAsunto(
  raiz: ParentNode | null | undefined,
  tarjeta?: Element | null,
): string | null {
  try {
    const conversacion = tarjeta?.closest?.('[data-app-section="ConversationContainer"]');
    const propio = conversacion?.querySelector('[role="heading"]');
    if (propio) {
      const texto = textoVisible(propio);
      if (texto) return texto;
    }
    if (!raiz || typeof raiz.querySelector !== "function") return null;
    for (const selector of SELECTORES_DE_ASUNTO) {
      const encabezado = raiz.querySelector(selector);
      if (!encabezado) continue;
      const texto = textoVisible(encabezado);
      if (texto) return texto;
    }
    return null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el asunto en Outlook", error);
    return null;
  }
}

/** Saca `nodo` y todo lo que lo sigue en el documento, hasta `raiz`. Lo que
 * viene despues del encabezado "De: ... Enviado: ..." es el mensaje citado. */
function cortarDesde(nodo: Element, raiz: Element): void {
  let actual: Element | null = nodo;
  while (actual && actual !== raiz) {
    let hermano = actual.nextSibling;
    while (hermano) {
      const siguiente = hermano.nextSibling;
      hermano.parentNode?.removeChild(hermano);
      hermano = siguiente;
    }
    actual = actual.parentElement;
  }
  nodo.remove();
}

/** Cuerpo visible del mensaje, sin el historial citado. Se trabaja sobre un
 * clon para no tocar lo que el usuario esta viendo. Null si esta colapsado. */
export function extraerCuerpo(tarjeta: Element | null | undefined): string | null {
  try {
    const cuerpo = extraerNodoDelCuerpo(tarjeta);
    if (!cuerpo) return null;
    const copia = cuerpo.cloneNode(true) as Element;
    const inicio = copia.querySelector(SELECTORES_DE_INICIO_DE_CITA);
    if (inicio) cortarDesde(inicio, copia);
    copia.querySelectorAll(SELECTORES_DE_CITA).forEach((nodo) => nodo.remove());
    return textoVisible(copia).slice(0, LIMITE_DE_CUERPO);
  } catch (error) {
    console.warn("[tero] no se pudo extraer el cuerpo en Outlook", error);
    return null;
  }
}

/** Fecha del encabezado del mensaje, solo para la clave del cache. */
function horaDeTarjeta(tarjeta: Element, cuerpo: Element | null): string {
  for (const selector of ['[data-testid="SentReceivedSavedTime"]', "time[datetime]"]) {
    const nodo = tarjeta.querySelector(selector);
    if (nodo && (!cuerpo || !cuerpo.contains(nodo))) {
      return (nodo.getAttribute("datetime") ?? textoVisible(nodo)).trim();
    }
  }
  return "";
}

/** Clave del mensaje para el cache.
 *
 * Outlook no deja en el DOM un id del mensaje que sea estable: el de
 * UniqueMessageBody_N es un indice de la vista. La clave se deriva de
 * remitente + asunto + fecha + el principio del cuerpo, que es determinista
 * para el mismo mensaje y distinta entre mensajes de un mismo hilo. */
export function claveDeTarjeta(
  tarjeta: Element | null | undefined,
  raiz?: ParentNode | null,
): string | null {
  try {
    if (!esElemento(tarjeta)) return null;
    const cuerpo = extraerNodoDelCuerpo(tarjeta);
    const remitente = extraerRemitenteDeTarjeta(tarjeta, cuerpo);
    if (!remitente) return null;
    const partes = [
      remitente,
      extraerAsunto(raiz, tarjeta) ?? "",
      horaDeTarjeta(tarjeta, cuerpo),
      (extraerCuerpo(tarjeta) ?? "").slice(0, 200),
    ];
    return `owa:${huella(partes.join("|"))}`;
  } catch (error) {
    console.warn("[tero] no se pudo derivar la clave del mensaje en Outlook", error);
    return null;
  }
}

/** Todo lo que el analisis necesita de una tarjeta expandida, o null si le
 * falta algo esencial (remitente o cuerpo). */
export function extraerDatosDeTarjeta(
  tarjeta: Element | null | undefined,
  raiz: ParentNode | null | undefined,
): DatosDelMensaje | null {
  try {
    const cuerpo = extraerCuerpo(tarjeta);
    const remitente = extraerRemitenteDeTarjeta(tarjeta);
    const clave = claveDeTarjeta(tarjeta, raiz);
    if (!clave || !remitente || cuerpo === null) return null;
    return { clave, remitente, asunto: extraerAsunto(raiz, tarjeta) ?? "", cuerpo };
  } catch (error) {
    console.warn("[tero] no se pudieron extraer los datos del mensaje en Outlook", error);
    return null;
  }
}

/** Casilla del usuario, desde el control de cuenta del encabezado de Microsoft
 * o, si no esta renderizado, desde la raiz del arbol de carpetas, que lleva la
 * direccion en el title. */
const SELECTORES_DE_CASILLA = [
  "#mectrl_currentAccount_secondary",
  "#O365_MainLink_Me",
  '#O365_HeaderRightRegion [aria-label*="@"]',
  '[role="banner"] [aria-label*="@"]',
  '[role="tree"] [title*="@"]',
];

export function extraerCasillaPropia(raiz: ParentNode | null | undefined): string | null {
  try {
    if (!raiz || typeof raiz.querySelector !== "function") return null;
    for (const selector of SELECTORES_DE_CASILLA) {
      const nodo = raiz.querySelector(selector);
      if (!nodo) continue;
      const direccion = primeraDireccion([
        textoVisible(nodo),
        nodo.getAttribute("aria-label"),
        nodo.getAttribute("title"),
      ]);
      if (direccion) return direccion.toLowerCase();
    }
    return null;
  } catch (error) {
    console.warn("[tero] no se pudo detectar la casilla propia en Outlook", error);
    return null;
  }
}

// ---------------------------------------------------------------------------
// Vista de lista del buzon
// ---------------------------------------------------------------------------
//
// Igual que en Gmail, es lo mas fragil. Las filas si tienen de donde agarrarse
// (role="option" dentro de un role="listbox", y data-convid), pero el interior
// de la fila es un arbol de divs con clases ofuscadas. Se lee por estructura:
// el remitente es el nodo con la direccion en el title, la hora el que parece
// una fecha, y entre lo que queda, el asunto es la primera linea y el
// fragmento la siguiente.

/** El role="option" va primero porque lo tiene toda fila; data-convid puede
 * faltar (o estar en un div interno), y si ganara se perderian esas filas. */
const SELECTORES_DE_FILA = [
  'div[role="listbox"] [role="option"]',
  '[data-app-section="MessageList"] [role="option"]',
  'div[role="listbox"] div[data-convid]',
  '[data-app-section="MessageList"] div[data-convid]',
];

const SELECTORES_DE_REMITENTE_DE_FILA = ['span[title*="@"]', '[title*="@"]', '[aria-label*="@"]'];

const REGEX_DE_FECHA = /\b\d{1,2}:\d{2}\b|\b\d{1,2}\/\d{1,2}(\/\d{2,4})?\b|\b\d{4}-\d{2}-\d{2}\b/;

export function extraerFilas(raiz: ParentNode | null | undefined): Element[] {
  try {
    if (!raiz || typeof raiz.querySelectorAll !== "function") return [];
    for (const selector of SELECTORES_DE_FILA) {
      const filas = Array.from(raiz.querySelectorAll(selector));
      if (filas.length > 0) return filas;
    }
    return [];
  } catch (error) {
    console.warn("[tero] no se pudieron listar las filas de la lista de Outlook", error);
    return [];
  }
}

function nodoDelRemitente(fila: Element): Element | null {
  for (const selector of SELECTORES_DE_REMITENTE_DE_FILA) {
    for (const nodo of Array.from(fila.querySelectorAll(selector))) {
      if (remitenteDeNodo(nodo)) return nodo;
    }
  }
  return null;
}

/** Remitente de la fila. Sin direccion, null: a diferencia de Gmail, la lista de
 * Outlook la expone en el title del nombre, asi que su falta delata que la fila
 * no es un correo o que el markup cambio. */
export function extraerRemitenteDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const nodo = nodoDelRemitente(fila);
    return nodo ? remitenteDeNodo(nodo) : null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el remitente de la fila de Outlook", error);
    return null;
  }
}

function nodoDeLaHora(fila: Element): Element | null {
  const conDatetime = fila.querySelector("time[datetime]");
  if (conDatetime) return conDatetime;
  for (const nodo of Array.from(fila.querySelectorAll("[title]"))) {
    const titulo = nodo.getAttribute("title") ?? "";
    if (!titulo.includes("@") && REGEX_DE_FECHA.test(titulo)) return nodo;
  }
  for (const nodo of Array.from(fila.querySelectorAll("span, div"))) {
    if (nodo.children.length > 0) continue;
    const texto = textoVisible(nodo);
    if (texto.length <= 24 && REGEX_DE_FECHA.test(texto)) return nodo;
  }
  return null;
}

/** Hora de la fila: el title (fecha completa) antes que el texto visible, que
 * cambia solo con los dias ("9:41" hoy, "6/8" pasado manana). */
export function extraerHoraDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const nodo = nodoDeLaHora(fila);
    if (!nodo) return null;
    const valor =
      nodo.getAttribute("datetime") || nodo.getAttribute("title") || textoVisible(nodo);
    return valor.trim() || null;
  } catch (error) {
    console.warn("[tero] no se pudo leer la hora de la fila de Outlook", error);
    return null;
  }
}

/** Lineas de texto de la fila que no son el remitente ni la hora: las hojas con
 * texto, en orden. Se descartan los botones, lo oculto a la accesibilidad (las
 * iniciales del avatar) y las hojas de uno o dos caracteres (iconos). */
function lineasDeFila(fila: Element): Element[] {
  const remitente = nodoDelRemitente(fila);
  const hora = nodoDeLaHora(fila);
  return Array.from(fila.querySelectorAll("span, div")).filter((nodo) => {
    if (nodo.children.length > 0) return false;
    if (remitente && (remitente === nodo || remitente.contains(nodo))) return false;
    if (hora && (hora === nodo || hora.contains(nodo))) return false;
    if (nodo.closest('button, [role="button"], [aria-hidden="true"]')) return false;
    const texto = textoVisible(nodo);
    return texto.length > 2 && !(texto.length <= 24 && REGEX_DE_FECHA.test(texto));
  });
}

/** El asunto: la linea cuyo title repite su texto (Outlook lo pone para el
 * tooltip del asunto truncado) y, si ninguna lo tiene, la primera linea. */
function nodoDelAsunto(fila: Element): Element | null {
  const lineas = lineasDeFila(fila);
  const conTitulo = lineas.find(
    (nodo) => (nodo.getAttribute("title") ?? "").trim() === textoVisible(nodo),
  );
  return conTitulo ?? lineas[0] ?? null;
}

export function extraerAsuntoDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const nodo = nodoDelAsunto(fila);
    return nodo ? textoVisible(nodo) || null : null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el asunto de la fila de Outlook", error);
    return null;
  }
}

/** Fragmento: la linea que sigue al asunto. Es todo el cuerpo que la lista deja
 * ver, de ahi que el veredicto de la fila sea preliminar. */
export function extraerFragmentoDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const lineas = lineasDeFila(fila);
    const asunto = nodoDelAsunto(fila);
    const indice = asunto ? lineas.indexOf(asunto) : -1;
    const siguiente = lineas[indice + 1];
    if (indice < 0 || !siguiente) return null;
    const texto = textoVisible(siguiente);
    return texto ? texto.slice(0, LIMITE_DE_FRAGMENTO) : null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el fragmento de la fila de Outlook", error);
    return null;
  }
}

/** Clave de la fila. data-convid (en la fila o en un div interno) identifica la
 * conversacion, no el mensaje: si
 * llega una respuesta nueva la fila cambia de hora y de fragmento, y el
 * veredicto cacheado ya no le corresponde. Por eso se le suma la huella de esos
 * dos datos. Sin data-convid, la huella de remitente + asunto + hora. */
export function claveDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const hora = extraerHoraDeFila(fila) ?? "";
    const conId = fila.matches("[data-convid], [data-item-id]")
      ? fila
      : fila.querySelector("[data-convid], [data-item-id]");
    const directa = conId?.getAttribute("data-convid") || conId?.getAttribute("data-item-id");
    if (directa) return `${directa}:${huella(`${hora}|${extraerFragmentoDeFila(fila) ?? ""}`)}`;

    const partes = [extraerRemitenteDeFila(fila) ?? "", extraerAsuntoDeFila(fila) ?? "", hora];
    if (partes.every((parte) => parte === "")) return null;
    return `owa-fila:${huella(partes.join("|"))}`;
  } catch (error) {
    console.warn("[tero] no se pudo derivar la clave de la fila de Outlook", error);
    return null;
  }
}

/** Lo que el analisis de lista necesita de una fila, o null si la fila no es un
 * correo legible (sin remitente o sin asunto ni fragmento). */
export function extraerDatosDeFila(fila: Element | null | undefined): DatosDeFila | null {
  try {
    const clave = claveDeFila(fila);
    if (!clave) return null;
    const remitente = extraerRemitenteDeFila(fila);
    if (!remitente) return null;
    const asunto = extraerAsuntoDeFila(fila);
    const fragmento = extraerFragmentoDeFila(fila);
    if (!asunto && !fragmento) return null;
    return { clave, remitente, asunto: asunto ?? "", fragmento: fragmento ?? "" };
  } catch (error) {
    console.warn("[tero] no se pudieron extraer los datos de la fila de Outlook", error);
    return null;
  }
}

/** Nodo del asunto de la fila, para anclar la marca a su lado. */
export function extraerNodoDelAsuntoDeFila(fila: Element | null | undefined): Element | null {
  try {
    return esElemento(fila) ? nodoDelAsunto(fila) : null;
  } catch (error) {
    console.warn("[tero] no se pudo ubicar el asunto de la fila de Outlook", error);
    return null;
  }
}
