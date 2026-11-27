// Banner de veredicto que se inserta dentro de la tarjeta del mensaje.
//
// El contenido vive en un Shadow DOM con mode:"closed" para que ni los estilos
// de la casilla (Gmail u Outlook) ni los scripts de la pagina puedan tocarlo. Como un shadow root
// cerrado tampoco es atravesable desde los tests, la factory crearBanner()
// devuelve ademas `raiz` -el contenedor interno del contenido-: los tests
// renderizan estados sobre esa referencia directa sin necesitar abrir el
// shadow root. Se eligio esto en lugar de mode:"open" a proposito: abrirlo
// solo para testear le abriria la puerta tambien a la pagina.
//
// Regla de oro compartida con todo el content script: nada de lo que pase aca
// puede lanzar hacia afuera. La casilla no se rompe por un banner.

import { GMAIL } from "../gmail/plataforma";
import type { Plataforma } from "../plataforma";
import type {
  AccionDeRespuesta,
  AnalyzeResponse,
  ErrorDeAnalisis,
  LayerOut,
} from "../comun/tipos";
import { TEXTO_DE_PRIVACIDAD } from "../comun/privacidad";
import {
  colorPorPuntaje,
  crearIsotipo,
  estiloDeNivel,
  FUENTE_DISPLAY,
  FUENTE_TEXTO,
  MARCA,
  nombreDeRespaldo,
  NOMBRES_DE_CAPA,
} from "./niveles";

const PIE_EFIMERO = "Análisis efímero de Tero: este correo no se guardó en ningún lado.";
// El correo ya estaba en la bandeja: el veredicto es el del panel, calculado con
// el correo completo (encabezados, autenticacion, fecha real de llegada), y la
// extension no guardo nada nuevo para mostrarlo.
const PIE_BANDEJA =
  "Veredicto de tu bandeja en Tero, calculado con el correo completo. La extensión no guardó nada nuevo.";

