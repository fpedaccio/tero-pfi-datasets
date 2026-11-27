// Lectura del DOM de Gmail.
//
// Todas las funciones de este modulo son puras (Element -> datos), no tocan
// chrome.* ni estado global, y estan pensadas para testearse con jsdom sobre
// fixtures de HTML. Regla del modulo: ante un DOM inesperado devuelven null,
// JAMAS lanzan. Gmail cambia su markup sin aviso y una excepcion aca no puede
// romper ni la extension ni -peor- la bandeja del usuario.
//
// Los selectores se apoyan en atributos semanticos (data-message-id, span[email],
// role="main") y no en las clases ofuscadas que Gmail rota en cada build. Las
// dos excepciones son .a3s (cuerpo) y .hP (asunto), clases historicamente
// estables que igual llevan fallback o devuelven null.

import { esElemento, huella, primeraDireccion, REGEX_DE_CORREO, textoVisible } from "../comun/dom";
import type { DatosDeFila, DatosDelMensaje } from "../comun/tipos";

/** Limite de caracteres del cuerpo que viaja al analisis. */
export const LIMITE_DE_CUERPO = 20000;

/** Limite del fragmento de una fila. Gmail muestra unos cien caracteres; el
 * margen es para que un cambio de su lado no nos sorprenda. */
export const LIMITE_DE_FRAGMENTO = 500;

/** Todas las tarjetas de mensaje de un hilo (expandidas o no). */
export function extraerTarjetas(raiz: ParentNode | null | undefined): Element[] {
  try {
    if (!raiz || typeof raiz.querySelectorAll !== "function") return [];
    return Array.from(raiz.querySelectorAll("div[data-message-id]"));
  } catch (error) {
    console.warn("[tero] no se pudieron listar las tarjetas del hilo", error);
    return [];
  }
}

/** Clave estable del mensaje para el cache: data-legacy-message-id, con
 * fallback a data-message-id. */
export function claveDeTarjeta(tarjeta: Element | null | undefined): string | null {
  try {
    if (!esElemento(tarjeta)) return null;
    const clave =
      tarjeta.getAttribute("data-legacy-message-id") || tarjeta.getAttribute("data-message-id");
    return clave || null;
  } catch (error) {
    console.warn("[tero] no se pudo leer la clave de la tarjeta", error);
    return null;
  }
}

/** Remitente como "Nombre <mail@dominio>", armado desde los atributos
 * name/email del span del encabezado. Sin direccion no hay analisis: null. */
export function extraerRemitente(tarjeta: Element | null | undefined): string | null {
  try {
    if (!esElemento(tarjeta)) return null;
    const span = tarjeta.querySelector("span[email]");
    if (!span) return null;
    const email = (span.getAttribute("email") ?? "").trim();
    if (!email || !REGEX_DE_CORREO.test(email)) return null;
    const nombre = (span.getAttribute("name") ?? "").trim();
    return nombre && nombre !== email ? `${nombre} <${email}>` : email;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el remitente", error);
    return null;
  }
}

/** Asunto del hilo: h2.hP dentro de div[role="main"], con fallback al primer
 * h2 de esa region. */
export function extraerAsunto(raiz: ParentNode | null | undefined): string | null {
  try {
    if (!raiz || typeof raiz.querySelector !== "function") return null;
    const principal = raiz.querySelector('div[role="main"]');
    if (!principal) return null;
    const encabezado = principal.querySelector("h2.hP") ?? principal.querySelector("h2");
    if (!encabezado) return null;
    return textoVisible(encabezado);
  } catch (error) {
    console.warn("[tero] no se pudo extraer el asunto", error);
    return null;
  }
}

/** Cuerpo visible del mensaje, sin el historial citado.
 *
 * Se clona el nodo para remover div.gmail_quote y blockquote sin tocar lo que
 * el usuario esta viendo: el historial citado repite mensajes que ya se
 * analizaron (o se analizaran) por su propia tarjeta y distorsiona la capa
 * semantica. Null si la tarjeta no tiene cuerpo (mensaje colapsado). */
export function extraerCuerpo(tarjeta: Element | null | undefined): string | null {
  try {
    if (!esElemento(tarjeta)) return null;
    const cuerpo = tarjeta.querySelector("div.a3s");
    if (!cuerpo) return null;
    const copia = cuerpo.cloneNode(true) as Element;
    copia.querySelectorAll("div.gmail_quote, blockquote").forEach((nodo) => nodo.remove());
    return textoVisible(copia).slice(0, LIMITE_DE_CUERPO);
  } catch (error) {
    console.warn("[tero] no se pudo extraer el cuerpo", error);
    return null;
  }
}

/** Casilla propia del usuario: el enlace de cuenta de Google lleva un
 * aria-label del estilo "Cuenta de Google: Nombre (usuario@gmail.com)". */
export function extraerCasillaPropia(raiz: ParentNode | null | undefined): string | null {
  try {
    if (!raiz || typeof raiz.querySelector !== "function") return null;
    const enlace = raiz.querySelector('a[href*="SignOutOptions"]');
    if (!enlace) return null;
    const etiqueta = enlace.getAttribute("aria-label") ?? "";
    const coincidencia = etiqueta.match(REGEX_DE_CORREO);
    return coincidencia ? coincidencia[0] : null;
  } catch (error) {
    console.warn("[tero] no se pudo detectar la casilla propia", error);
    return null;
  }
}

/** Todo lo que el analisis necesita de una tarjeta expandida, o null si a la
 * tarjeta le falta algo esencial (clave, remitente o cuerpo). */
export function extraerDatosDeTarjeta(
  tarjeta: Element | null | undefined,
  raiz: ParentNode | null | undefined,
): DatosDelMensaje | null {
  try {
    const clave = claveDeTarjeta(tarjeta);
    const remitente = extraerRemitente(tarjeta);
    const cuerpo = extraerCuerpo(tarjeta);
    if (!clave || !remitente || cuerpo === null) return null;
    return {
      clave,
      remitente,
      // El asunto puede faltar sin invalidar el analisis: la API lo admite vacio.
      asunto: extraerAsunto(raiz) ?? "",
      cuerpo,
    };
  } catch (error) {
    console.warn("[tero] no se pudieron extraer los datos de la tarjeta", error);
    return null;
  }
}

// ---------------------------------------------------------------------------
// Vista de lista del buzon
// ---------------------------------------------------------------------------
//
// Esta es la parte mas fragil de todo el proyecto y conviene decirlo de entrada.
// El mensaje abierto tiene atributos semanticos de los que agarrarse
// (data-message-id, span[email]); la fila de la lista, casi ninguno: es una
// tabla de clases cortas y ofuscadas -zA, bog, y2, yP- que sobrevivieron muchos
// anios pero no son un contrato. De ahi la forma de este bloque: cada dato se
// busca por una lista ordenada de selectores, del mas semantico al mas
// arriesgado, y si ninguno da resultado la funcion devuelve null. Una fila que
// no se puede leer se omite; nunca se inventa un veredicto sobre datos a medias.

/** Selectores de fila, del mas confiable al mas generico. Se prueban en orden y
 * gana el primero que devuelva algo. Los fallbacks se restringen a `tr` a
 * proposito: `[data-legacy-message-id]` suelto tambien matchea las tarjetas del
 * hilo abierto, y confundir las dos vistas seria peor que no marcar nada. */
const SELECTORES_DE_FILA = [
  "tr.zA",
  'tr[role="row"]',
  "tr[data-legacy-message-id], tr[data-thread-id]",
];

/** Atributos que identifican la fila, dentro de un descendiente del `tr`.
 *
 * Calibrado contra un Gmail real (octubre de 2026): el `tr` NO lleva ningun id
 * -ni `data-legacy-message-id` ni `data-thread-id`-, pero un `span` hijo lleva
 * los tres, uno por fila y con valor unico en las cincuenta de la pantalla. Sin
 * esto la clave caia siempre en la huella de remitente+asunto+hora, que es
 * correcta pero fragil: cambia si Gmail reformatea el titulo de la hora.
 *
 * El orden importa. `data-legacy-last-message-id` identifica el ULTIMO mensaje
 * del hilo, que es justo el que la fila muestra; los ids de hilo sobreviven a la
 * llegada de un mensaje nuevo, y entonces el cache devolveria el veredicto del
 * mensaje viejo para una fila que ya muestra otro contenido. */
const SELECTORES_DE_ID_DE_FILA = [
  "[data-legacy-last-message-id]",
  "[data-legacy-message-id]",
  "[data-legacy-thread-id]",
  "[data-thread-id]",
];

/** Selectores del remitente dentro de la fila. span[email] es el bueno (trae los
 * atributos email y name); el resto son las clases que Gmail usa para el nombre
 * visible cuando no expone la direccion. */
const SELECTORES_DE_REMITENTE = [
  "span[email]",
  "span[data-hovercard-id]",
  "span.yP",
  "span.zF",
];