// El banner es el unico lugar donde el usuario se encuentra con Tero de verdad:
// el panel lo abre quien administra, este cartel lo ve quien recibe el correo.
// Por eso se dibuja con el sistema de marca completo -papel hueso, cabecera de
// Verde Monte, isotipo del manual, esquina de tarjeta- y no con el gris de una
// extension cualquiera.
//
// Dos restricciones que explican la forma:
//
// 1. **Convivir con Gmail.** Todo cuelga de `.tero`, que arranca con
//    `all: initial` adentro de un Shadow DOM cerrado: ni Gmail nos pisa ni
//    nosotros pisamos a Gmail. Ninguna regla de esta hoja selecciona por
//    etiqueta suelta fuera de `.tero`, y el ancho es el de la tarjeta del
//    mensaje, sin posicionamientos ni z-index que compitan con la interfaz.
// 2. **El error no se pinta con la escala.** Los estados sin veredicto usan la
//    tinta y el hueso de la marca, jamas un color de riesgo: un fallo de red
//    pintado de rojo se leeria como "este correo es peligroso", que es
//    exactamente lo que no sabemos. Hay un test que lo fija.
const ESTILOS = `
  .tero {
    all: initial;
    display: block;
    overflow: hidden;
    font-family: ${FUENTE_TEXTO};
    font-size: 13px;
    line-height: 1.5;
    letter-spacing: -0.009em;
    color: ${MARCA.tinta};
    background: ${MARCA.hueso};
    border: 1px solid ${MARCA.borde};
    /* rounded-tarjeta del panel: 18 px. */
    border-radius: 18px;
    box-shadow: ${MARCA.sombra};
    margin: 10px 0 14px;
  }
  .tero * { box-sizing: border-box; }

  /* -- la cabecera de marca -------------------------------------------------
     El bloque solido de Verde Monte. Es lo que hace que el cartel se lea como
     Tero de un vistazo, antes de leer una palabra. */
  .barra-marca {
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 8px 14px;
    background: ${MARCA.monte};
    color: ${MARCA.hueso};
  }
  .barra-marca .nombre-marca {
    font-family: ${FUENTE_DISPLAY};
    font-weight: 800;
    font-size: 14px;
    letter-spacing: -0.03em;
  }
  /* El rotulo de la derecha de la barra. Iba en mayusculas espaciadas
     -«ANALISIS ANTIPHISHING»- y era el ultimo que quedaba en todo el producto:
     el resto se saco cuando murio la utilidad «.antetitulo» del panel, pero el
     banner tiene su propia hoja y se escapo. En una lamina proyectada un
     rotulo en caja alta ordena; adentro de Gmail, encima de un correo, se lee
     como una etiqueta de sistema. */
  .rotulo {
    margin-left: auto;
    font-size: 11px;
    font-weight: 500;
    letter-spacing: -0.006em;
    color: rgba(249, 246, 237, 0.55);
  }

  .cuerpo { padding: 12px 14px 13px; }
  .cuerpo > :first-child { margin-top: 0; }
  .cabecera .explicacion { margin: 0; }

  /* -- el veredicto ---------------------------------------------------------
     La pildora de nivel lleva SIEMPRE la etiqueta escrita al lado del color:
     el color solo no comunica a quien no lo distingue. */
  .cabecera { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }
  .pildora {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    border: 1px solid;
    border-radius: 999px;
    padding: 2px 10px;
  }
  .punto { width: 8px; height: 8px; border-radius: 50%; display: inline-block; flex: none; }
  .etiqueta { font-weight: 600; font-size: 12.5px; }
  .riesgo {
    font-family: ${FUENTE_DISPLAY};
    font-variant-numeric: tabular-nums;
    font-weight: 700;
    letter-spacing: -0.02em;
    font-size: 15px;
    color: ${MARCA.monte};
  }
  .consigna { font-weight: 600; }
  .explicacion { margin: 7px 0 0; color: ${MARCA.tintaSuave}; }

  details { margin-top: 9px; }
  summary {
    cursor: pointer;
    font-weight: 600;
    font-size: 12.5px;
    color: ${MARCA.acento};
    list-style: none;
  }
  summary::-webkit-details-marker { display: none; }
  summary::before { content: "▸ "; }
  details[open] > summary::before { content: "▾ "; }
  ul { margin: 7px 0 0; padding-left: 18px; color: ${MARCA.tintaSuave}; }
  li { margin: 2px 0; }

  /* Las capas se hunden sobre panel-alto, como el pie de tarjeta del panel. */
  .capas {
    padding: 8px 10px;
    margin-top: 8px;
    list-style: none;
    background: ${MARCA.panelAlto};
    border-radius: 11px;
  }
  .capa { display: flex; align-items: center; gap: 9px; list-style: none; margin: 3px 0; }
  .capa .nombre { flex: 0 0 170px; color: ${MARCA.tintaSuave}; font-size: 12.5px; }
  .pista {
    flex: 1 1 auto;
    height: 6px;
    background: rgba(26, 21, 14, 0.08);
    border-radius: 999px;
    overflow: hidden;
  }
  .barra { display: block; height: 100%; border-radius: 999px; }
  .puntaje {
    flex: none;
    font-variant-numeric: tabular-nums;
    color: ${MARCA.tintaTenue};
    width: 34px;
    text-align: right;
    font-size: 12.5px;
  }
  .boosts { margin-top: 7px; padding-left: 18px; font-size: 12.5px; }
  .meta, .pii { margin: 7px 0 0; color: ${MARCA.tintaTenue}; font-size: 12px; }
  .pii { margin-top: 3px; }
  .privacidad { margin: 0; color: ${MARCA.tintaSuave}; }

  /* El pie efimero es una superficie hundida: la promesa de privacidad no es un
     detalle al pasar, es parte del contrato del producto. */
  .pie {
    margin: 12px -14px -13px;
    padding: 8px 14px;
    border-top: 1px solid ${MARCA.bordeSuave};
    background: ${MARCA.panelAlto};
    color: ${MARCA.tintaTenue};
    font-size: 11.5px;
  }

  /* -- controles ------------------------------------------------------------
     Pildoras, como en el panel: la accion principal es el bloque solido de
     Monte y las demas van de contorno sobre papel. */
  .acciones { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
  button {
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    color: ${MARCA.tinta};
    background: ${MARCA.panel};
    border: 1px solid ${MARCA.borde};
    border-radius: 999px;
    padding: 5px 14px;
    cursor: pointer;
    transition: background 150ms ease, border-color 150ms ease;
  }
  button:hover { background: ${MARCA.panelAlto}; border-color: ${MARCA.monte}; }
  button.primario {
    color: ${MARCA.hueso};
    background: ${MARCA.monte};
    border-color: ${MARCA.monte};
    box-shadow: ${MARCA.sombra};
  }
  button.primario:hover { background: ${MARCA.monteAlto}; border-color: ${MARCA.monteAlto}; }
  button:focus-visible { outline: 2px solid ${MARCA.acento}; outline-offset: 2px; }

  button:disabled { cursor: default; opacity: 0.55; }
  button:disabled:hover { background: ${MARCA.panel}; border-color: ${MARCA.borde}; }
  button.primario:disabled:hover { background: ${MARCA.monte}; border-color: ${MARCA.monte}; }
  button.sutil { background: transparent; border-color: transparent; color: ${MARCA.tintaSuave}; }
  button.sutil:hover { background: transparent; border-color: transparent; color: ${MARCA.tinta}; }
  button .icono { width: 13px; height: 13px; margin: -2px 6px 0 -2px; vertical-align: middle; }

  /* -- tu respuesta ---------------------------------------------------------
     Los mismos tres botones que «Tu respuesta» en la pagina del mensaje del
     panel. El que se aprieta queda girando un instante y la fila se reemplaza
     por la confirmacion, con el tilde dibujandose. */
  .respuesta {
    margin-top: 12px;
    padding-top: 11px;
    border-top: 1px solid ${MARCA.bordeSuave};
  }
  .respuesta .titulo-respuesta { margin: 0; font-weight: 600; font-size: 12.5px; }
  .respuesta .ayuda { margin: 2px 0 0; color: ${MARCA.tintaTenue}; font-size: 12px; }
  .respuesta .acciones { margin-top: 8px; }
  button.enviando { opacity: 1; }
  .giro {
    display: inline-block;
    width: 11px;
    height: 11px;
    margin: -2px 7px 0 -2px;
    vertical-align: middle;
    border: 2px solid currentColor;
    border-right-color: transparent;
    border-radius: 50%;
    animation: tero-giro 700ms linear infinite;
  }
  .confirmacion {
    display: flex;
    align-items: center;
    gap: 9px;
    margin-top: 8px;
    padding: 8px 11px;
    border-radius: 11px;
    background: ${MARCA.panelAlto};
    animation: tero-entra 260ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
  }
  .confirmacion .texto-confirmacion { flex: 1 1 auto; color: ${MARCA.acento}; font-weight: 600; }
  .tilde { flex: none; width: 20px; height: 20px; }
  .tilde circle {
    stroke-dasharray: 57;
    stroke-dashoffset: 57;
    animation: tero-trazo 420ms ease-out forwards;
  }
  .tilde path {
    stroke-dasharray: 14;
    stroke-dashoffset: 14;
    animation: tero-trazo 260ms ease-out 330ms forwards;
  }
  .error-respuesta { margin-top: 6px; color: ${MARCA.tinta}; }

  @keyframes tero-giro { to { transform: rotate(360deg); } }
  @keyframes tero-trazo { to { stroke-dashoffset: 0; } }
  @keyframes tero-entra {
    from { opacity: 0; transform: translateY(4px) scale(0.98); }
    to { opacity: 1; transform: none; }
  }

  @media (prefers-reduced-motion: reduce) {
    button { transition: none; }
    .giro, .confirmacion { animation: none; }
    .tilde circle, .tilde path { animation: none; stroke-dashoffset: 0; }
  }
`;

/** Cuanto queda girando el boton antes de mostrar la confirmacion. */
export const DEMORA_DE_RESPUESTA_MS = 900;

// Los textos son los de la pagina del mensaje del panel, palabra por palabra:
// la misma accion no puede confirmarse de dos maneras segun donde se apriete.
const CONFIRMACIONES: Record<AccionDeRespuesta, string> = {
  reportar:
    "Reportado. Queda asentado con tu nombre y lo ven los administradores de tu empresa.",
  legitimo:
    "Marcado como legítimo. Queda asentado con tu nombre, y Tero deja de avisarte por este remitente.",
  ignorar: "Listo, no lo contamos más.",
};

export interface AccionesDeError {
  reintentar?: () => void;
  abrirOpciones?: () => void;
}

export interface Banner {
  /** Nodo a insertar en la tarjeta (el host del shadow root). */
  host: HTMLElement;
  /** Contenedor interno del contenido. Expuesto para los tests. */
  raiz: HTMLElement;
  mostrarConsentimiento(alAceptar: () => void): void;
  mostrarCargando(): void;
  mostrarVeredicto(respuesta: AnalyzeResponse, responder?: Responder): void;
  mostrarError(error: ErrorDeAnalisis, acciones?: AccionesDeError): void;
  quitar(): void;
}