/** Selectores de la hora de la fila. Se prefiere el atributo title -que trae la
 * fecha completa- sobre el texto visible, porque el texto visible cambia solo:
 * hoy dice "9:41" y en tres dias dice "6 ago". Si la hora entra en la huella de
 * la fila (ver claveDeFila), tiene que ser algo que no se mueva. */
const SELECTORES_DE_HORA = ["td.xW span[title]", "span.xW span[title]", "td.xW", "span.xW"];

/** Filas de la vista de lista, dentro de div[role="main"]. Vacio si no se
 * encuentra la region o si ningun selector matchea. */
export function extraerFilas(raiz: ParentNode | null | undefined): Element[] {
  try {
    if (!raiz || typeof raiz.querySelector !== "function") return [];
    const principal = raiz.querySelector('div[role="main"]');
    if (!principal) return [];
    for (const selector of SELECTORES_DE_FILA) {
      const filas = Array.from(principal.querySelectorAll(selector));
      if (filas.length > 0) return filas;
    }
    return [];
  } catch (error) {
    console.warn("[tero] no se pudieron listar las filas de la lista", error);
    return [];
  }
}

/** Hora de la fila tal como Gmail la expone. Se usa para desempatar la huella,
 * no para mandarla al backend (received_at no viaja: ver el README). */
export function extraerHoraDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    for (const selector of SELECTORES_DE_HORA) {
      const nodo = fila.querySelector(selector);
      if (!nodo) continue;
      const titulo = (nodo.getAttribute("title") ?? "").trim();
      if (titulo) return titulo;
      const texto = textoVisible(nodo);
      if (texto) return texto;
    }
    return null;
  } catch (error) {
    console.warn("[tero] no se pudo leer la hora de la fila", error);
    return null;
  }
}

/** Clave estable de la fila.
 *
 * Tres intentos, de mas estable a menos. Primero los ids que Gmail deja en el
 * propio `tr`. Despues los que deja en un `span` hijo, que en el Gmail real son
 * los unicos que hay (ver SELECTORES_DE_ID_DE_FILA). Recien si no aparece
 * ninguno se deriva de remitente + asunto + hora: los tres datos que la fila si
 * muestra. Null solo si la fila no tiene ni uno de los tres, que es la senal de
 * que no es una fila de correo (encabezado, separador de seccion, fila de
 * publicidad). */
export function claveDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const directa =
      fila.getAttribute("data-legacy-message-id") || fila.getAttribute("data-thread-id");
    if (directa) return directa;

    for (const selector of SELECTORES_DE_ID_DE_FILA) {
      const nodo = fila.querySelector(selector);
      if (!nodo) continue;
      // El selector es "[attr]", asi que el nombre del atributo sale de sacarle
      // los corchetes: se lee el que efectivamente matcheo, no el primero de la
      // lista, que en este nodo puede no estar.
      const atributo = selector.slice(1, -1);
      const valor = (nodo.getAttribute(atributo) ?? "").trim();
      if (valor) return valor;
    }

    const partes = [
      extraerRemitenteDeFila(fila) ?? "",
      extraerAsuntoDeFila(fila) ?? "",
      extraerHoraDeFila(fila) ?? "",
    ];
    if (partes.every((parte) => parte === "")) return null;
    return `fila:${huella(partes.join("|"))}`;
  } catch (error) {
    console.warn("[tero] no se pudo derivar la clave de la fila", error);
    return null;
  }
}

/** Remitente de la fila: "Nombre <mail@dominio>" cuando la fila expone la
 * direccion, y solo el nombre visible cuando no.
 *
 * A diferencia de extraerRemitente (mensaje abierto), aca la falta de direccion
 * NO invalida la lectura. La lista muchas veces muestra unicamente "Banco Nacion"
 * y ese nombre visible es justo el vector del engano: la capa semantica y la de
 * relaciones tienen algo que decir sobre el nombre incluso sin el dominio. */
export function extraerRemitenteDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    for (const selector of SELECTORES_DE_REMITENTE) {
      const span = fila.querySelector(selector);
      if (!span) continue;
      const direccion = primeraDireccion([
        span.getAttribute("email"),
        span.getAttribute("data-hovercard-id"),
        span.getAttribute("title"),
        span.parentElement?.getAttribute("title"),
      ]);
      const nombre = (span.getAttribute("name") ?? textoVisible(span)).trim();
      if (direccion && nombre && nombre !== direccion) return `${nombre} <${direccion}>`;
      if (direccion) return direccion;
      if (nombre) return nombre;
    }
    // Ultimo recurso: el title del contenedor del remitente, que en algunas
    // versiones de la lista lleva "Nombre <mail@dominio>" completo.
    const contenedor = fila.querySelector("td.yX[title], div.yW[title], td.yX span[title]");
    const titulo = (contenedor?.getAttribute("title") ?? "").trim();
    return titulo || null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el remitente de la fila", error);
    return null;
  }
}