function nodo<K extends keyof HTMLElementTagNameMap>(
  etiqueta: K,
  clase: string,
  texto = "",
): HTMLElementTagNameMap[K] {
  // Todo el contenido entra por textContent: el asunto, la explicacion y las
  // acciones vienen de un correo o del servidor y jamas se interpolan como HTML.
  const elemento = document.createElement(etiqueta);
  if (clase) elemento.className = clase;
  if (texto) elemento.textContent = texto;
  return elemento;
}

/** La cabecera de marca: el bloque de Verde Monte con el isotipo.
 *
 * `ojo="grito"` -el ojo en Rojo Tero- queda reservado al veredicto critico.
 * Es el unico caso en que la marca se pinta (docs/marca-interfaz.md): si el
 * rojo apareciera tambien en un correo limpio o en un error de red, la alerta
 * que de verdad importa dejaria de distinguirse. */
function barraDeMarca(ojo: "hueco" | "grito" = "hueco"): HTMLElement {
  const barra = nodo("div", "barra-marca");
  // El isotipo es apaisado: se le da el ancho y la altura sale sola.
  barra.appendChild(crearIsotipo(26, ojo));
  barra.appendChild(nodo("span", "nombre-marca", "Tero"));
  barra.appendChild(nodo("span", "rotulo", "Análisis antiphishing"));
  return barra;
}

function filaDeCapa(capa: LayerOut): HTMLElement {
  const fila = nodo("li", "capa");
  fila.appendChild(nodo("span", "nombre", NOMBRES_DE_CAPA[capa.layer] ?? capa.name));
  const pista = nodo("span", "pista");
  const barra = nodo("span", "barra");
  const puntaje = Math.max(0, Math.min(1, capa.score));
  barra.style.width = `${Math.round(puntaje * 100)}%`;
  barra.style.backgroundColor = colorPorPuntaje(puntaje);
  pista.appendChild(barra);
  fila.appendChild(pista);
  fila.appendChild(nodo("span", "puntaje", puntaje.toFixed(2)));
  return fila;
}

const NS = "http://www.w3.org/2000/svg";

function svg(clase: string, ancho: number): SVGSVGElement {
  const elemento = document.createElementNS(NS, "svg");
  elemento.setAttribute("class", clase);
  elemento.setAttribute("viewBox", "0 0 20 20");
  elemento.setAttribute("width", String(ancho));
  elemento.setAttribute("height", String(ancho));
  elemento.setAttribute("fill", "none");
  elemento.setAttribute("stroke", "currentColor");
  elemento.setAttribute("stroke-width", "1.8");
  elemento.setAttribute("stroke-linecap", "round");
  elemento.setAttribute("stroke-linejoin", "round");
  elemento.setAttribute("aria-hidden", "true");
  return elemento;
}

function trazo(d: string): SVGPathElement {
  const camino = document.createElementNS(NS, "path");
  camino.setAttribute("d", d);
  return camino;
}

/** El triangulo de advertencia del boton de reportar, el mismo del panel. */
function iconoAlerta(): SVGSVGElement {
  const icono = svg("icono", 13);
  icono.appendChild(trazo("M10 3 L18 16.5 H2 Z"));
  icono.appendChild(trazo("M10 8.5 V11.5"));
  icono.appendChild(trazo("M10 14 V14.1"));
  return icono;
}

/** Circulo y tilde, que se dibujan solos con stroke-dashoffset. */
function tilde(): SVGSVGElement {
  const icono = svg("tilde", 20);
  icono.style.color = MARCA.acento;
  const circulo = document.createElementNS(NS, "circle");
  circulo.setAttribute("cx", "10");
  circulo.setAttribute("cy", "10");
  circulo.setAttribute("r", "9");
  icono.appendChild(circulo);
  icono.appendChild(trazo("M6 10.3 L8.8 13 L14 7.5"));
  return icono;
}

/** Lo que el banner llama para responder. Devuelve null si quedo registrado, o
 * el texto a mostrar si fallo. */
export type Responder = (accion: AccionDeRespuesta) => Promise<string | null>;

/** «Tu respuesta»: reportar, confirmar como legitimo o ignorar.
 *
 * Viaja por el mismo endpoint que el panel, asi que solo se puede responder por
 * un correo que ya esta en la bandeja: el analisis efimero no deja nada guardado
 * a lo que atarle la respuesta. Sin `responder`, los botones se muestran
 * deshabilitados con el motivo, en lugar de esconderse: que el usuario sepa que
 * existen y por que hoy no puede usarlos. */
function seccionDeRespuesta(responder?: Responder): HTMLElement {
  const seccion = nodo("div", "respuesta");
  seccion.appendChild(nodo("p", "titulo-respuesta", "Tu respuesta"));
  seccion.appendChild(
    nodo(
      "p",
      "ayuda",
      responder
        ? "Si Tero se equivocó, decíselo. Cambia cómo trata a este remitente."
        : "Este correo todavía no entró a Tero. Cuando se sincronice tu casilla vas a poder responder desde acá.",
    ),
  );

  const botonera = nodo("div", "acciones");
  const aviso = nodo("p", "ayuda error-respuesta");

  const opciones: [AccionDeRespuesta, string, string][] = [
    ["reportar", "responder-reportar primario", "Reportar como fraude"],
    ["legitimo", "responder-legitimo", "Es legítimo"],
    ["ignorar", "responder-ignorar sutil", "Ignorar"],
  ];
  const botones = opciones.map(([accion, clase, texto]) => {
    const boton = nodo("button", clase);
    const contenido = (): void => {
      boton.textContent = "";
      if (accion === "reportar") boton.appendChild(iconoAlerta());
      boton.appendChild(document.createTextNode(texto));
    };
    contenido();
    boton.disabled = !responder;
    boton.addEventListener("click", () => {
      if (boton.disabled || !responder) return;
      for (const otro of botones) otro.disabled = true;
      aviso.remove();
      // El ancho se fija antes de cambiar el texto para que la fila no salte.
      boton.style.minWidth = `${boton.offsetWidth}px`;
      boton.classList.add("enviando");
      boton.textContent = "";
      boton.appendChild(nodo("span", "giro"));
      boton.appendChild(document.createTextNode("Enviando…"));

      const inicio = Date.now();
      responder(accion)
        .catch(() => "No se pudo registrar tu respuesta.")
        .then((fallo) => {
          // El giro dura al menos un instante: si el servidor contesta en 30 ms,
          // la confirmacion aparece sin que se vea que algo se envio.
          const resto = Math.max(0, DEMORA_DE_RESPUESTA_MS - (Date.now() - inicio));
          setTimeout(() => (fallo ? revertir(fallo) : confirmar(accion)), resto);
        });

      function revertir(fallo: string): void {
        boton.classList.remove("enviando");
        boton.style.minWidth = "";
        contenido();
        for (const otro of botones) otro.disabled = false;
        aviso.textContent = fallo;
        seccion.appendChild(aviso);
      }
    });
    botonera.appendChild(boton);
    return boton;
  });
  seccion.appendChild(botonera);

  function confirmar(accion: AccionDeRespuesta): void {
    try {
      botonera.remove();
      const confirmacion = nodo("div", "confirmacion");
      confirmacion.setAttribute("role", "status");
      confirmacion.appendChild(tilde());
      confirmacion.appendChild(nodo("span", "texto-confirmacion", CONFIRMACIONES[accion]));
      seccion.appendChild(confirmacion);
    } catch (error) {
      console.warn("[tero] no se pudo mostrar la confirmacion", error);
    }
  }

  return seccion;
}