/** La celda (o el div) donde vive el asunto. Tres intentos, cada vez menos
 * atado a las clases de Gmail. */
function celdaDelAsunto(fila: Element): Element | null {
  const fragmento = fila.querySelector("span.y2");
  const cercana = fragmento?.closest("td");
  if (cercana) return cercana;

  const conocida = fila.querySelector("div.y6, td.a4W, td.xT");
  if (conocida) return conocida;

  // Ultimo recurso sin depender de ninguna clase: de todas las celdas de la
  // fila, la del asunto es la que mas texto tiene. La casilla de seleccion, la
  // estrella y la hora aportan dos o tres caracteres; el asunto, decenas.
  let mejor: Element | null = null;
  let largo = 0;
  for (const celda of Array.from(fila.querySelectorAll("td"))) {
    const texto = textoVisible(celda);
    if (texto.length > largo) {
      largo = texto.length;
      mejor = celda;
    }
  }
  return mejor;
}

/** Asunto de la fila. span.bog es el selector conocido; el fallback busca en la
 * celda del asunto, salteando el fragmento mismo y cualquier span que lo
 * envuelva (envolverlo devolveria asunto + fragmento pegados). */
export function extraerAsuntoDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const directo = fila.querySelector("span.bog");
    if (directo) {
      const texto = textoVisible(directo);
      if (texto) return texto;
    }

    const celda = celdaDelAsunto(fila);
    if (!celda) return null;
    const fragmento = fila.querySelector("span.y2");
    for (const span of Array.from(celda.querySelectorAll("span"))) {
      if (fragmento && (span === fragmento || span.contains(fragmento))) continue;
      const texto = textoVisible(span);
      if (texto) return texto;
    }
    // Ni un span: el texto de la celda menos el fragmento es lo mas cerca del
    // asunto que se puede llegar sin adivinar.
    const completo = textoVisible(celda);
    const soloAsunto = fragmento
      ? completo.replace(textoVisible(fragmento), "").trim()
      : completo;
    return soloAsunto || null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el asunto de la fila", error);
    return null;
  }
}

/** Fragmento (snippet) de la fila, sin el " - " con el que Gmail lo separa del
 * asunto. Este es TODO el cuerpo que la lista deja ver: de aca sale la debilidad
 * del veredicto preliminar. */
export function extraerFragmentoDeFila(fila: Element | null | undefined): string | null {
  try {
    if (!esElemento(fila)) return null;
    const nodo = fila.querySelector("span.y2");
    if (!nodo) return null;
    const texto = textoVisible(nodo).replace(/^\s*[-–—]\s*/, "");
    return texto ? texto.slice(0, LIMITE_DE_FRAGMENTO) : null;
  } catch (error) {
    console.warn("[tero] no se pudo extraer el fragmento de la fila", error);
    return null;
  }
}

/** Todo lo que el analisis de lista necesita de una fila.
 *
 * Se exige un remitente y algo de contenido (asunto o fragmento). El remitente
 * es obligatorio por dos razones: es lo que toda fila de correo muestra, asi que
 * su ausencia delata que la fila no es un correo -encabezado de la tabla,
 * separador de "Anteriores", banner de promocion-, y sin el las capas 1, 2 y 3
 * no tienen nada que evaluar, con lo cual el veredicto seria puro ruido. Los
 * campos que si pueden faltar viajan vacios: el esquema del lote los admite. */
export function extraerDatosDeFila(fila: Element | null | undefined): DatosDeFila | null {
  try {
    const clave = claveDeFila(fila);
    if (!clave) return null;
    const remitente = extraerRemitenteDeFila(fila);
    if (!remitente) return null;
    const asunto = extraerAsuntoDeFila(fila);
    const fragmento = extraerFragmentoDeFila(fila);
    if (!asunto && !fragmento) return null;
    return {
      clave,
      remitente,
      asunto: asunto ?? "",
      fragmento: fragmento ?? "",
    };
  } catch (error) {
    console.warn("[tero] no se pudieron extraer los datos de la fila", error);
    return null;
  }
}