export function crearBanner(): Banner {
  const host = document.createElement("div");
  host.className = "tero-banner";

  const raiz = nodo("div", "tero");

  // Shadow root cerrado; si el navegador no lo soporta (o jsdom viejo en los
  // tests), el banner degrada a un nodo comun antes que desaparecer.
  try {
    const sombra = host.attachShadow({ mode: "closed" });
    const estilos = document.createElement("style");
    estilos.textContent = ESTILOS;
    sombra.appendChild(estilos);
    sombra.appendChild(raiz);
  } catch {
    host.appendChild(raiz);
  }

  /** Vacia el banner y lo rearma con la cabecera de marca. Devuelve el cuerpo,
   * que es donde escribe cada estado: la barra de Monte es igual en todos y no
   * tiene por que rearmarla cada uno. */
  function armar(estado: string, ojo: "hueco" | "grito" = "hueco"): HTMLElement {
    raiz.textContent = "";
    raiz.dataset.estado = estado;
    raiz.appendChild(barraDeMarca(ojo));
    const cuerpo = nodo("div", "cuerpo");
    raiz.appendChild(cuerpo);
    return cuerpo;
  }

  return {
    host,
    raiz,

    mostrarConsentimiento(alAceptar: () => void): void {
      const cuerpo = armar("consentimiento");
      cuerpo.appendChild(nodo("p", "privacidad", TEXTO_DE_PRIVACIDAD));
      const acciones = nodo("div", "acciones");
      // La accion principal es la pildora solida de Monte: en una superficie de
      // hueso y tinta, el unico bloque lleno es lo que se espera que ocurra.
      const boton = nodo("button", "activar primario", "Activar el análisis");
      boton.addEventListener("click", () => {
        try {
          alAceptar();
        } catch (error) {
          console.warn("[tero] fallo la activacion del analisis", error);
        }
      });
      acciones.appendChild(boton);
      cuerpo.appendChild(acciones);
    },

    mostrarCargando(): void {
      const cuerpo = armar("cargando");
      cuerpo.appendChild(nodo("p", "explicacion", "Tero está analizando este mensaje…"));
    },

    mostrarVeredicto(respuesta: AnalyzeResponse, responder?: Responder): void {
      const { verdict } = respuesta;
      const estilo = estiloDeNivel(verdict.level);

      // El ojo del isotipo se pinta de Rojo Tero solo en el nivel critico: es el
      // grito de la marca y pierde fuerza apenas se usa para otra cosa.
      const cuerpo = armar("veredicto", verdict.level === "critico" ? "grito" : "hueco");

      // El fondo del banner se queda en hueso -es el papel de la marca- y el
      // color del nivel entra por el borde y por la pildora. Tenir la tarjeta
      // entera de velo convertiria cada correo limpio en un cartel verde.
      raiz.style.background = "";
      raiz.style.borderColor = estilo.borde;

      const fila = nodo("div", "cabecera");
      // El color nunca viaja solo: la pildora lleva siempre la etiqueta escrita.
      const pildora = nodo("span", "pildora");
      pildora.style.backgroundColor = estilo.velo;
      pildora.style.borderColor = estilo.borde;
      const punto = nodo("span", "punto");
      punto.style.backgroundColor = estilo.vivo;
      pildora.appendChild(punto);
      const etiqueta = nodo("span", "etiqueta", estilo.etiqueta);
      etiqueta.style.color = estilo.texto;
      pildora.appendChild(etiqueta);
      fila.appendChild(pildora);
      fila.appendChild(nodo("span", "riesgo", `${Math.round(verdict.risk)}/100`));
      fila.appendChild(nodo("span", "consigna", estilo.consigna));
      cuerpo.appendChild(fila);

      if (verdict.explanation) {
        cuerpo.appendChild(nodo("p", "explicacion", verdict.explanation));
      }

      if (verdict.recommended_actions.length > 0) {
        const acciones = nodo("details", "acciones-sugeridas");
        acciones.appendChild(nodo("summary", "", "Qué hacer"));
        const lista = nodo("ul", "");
        for (const accion of verdict.recommended_actions) {
          lista.appendChild(nodo("li", "", accion));
        }
        acciones.appendChild(lista);
        cuerpo.appendChild(acciones);
      }

      const detalle = nodo("details", "detalle");
      detalle.appendChild(nodo("summary", "", "Detalle del análisis"));

      const capas = nodo("ul", "capas");
      for (const capa of verdict.layers) {
        capas.appendChild(filaDeCapa(capa));
      }
      detalle.appendChild(capas);

      if (verdict.boosts.length > 0) {
        const boosts = nodo("ul", "boosts");
        for (const boost of verdict.boosts) {
          boosts.appendChild(nodo("li", "", `+${boost.amount} ${boost.evidence}`));
        }
        detalle.appendChild(boosts);
      }

      detalle.appendChild(
        nodo(
          "p",
          "meta",
          `Análisis semántico: ${nombreDeRespaldo(verdict.semantic_backend)} · ` +
            `${Math.round(verdict.total_latency_ms)} ms`,
        ),
      );

      const totalPii = Object.values(respuesta.pii_counts).reduce(
        (suma, cantidad) => suma + cantidad,
        0,
      );
      detalle.appendChild(
        nodo(
          "p",
          "pii",
          // "Tapamos" y no "se anonimizaron", y "antes de analizarlo" y no
          // "antes de la inferencia": es el mismo verbo y el mismo momento que
          // usan el panel ("Datos personales que tapamos antes de analizar"),
          // Analizar y Privacidad. La promesa de privacidad es la unica frase
          // del producto que no puede estar dicha de dos maneras.
          `Tapamos ${totalPii} datos personales antes de analizarlo.`,
        ),
      );

      cuerpo.appendChild(detalle);
      cuerpo.appendChild(seccionDeRespuesta(responder));
      cuerpo.appendChild(
        nodo("p", "pie", respuesta.origen === "bandeja" ? PIE_BANDEJA : PIE_EFIMERO),
      );
    },

    mostrarError(error: ErrorDeAnalisis, acciones: AccionesDeError = {}): void {
      const cuerpo = armar("error");
      // El estado de error vuelve al papel y la tinta de la marca: sin fondos ni
      // textos de la escala de riesgo (ver el comentario sobre ESTILOS).
      raiz.style.background = "";
      raiz.style.borderColor = "";

      const fila = nodo("div", "cabecera");
      const mensajes: Record<string, string> = {
        // Los tres mensajes propios iban sin acentos -"La sesion con Tero
        // expiro"- en un producto que le ensenia al usuario a desconfiar de
        // un correo mal escrito.
        SIN_TOKEN:
          "Tero necesita que configures la conexión con tu servidor de análisis.",
        NO_AUTORIZADO: "La sesión con Tero expiró.",
        RED: "No se pudo consultar a Tero.",
        TIMEOUT: "No se pudo consultar a Tero.",
        HTTP: "El servidor de Tero respondió con un error.",
      };
      fila.appendChild(
        nodo("span", "explicacion", mensajes[error.codigo] ?? mensajes.HTTP),
      );
      cuerpo.appendChild(fila);

      const quiereOpciones = error.codigo === "SIN_TOKEN" || error.codigo === "NO_AUTORIZADO";
      const botonera = nodo("div", "acciones");
      if (quiereOpciones && acciones.abrirOpciones) {
        const boton = nodo("button", "opciones primario", "Abrir opciones");
        boton.addEventListener("click", () => acciones.abrirOpciones?.());
        botonera.appendChild(boton);
      }
      if (!quiereOpciones && acciones.reintentar) {
        const boton = nodo("button", "reintentar primario", "Reintentar");
        boton.addEventListener("click", () => acciones.reintentar?.());
        botonera.appendChild(boton);
      }
      if (botonera.childElementCount > 0) cuerpo.appendChild(botonera);
    },

    quitar(): void {
      try {
        host.remove();
      } catch (error) {
        console.warn("[tero] no se pudo quitar el banner", error);
      }
    },
  };
}

/** Crea el banner y lo inserta donde la plataforma indique (antes del cuerpo
 * del mensaje). Null si la tarjeta no tiene cuerpo donde anclarlo. */
export function montarBanner(tarjeta: Element, plataforma: Plataforma = GMAIL): Banner | null {
  try {
    const punto = plataforma.puntoDelBanner(tarjeta);
    if (!punto) return null;
    const banner = crearBanner();
    punto.padre.insertBefore(banner.host, punto.antesDe);
    return banner;
  } catch (error) {
    console.warn("[tero] no se pudo montar el banner", error);
    return null;
  }
}
