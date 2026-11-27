"use strict";
(() => {
  // src/comun/mensajes.ts
  var ANALIZAR = "tero:analizar";
  var ANALIZAR_LOTE = "tero:analizar-lote";
  var ABRIR_OPCIONES = "tero:abrir-opciones";
  var REPORTAR = "tero:reportar";

  // src/comun/tipos.ts
  var CONFIGURACION_POR_DEFECTO = {
    apiBase: "http://localhost:8000",
    token: "",
    casilla: "",
    // Activado por defecto: el valor de la extension es avisar ANTES de abrir el
    // correo, y una funcion apagada de fabrica no avisa a nadie.
    marcarLista: true
  };

  // src/observador.ts
  var ATRIBUTO_DE_ESTADO = "data-tero-estado";
  var ATRIBUTO_DE_FILA = "data-tero-fila";
  var RETRASO_MS = 300;
  var REINTENTO_SIN_MAIN_MS = 1e3;
  var TAMANO_DE_LOTE = 50;
  var MARGEN_VISIBLE_PX = 300;
  function vigilarMain(vigilancia) {
    const { documento } = vigilancia;
    let temporizador = null;
    let regionObservada = null;
    let detenido = false;
    const observador = new MutationObserver(() => programar());
    function barrer() {
      try {
        const principal2 = vigilancia.plataforma.regionPrincipal(documento);
        if (!principal2) {
          if (!detenido) setTimeout(() => programar(), REINTENTO_SIN_MAIN_MS);
          return;
        }
        if (principal2 !== regionObservada) {
          observador.disconnect();
          observador.observe(principal2, { childList: true, subtree: true });
          regionObservada = principal2;
        }
        vigilancia.alBarrer(principal2);
      } catch (error) {
        console.warn("[tero] fallo el barrido del DOM de la casilla", error);
      }
    }
    function programar() {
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
  function iniciarObservador(opciones) {
    return vigilarMain({
      documento: opciones.raiz ?? document,
      plataforma: opciones.plataforma,
      eventos: [{ nombre: "hashchange" }],
      alBarrer(principal2) {
        const nuevas = opciones.plataforma.tarjetas(principal2).filter((tarjeta) => !tarjeta.hasAttribute(ATRIBUTO_DE_ESTADO));
        nuevas.forEach((tarjeta) => {
          try {
            opciones.alEncontrarTarjeta(tarjeta);
          } catch (error) {
            console.warn("[tero] fallo el procesamiento de una tarjeta", error);
          }
        });
      }
    });
  }
  function esFilaVisible(fila, ventana) {
    try {
      const medir = fila.getBoundingClientRect;
      if (typeof medir !== "function") return true;
      const rect = medir.call(fila);
      if (!rect || rect.width === 0 && rect.height === 0) return true;
      const alto = ventana?.innerHeight ?? 0;
      if (!alto) return true;
      return rect.bottom > -MARGEN_VISIBLE_PX && rect.top < alto + MARGEN_VISIBLE_PX;
    } catch {
      return true;
    }
  }
  function iniciarObservadorDeLista(opciones) {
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
      }
    });
  }
  function crearCola(concurrencia = 2) {
    const pendientes = [];
    let activas = 0;
    function drenar() {
      while (activas < concurrencia && pendientes.length > 0) {
        const tarea = pendientes.shift();
        activas += 1;
        tarea().catch((error) => console.warn("[tero] fallo una tarea de la cola", error)).finally(() => {
          activas -= 1;
          drenar();
        });
      }
    }
    return {
      encolar(tarea) {
        pendientes.push(tarea);
        drenar();
      }
    };
  }

  // src/comun/dom.ts
  var REGEX_DE_CORREO = /[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+\.[\p{L}]{2,24}/u;
  function esElemento(nodo2) {
    return !!nodo2 && typeof nodo2.querySelector === "function";
  }
  function textoVisible(nodo2) {
    const conInnerText = nodo2;
    const texto = typeof conInnerText.innerText === "string" ? conInnerText.innerText : nodo2.textContent;
    return (texto ?? "").trim();
  }
  function huella(texto) {
    let acumulado = 2166136261;
    for (let i = 0; i < texto.length; i += 1) {
      acumulado ^= texto.charCodeAt(i);
      acumulado = Math.imul(acumulado, 16777619);
    }
    return (acumulado >>> 0).toString(16).padStart(8, "0");
  }
  function primeraDireccion(candidatos) {
    for (const candidato of candidatos) {
      if (!candidato) continue;
      const coincidencia = candidato.match(REGEX_DE_CORREO);
      if (coincidencia) return coincidencia[0];
    }
    return null;
  }

  // src/gmail/parser.ts
  var LIMITE_DE_CUERPO = 2e4;
  var LIMITE_DE_FRAGMENTO = 500;
  function extraerTarjetas(raiz) {
    try {
      if (!raiz || typeof raiz.querySelectorAll !== "function") return [];
      return Array.from(raiz.querySelectorAll("div[data-message-id]"));
    } catch (error) {
      console.warn("[tero] no se pudieron listar las tarjetas del hilo", error);
      return [];
    }
  }
  function claveDeTarjeta(tarjeta) {
    try {
      if (!esElemento(tarjeta)) return null;
      const clave = tarjeta.getAttribute("data-legacy-message-id") || tarjeta.getAttribute("data-message-id");
      return clave || null;
    } catch (error) {
      console.warn("[tero] no se pudo leer la clave de la tarjeta", error);
      return null;
    }
  }
  function extraerRemitente(tarjeta) {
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
  function extraerAsunto(raiz) {
    try {
      if (!raiz || typeof raiz.querySelector !== "function") return null;
      const principal2 = raiz.querySelector('div[role="main"]');
      if (!principal2) return null;
      const encabezado = principal2.querySelector("h2.hP") ?? principal2.querySelector("h2");
      if (!encabezado) return null;
      return textoVisible(encabezado);
    } catch (error) {
      console.warn("[tero] no se pudo extraer el asunto", error);
      return null;
    }
  }
  function extraerCuerpo(tarjeta) {
    try {
      if (!esElemento(tarjeta)) return null;
      const cuerpo = tarjeta.querySelector("div.a3s");
      if (!cuerpo) return null;
      const copia = cuerpo.cloneNode(true);
      copia.querySelectorAll("div.gmail_quote, blockquote").forEach((nodo2) => nodo2.remove());
      return textoVisible(copia).slice(0, LIMITE_DE_CUERPO);
    } catch (error) {
      console.warn("[tero] no se pudo extraer el cuerpo", error);
      return null;
    }
  }
  function extraerCasillaPropia(raiz) {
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
  function extraerDatosDeTarjeta(tarjeta, raiz) {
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
        cuerpo
      };
    } catch (error) {
      console.warn("[tero] no se pudieron extraer los datos de la tarjeta", error);
      return null;
    }
  }
  var SELECTORES_DE_FILA = [
    "tr.zA",
    'tr[role="row"]',
    "tr[data-legacy-message-id], tr[data-thread-id]"
  ];
  var SELECTORES_DE_ID_DE_FILA = [
    "[data-legacy-last-message-id]",
    "[data-legacy-message-id]",
    "[data-legacy-thread-id]",
    "[data-thread-id]"
  ];
  var SELECTORES_DE_REMITENTE = [
    "span[email]",
    "span[data-hovercard-id]",
    "span.yP",
    "span.zF"
  ];
  var SELECTORES_DE_HORA = ["td.xW span[title]", "span.xW span[title]", "td.xW", "span.xW"];
  function extraerFilas(raiz) {
    try {
      if (!raiz || typeof raiz.querySelector !== "function") return [];
      const principal2 = raiz.querySelector('div[role="main"]');
      if (!principal2) return [];
      for (const selector of SELECTORES_DE_FILA) {
        const filas = Array.from(principal2.querySelectorAll(selector));
        if (filas.length > 0) return filas;
      }
      return [];
    } catch (error) {
      console.warn("[tero] no se pudieron listar las filas de la lista", error);
      return [];
    }
  }
  function extraerHoraDeFila(fila) {
    try {
      if (!esElemento(fila)) return null;
      for (const selector of SELECTORES_DE_HORA) {
        const nodo2 = fila.querySelector(selector);
        if (!nodo2) continue;
        const titulo = (nodo2.getAttribute("title") ?? "").trim();
        if (titulo) return titulo;
        const texto = textoVisible(nodo2);
        if (texto) return texto;
      }
      return null;
    } catch (error) {
      console.warn("[tero] no se pudo leer la hora de la fila", error);
      return null;
    }
  }
  function claveDeFila(fila) {
    try {
      if (!esElemento(fila)) return null;
      const directa = fila.getAttribute("data-legacy-message-id") || fila.getAttribute("data-thread-id");
      if (directa) return directa;
      for (const selector of SELECTORES_DE_ID_DE_FILA) {
        const nodo2 = fila.querySelector(selector);
        if (!nodo2) continue;
        const atributo = selector.slice(1, -1);
        const valor = (nodo2.getAttribute(atributo) ?? "").trim();
        if (valor) return valor;
      }
      const partes = [
        extraerRemitenteDeFila(fila) ?? "",
        extraerAsuntoDeFila(fila) ?? "",
        extraerHoraDeFila(fila) ?? ""
      ];
      if (partes.every((parte) => parte === "")) return null;
      return `fila:${huella(partes.join("|"))}`;
    } catch (error) {
      console.warn("[tero] no se pudo derivar la clave de la fila", error);
      return null;
    }
  }
  function extraerRemitenteDeFila(fila) {
    try {
      if (!esElemento(fila)) return null;
      for (const selector of SELECTORES_DE_REMITENTE) {
        const span = fila.querySelector(selector);
        if (!span) continue;
        const direccion = primeraDireccion([
          span.getAttribute("email"),
          span.getAttribute("data-hovercard-id"),
          span.getAttribute("title"),
          span.parentElement?.getAttribute("title")
        ]);
        const nombre = (span.getAttribute("name") ?? textoVisible(span)).trim();
        if (direccion && nombre && nombre !== direccion) return `${nombre} <${direccion}>`;
        if (direccion) return direccion;
        if (nombre) return nombre;
      }
      const contenedor = fila.querySelector("td.yX[title], div.yW[title], td.yX span[title]");
      const titulo = (contenedor?.getAttribute("title") ?? "").trim();
      return titulo || null;
    } catch (error) {
      console.warn("[tero] no se pudo extraer el remitente de la fila", error);
      return null;
    }
  }
  function celdaDelAsunto(fila) {
    const fragmento = fila.querySelector("span.y2");
    const cercana = fragmento?.closest("td");
    if (cercana) return cercana;
    const conocida = fila.querySelector("div.y6, td.a4W, td.xT");
    if (conocida) return conocida;
    let mejor = null;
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
  function extraerAsuntoDeFila(fila) {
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
      const completo = textoVisible(celda);
      const soloAsunto = fragmento ? completo.replace(textoVisible(fragmento), "").trim() : completo;
      return soloAsunto || null;
    } catch (error) {
      console.warn("[tero] no se pudo extraer el asunto de la fila", error);
      return null;
    }
  }
  function extraerFragmentoDeFila(fila) {
    try {
      if (!esElemento(fila)) return null;
      const nodo2 = fila.querySelector("span.y2");
      if (!nodo2) return null;
      const texto = textoVisible(nodo2).replace(/^\s*[-–—]\s*/, "");
      return texto ? texto.slice(0, LIMITE_DE_FRAGMENTO) : null;
    } catch (error) {
      console.warn("[tero] no se pudo extraer el fragmento de la fila", error);
      return null;
    }
  }
  function extraerDatosDeFila(fila) {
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
        fragmento: fragmento ?? ""
      };
    } catch (error) {
      console.warn("[tero] no se pudieron extraer los datos de la fila", error);
      return null;
    }
  }

  // src/gmail/plataforma.ts
  function puntoDeLaMarca(fila) {
    const asunto = fila.querySelector("span.bog");
    if (asunto?.parentElement) return { padre: asunto.parentElement, antesDe: asunto };
    const celda = fila.querySelector("td.xY, td.xT");
    if (celda) return { padre: celda, antesDe: celda.firstChild };
    const celdas = Array.from(fila.querySelectorAll("td"));
    if (celdas.length > 1) return { padre: celdas[celdas.length - 1], antesDe: null };
    return null;
  }
  var GMAIL = {
    nombre: "gmail",
    regionPrincipal: (documento) => documento.querySelector('div[role="main"]'),
    tarjetas: (region) => extraerTarjetas(region),
    // Sin cuerpo no es un mensaje expandido: los colapsados de un hilo tambien
    // llevan data-message-id.
    tieneCuerpo: (tarjeta) => !!tarjeta.querySelector("div.a3s"),
    extraerDatosDeTarjeta,
    extraerFilas,
    extraerDatosDeFila,
    extraerCasillaPropia,
    puntoDelBanner(tarjeta) {
      const cuerpo = tarjeta.querySelector("div.a3s");
      if (!cuerpo?.parentElement) return null;
      return { padre: cuerpo.parentElement, antesDe: cuerpo };
    },
    puntoDeLaMarca
  };

  // src/outlook/parser.ts
  var SELECTORES_DE_REGION = [
    "#MainModule",
    '[data-app-section="MainModule"]',
    "#app",
    'div[role="main"]'
  ];
  function extraerRegionPrincipal(documento) {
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
  var SELECTORES_DE_CUERPO = [
    'div[id^="UniqueMessageBody"]',
    'div[aria-label="Message body"]',
    'div[aria-label="Cuerpo del mensaje"]'
  ];
  var SELECTORES_DE_INICIO_DE_CITA = '[id$="divRplyFwdMsg"], [id*="appendonsend"]';
  var SELECTORES_DE_CITA = "blockquote, div.gmail_quote";
  var PROFUNDIDAD_MAXIMA = 15;
  function cuerposDe(raiz) {
    for (const selector of SELECTORES_DE_CUERPO) {
      const cuerpos = Array.from(raiz.querySelectorAll(selector));
      if (cuerpos.length > 0) return cuerpos;
    }
    return [];
  }
  function extraerNodoDelCuerpo(tarjeta) {
    try {
      if (!esElemento(tarjeta)) return null;
      return cuerposDe(tarjeta)[0] ?? null;
    } catch (error) {
      console.warn("[tero] no se pudo ubicar el cuerpo del mensaje de Outlook", error);
      return null;
    }
  }
  function armarRemitente(nombre, direccion) {
    const limpio = nombre.replace(/<[^>]*>/g, "").replace(/^\s*(De|From)\s*:\s*/i, "").trim();
    return limpio && !limpio.includes("@") && limpio !== direccion ? `${limpio} <${direccion}>` : direccion;
  }
  function remitenteDeNodo(nodo2) {
    const titulo = nodo2.getAttribute("title") ?? "";
    const etiqueta = nodo2.getAttribute("aria-label") ?? "";
    const direccion = primeraDireccion([titulo, etiqueta]);
    if (!direccion) return null;
    const nombre = titulo.includes("@") ? textoVisible(nodo2) : etiqueta.split("<")[0];
    return armarRemitente(nombre, direccion);
  }
  var REGEX_NOMBRE_Y_DIRECCION = new RegExp(
    `([^<>\\n]{1,80})<\\s*(${REGEX_DE_CORREO.source})\\s*>`,
    "u"
  );
  function extraerRemitenteDeTarjeta(tarjeta, cuerpo) {
    try {
      if (!esElemento(tarjeta)) return null;
      const delCuerpo = cuerpo ?? extraerNodoDelCuerpo(tarjeta);
      const fuera = (nodo2) => !delCuerpo || !delCuerpo.contains(nodo2);
      for (const selector of ['span[title*="@"]', '[title*="@"]', '[aria-label*="@"]']) {
        for (const nodo2 of Array.from(tarjeta.querySelectorAll(selector))) {
          if (!fuera(nodo2)) continue;
          const remitente = remitenteDeNodo(nodo2);
          if (remitente) return remitente;
        }
      }
      const copia = tarjeta.cloneNode(true);
      cuerposDe(copia).forEach((nodo2) => nodo2.remove());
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
  function tarjetaDeCuerpo(cuerpo) {
    try {
      if (!esElemento(cuerpo)) return null;
      let nodo2 = cuerpo.parentElement;
      for (let nivel = 0; nodo2 && nivel < PROFUNDIDAD_MAXIMA; nivel += 1) {
        if (cuerposDe(nodo2).length > 1) return null;
        if (extraerRemitenteDeTarjeta(nodo2, cuerpo)) return nodo2;
        nodo2 = nodo2.parentElement;
      }
      return null;
    } catch (error) {
      console.warn("[tero] no se pudo ubicar la tarjeta del mensaje en Outlook", error);
      return null;
    }
  }
  function extraerTarjetas2(raiz) {
    try {
      if (!raiz || typeof raiz.querySelectorAll !== "function") return [];
      const tarjetas = [];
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
  var SELECTORES_DE_ASUNTO = [
    '[data-app-section="ConversationContainer"] [role="heading"]',
    'div[role="main"] [role="heading"][aria-level="2"]',
    'div[role="main"] h1',
    'div[role="main"] h2',
    'div[role="main"] [role="heading"]'
  ];
  function extraerAsunto2(raiz, tarjeta) {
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
  function cortarDesde(nodo2, raiz) {
    let actual = nodo2;
    while (actual && actual !== raiz) {
      let hermano = actual.nextSibling;
      while (hermano) {
        const siguiente = hermano.nextSibling;
        hermano.parentNode?.removeChild(hermano);
        hermano = siguiente;
      }
      actual = actual.parentElement;
    }
    nodo2.remove();
  }
  function extraerCuerpo2(tarjeta) {
    try {
      const cuerpo = extraerNodoDelCuerpo(tarjeta);
      if (!cuerpo) return null;
      const copia = cuerpo.cloneNode(true);
      const inicio = copia.querySelector(SELECTORES_DE_INICIO_DE_CITA);
      if (inicio) cortarDesde(inicio, copia);
      copia.querySelectorAll(SELECTORES_DE_CITA).forEach((nodo2) => nodo2.remove());
      return textoVisible(copia).slice(0, LIMITE_DE_CUERPO);
    } catch (error) {
      console.warn("[tero] no se pudo extraer el cuerpo en Outlook", error);
      return null;
    }
  }
  function horaDeTarjeta(tarjeta, cuerpo) {
    for (const selector of ['[data-testid="SentReceivedSavedTime"]', "time[datetime]"]) {
      const nodo2 = tarjeta.querySelector(selector);
      if (nodo2 && (!cuerpo || !cuerpo.contains(nodo2))) {
        return (nodo2.getAttribute("datetime") ?? textoVisible(nodo2)).trim();
      }
    }
    return "";
  }
  function claveDeTarjeta2(tarjeta, raiz) {
    try {
      if (!esElemento(tarjeta)) return null;
      const cuerpo = extraerNodoDelCuerpo(tarjeta);
      const remitente = extraerRemitenteDeTarjeta(tarjeta, cuerpo);
      if (!remitente) return null;
      const partes = [
        remitente,
        extraerAsunto2(raiz, tarjeta) ?? "",
        horaDeTarjeta(tarjeta, cuerpo),
        (extraerCuerpo2(tarjeta) ?? "").slice(0, 200)
      ];
      return `owa:${huella(partes.join("|"))}`;
    } catch (error) {
      console.warn("[tero] no se pudo derivar la clave del mensaje en Outlook", error);
      return null;
    }
  }
  function extraerDatosDeTarjeta2(tarjeta, raiz) {
    try {
      const cuerpo = extraerCuerpo2(tarjeta);
      const remitente = extraerRemitenteDeTarjeta(tarjeta);
      const clave = claveDeTarjeta2(tarjeta, raiz);
      if (!clave || !remitente || cuerpo === null) return null;
      return { clave, remitente, asunto: extraerAsunto2(raiz, tarjeta) ?? "", cuerpo };
    } catch (error) {
      console.warn("[tero] no se pudieron extraer los datos del mensaje en Outlook", error);
      return null;
    }
  }
  var SELECTORES_DE_CASILLA = [
    "#mectrl_currentAccount_secondary",
    "#O365_MainLink_Me",
    '#O365_HeaderRightRegion [aria-label*="@"]',
    '[role="banner"] [aria-label*="@"]',
    '[role="tree"] [title*="@"]'
  ];
  function extraerCasillaPropia2(raiz) {
    try {
      if (!raiz || typeof raiz.querySelector !== "function") return null;
      for (const selector of SELECTORES_DE_CASILLA) {
        const nodo2 = raiz.querySelector(selector);
        if (!nodo2) continue;
        const direccion = primeraDireccion([
          textoVisible(nodo2),
          nodo2.getAttribute("aria-label"),
          nodo2.getAttribute("title")
        ]);
        if (direccion) return direccion.toLowerCase();
      }
      return null;
    } catch (error) {
      console.warn("[tero] no se pudo detectar la casilla propia en Outlook", error);
      return null;
    }
  }
  var SELECTORES_DE_FILA2 = [
    'div[role="listbox"] [role="option"]',
    '[data-app-section="MessageList"] [role="option"]',
    'div[role="listbox"] div[data-convid]',
    '[data-app-section="MessageList"] div[data-convid]'
  ];
  var SELECTORES_DE_REMITENTE_DE_FILA = ['span[title*="@"]', '[title*="@"]', '[aria-label*="@"]'];
  var REGEX_DE_FECHA = /\b\d{1,2}:\d{2}\b|\b\d{1,2}\/\d{1,2}(\/\d{2,4})?\b|\b\d{4}-\d{2}-\d{2}\b/;
  function extraerFilas2(raiz) {
    try {
      if (!raiz || typeof raiz.querySelectorAll !== "function") return [];
      for (const selector of SELECTORES_DE_FILA2) {
        const filas = Array.from(raiz.querySelectorAll(selector));
        if (filas.length > 0) return filas;
      }
      return [];
    } catch (error) {
      console.warn("[tero] no se pudieron listar las filas de la lista de Outlook", error);
      return [];
    }
  }
  function nodoDelRemitente(fila) {
    for (const selector of SELECTORES_DE_REMITENTE_DE_FILA) {
      for (const nodo2 of Array.from(fila.querySelectorAll(selector))) {
        if (remitenteDeNodo(nodo2)) return nodo2;
      }
    }
    return null;
  }
  function extraerRemitenteDeFila2(fila) {
    try {
      if (!esElemento(fila)) return null;
      const nodo2 = nodoDelRemitente(fila);
      return nodo2 ? remitenteDeNodo(nodo2) : null;
    } catch (error) {
      console.warn("[tero] no se pudo extraer el remitente de la fila de Outlook", error);
      return null;
    }
  }
  function nodoDeLaHora(fila) {
    const conDatetime = fila.querySelector("time[datetime]");
    if (conDatetime) return conDatetime;
    for (const nodo2 of Array.from(fila.querySelectorAll("[title]"))) {
      const titulo = nodo2.getAttribute("title") ?? "";
      if (!titulo.includes("@") && REGEX_DE_FECHA.test(titulo)) return nodo2;
    }
    for (const nodo2 of Array.from(fila.querySelectorAll("span, div"))) {
      if (nodo2.children.length > 0) continue;
      const texto = textoVisible(nodo2);
      if (texto.length <= 24 && REGEX_DE_FECHA.test(texto)) return nodo2;
    }
    return null;
  }
  function extraerHoraDeFila2(fila) {
    try {
      if (!esElemento(fila)) return null;
      const nodo2 = nodoDeLaHora(fila);
      if (!nodo2) return null;
      const valor = nodo2.getAttribute("datetime") || nodo2.getAttribute("title") || textoVisible(nodo2);
      return valor.trim() || null;
    } catch (error) {
      console.warn("[tero] no se pudo leer la hora de la fila de Outlook", error);
      return null;
    }
  }
  function lineasDeFila(fila) {
    const remitente = nodoDelRemitente(fila);
    const hora = nodoDeLaHora(fila);
    return Array.from(fila.querySelectorAll("span, div")).filter((nodo2) => {
      if (nodo2.children.length > 0) return false;
      if (remitente && (remitente === nodo2 || remitente.contains(nodo2))) return false;
      if (hora && (hora === nodo2 || hora.contains(nodo2))) return false;
      if (nodo2.closest('button, [role="button"], [aria-hidden="true"]')) return false;
      const texto = textoVisible(nodo2);
      return texto.length > 2 && !(texto.length <= 24 && REGEX_DE_FECHA.test(texto));
    });
  }
  function nodoDelAsunto(fila) {
    const lineas = lineasDeFila(fila);
    const conTitulo = lineas.find(
      (nodo2) => (nodo2.getAttribute("title") ?? "").trim() === textoVisible(nodo2)
    );
    return conTitulo ?? lineas[0] ?? null;
  }
  function extraerAsuntoDeFila2(fila) {
    try {
      if (!esElemento(fila)) return null;
      const nodo2 = nodoDelAsunto(fila);
      return nodo2 ? textoVisible(nodo2) || null : null;
    } catch (error) {
      console.warn("[tero] no se pudo extraer el asunto de la fila de Outlook", error);
      return null;
    }
  }
  function extraerFragmentoDeFila2(fila) {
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
  function claveDeFila2(fila) {
    try {
      if (!esElemento(fila)) return null;
      const hora = extraerHoraDeFila2(fila) ?? "";
      const conId = fila.matches("[data-convid], [data-item-id]") ? fila : fila.querySelector("[data-convid], [data-item-id]");
      const directa = conId?.getAttribute("data-convid") || conId?.getAttribute("data-item-id");
      if (directa) return `${directa}:${huella(`${hora}|${extraerFragmentoDeFila2(fila) ?? ""}`)}`;
      const partes = [extraerRemitenteDeFila2(fila) ?? "", extraerAsuntoDeFila2(fila) ?? "", hora];
      if (partes.every((parte) => parte === "")) return null;
      return `owa-fila:${huella(partes.join("|"))}`;
    } catch (error) {
      console.warn("[tero] no se pudo derivar la clave de la fila de Outlook", error);
      return null;
    }
  }
  function extraerDatosDeFila2(fila) {
    try {
      const clave = claveDeFila2(fila);
      if (!clave) return null;
      const remitente = extraerRemitenteDeFila2(fila);
      if (!remitente) return null;
      const asunto = extraerAsuntoDeFila2(fila);
      const fragmento = extraerFragmentoDeFila2(fila);
      if (!asunto && !fragmento) return null;
      return { clave, remitente, asunto: asunto ?? "", fragmento: fragmento ?? "" };
    } catch (error) {
      console.warn("[tero] no se pudieron extraer los datos de la fila de Outlook", error);
      return null;
    }
  }
  function extraerNodoDelAsuntoDeFila(fila) {
    try {
      return esElemento(fila) ? nodoDelAsunto(fila) : null;
    } catch (error) {
      console.warn("[tero] no se pudo ubicar el asunto de la fila de Outlook", error);
      return null;
    }
  }

  // src/outlook/plataforma.ts
  var OUTLOOK = {
    nombre: "outlook",
    regionPrincipal: extraerRegionPrincipal,
    tarjetas: (region) => extraerTarjetas2(region),
    tieneCuerpo: (tarjeta) => extraerNodoDelCuerpo(tarjeta) !== null,
    extraerDatosDeTarjeta: extraerDatosDeTarjeta2,
    extraerFilas: extraerFilas2,
    extraerDatosDeFila: extraerDatosDeFila2,
    extraerCasillaPropia: extraerCasillaPropia2,
    // El banner va arriba del cuerpo, debajo del encabezado del mensaje: igual
    // que en Gmail, lo primero que se lee del correo es la advertencia.
    puntoDelBanner(tarjeta) {
      const cuerpo = extraerNodoDelCuerpo(tarjeta);
      if (!cuerpo?.parentElement) return null;
      return { padre: cuerpo.parentElement, antesDe: cuerpo };
    },
    // Pegada al asunto. La fila de Outlook pone los controles (marcar, borrar,
    // fijar) al pasar el mouse sobre el extremo derecho: el asunto no se tapa.
    puntoDeLaMarca(fila) {
      const asunto = extraerNodoDelAsuntoDeFila(fila);
      if (!asunto?.parentElement) return null;
      return { padre: asunto.parentElement, antesDe: asunto };
    }
  };

  // src/plataforma.ts
  var HOSTS_DE_OUTLOOK = [
    "outlook.live.com",
    "outlook.office.com",
    "outlook.office365.com",
    "outlook.cloud.microsoft"
  ];
  function elegirPlataforma(host) {
    const normalizado = (host || "").toLowerCase();
    if (normalizado === "mail.google.com") return GMAIL;
    if (HOSTS_DE_OUTLOOK.includes(normalizado)) return OUTLOOK;
    return null;
  }

  // src/ui/fuentes.ts
  var FAMILIAS = [
    { nombre: "Tero Display", archivo: "fuentes/BricolageGrotesque-Variable.woff2" },
    { nombre: "Tero Texto", archivo: "fuentes/WorkSans-Variable.woff2" }
  ];
  var pedido = null;
  function asegurarFuentes() {
    if (pedido) return pedido;
    pedido = (async () => {
      try {
        if (typeof FontFace === "undefined" || !document.fonts) return;
        await Promise.all(
          FAMILIAS.map(async ({ nombre, archivo }) => {
            const url = chrome.runtime.getURL(archivo);
            const fuente = new FontFace(nombre, `url(${url}) format("woff2")`, {
              weight: "100 900",
              display: "swap"
            });
            await fuente.load();
            document.fonts.add(fuente);
          })
        );
      } catch (error) {
        console.warn("[tero] no se pudieron cargar las fuentes de marca", error);
      }
    })();
    return pedido;
  }

  // src/comun/privacidad.ts
  var TEXTO_DE_PRIVACIDAD = "Cuando abr\xEDs un correo, Tero manda el remitente, el asunto y el texto al servidor de tu empresa, s\xF3lo para calcular el riesgo. Si est\xE1 activado el marcado de la bandeja, tambi\xE9n manda el remitente, el asunto y el fragmento visible de los correos de la lista, sin abrirlos. El servidor no guarda ni el correo ni el resultado, y antes de que ning\xFAn modelo lea nada, los datos personales (nombres, CUIT, CBU, tel\xE9fonos) se reemplazan por etiquetas. Pod\xE9s apagar el marcado de la bandeja ac\xE1 abajo, y el an\xE1lisis entero quitando la extensi\xF3n o borrando la clave.";

  // src/ui/niveles.ts
  var NIVELES = {
    limpio: {
      etiqueta: "Limpio",
      descripcion: "Sin indicios de fraude",
      consigna: "Pod\xE9s tratarlo como un correo normal.",
      vivo: "#2f9e68",
      texto: "#1b6342",
      velo: "rgba(47, 158, 104, 0.12)",
      borde: "rgba(47, 158, 104, 0.34)"
    },
    sospechoso: {
      etiqueta: "Sospechoso",
      descripcion: "Algo fuera de lo habitual",
      consigna: "Leelo con atenci\xF3n antes de responder.",
      vivo: "#eb9e00",
      texto: "#8a5d05",
      velo: "rgba(235, 158, 0, 0.14)",
      borde: "rgba(235, 158, 0, 0.4)"
    },
    riesgoso: {
      etiqueta: "Riesgoso",
      descripcion: "Probablemente sea un fraude",
      consigna: "Llam\xE1 por tel\xE9fono para confirmar antes de hacer nada.",
      vivo: "#e2621f",
      texto: "#9e3c0a",
      velo: "rgba(226, 98, 31, 0.12)",
      borde: "rgba(226, 98, 31, 0.38)"
    },
    critico: {
      etiqueta: "Cr\xEDtico",
      descripcion: "Indicios graves de fraude",
      consigna: "No respondas ni hagas lo que pide.",
      // Rojo Tero: el ojo del isotipo y el grito. Solo aca.
      vivo: "#f34727",
      texto: "#b82f14",
      velo: "rgba(243, 71, 39, 0.12)",
      borde: "rgba(243, 71, 39, 0.38)"
    }
  };
  var MARCA = {
    /** El papel de la marca. Fondo de toda superficie de Tero. */
    hueso: "#f9f6ed",
    /** Tarjetas: sube apenas sobre el hueso, nunca a blanco puro. */
    panel: "#fffdf8",
    /** Pies de tarjeta y superficies hundidas. */
    panelAlto: "#f2ede1",
    /** Verde Monte: el color primario. Lo solido y afirmativo se dibuja aca. */
    monte: "#0a2616",
    monteAlto: "#15402a",
    /** Texto principal: casi negro, pero calido. */
    tinta: "#1a150e",
    tintaSuave: "#4e5a52",
    tintaTenue: "#646e63",
    /** Verde medio para foco, enlaces y seleccion. */
    acento: "#1f6b45",
    borde: "rgba(26, 21, 14, 0.14)",
    bordeSuave: "rgba(26, 21, 14, 0.08)",
    /** Sombra escasa y verdosa, nunca gris. */
    sombra: "0 1px 2px rgba(10, 38, 22, 0.18)"
  };
  var FUENTE_TEXTO = '"Tero Texto", "Work Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
  var FUENTE_DISPLAY = `"Tero Display", "Bricolage Grotesque", ${FUENTE_TEXTO}`;
  function estiloDeNivel(nivel) {
    return NIVELES[nivel ?? "limpio"] ?? NIVELES.limpio;
  }
  function colorPorPuntaje(puntaje) {
    if (puntaje >= 0.8) return NIVELES.critico.vivo;
    if (puntaje >= 0.6) return NIVELES.riesgoso.vivo;
    if (puntaje >= 0.35) return NIVELES.sospechoso.vivo;
    return NIVELES.limpio.vivo;
  }
  var TRAZADOS_DEL_ISOTIPO = [
    // Arranque del copete, sobre el lomo.
    "M72.0713 45.31C75.2467 27.5813 86.8446 12.7933 102.545 5.2983C103.182 4.99034 103.827 4.69837 104.476 4.42041L72.0713 45.31Z",
    // La cabeza. El subtrazado interior es el ojo: con evenodd queda calado.
    "M126.016 0C149.391 0 169.349 14.722 177.233 35.4603C179.553 41.5805 180.829 48.2196 180.829 55.1617C180.829 58.5212 180.529 61.8178 179.956 65.0123C175.34 90.7779 152.944 110.326 126.016 110.326C95.7436 110.326 71.2021 85.6286 71.2021 55.1617C71.2021 51.8001 71.4991 48.5065 72.071 45.31L104.476 4.42041C111.091 1.57379 118.37 0 126.016 0ZM133.084 19.7054C123.777 20.1853 116.372 27.9303 116.372 37.415C116.372 47.2077 124.263 55.1467 133.992 55.1467C143.723 55.1467 151.609 47.2077 151.609 37.415C151.609 27.9273 144.207 20.1823 134.897 19.7054L133.992 19.6824L133.084 19.7054Z",
    // El copete tendido hacia atras: el rasgo que distingue al tero.
    "M72.0714 45.31C75.2468 27.5814 86.8447 12.7933 102.545 5.29834L3.23518 51.3012C0.54568 52.5251 -1.38196 57.0804 1.25955 58.4083C12.0066 63.8186 26.3899 63.6006 37.5448 59.1022L72.0714 45.31Z",
    // El pico.
    "M177.233 35.4605C179.554 41.5807 180.83 48.2198 180.83 55.1619C180.83 58.5214 180.53 61.818 179.957 65.0126L223.081 41.4297C226.71 39.448 225.211 33.8967 221.083 34.0297L177.233 35.4605Z"
  ];
  function crearIsotipo(ancho, ojo = "hueco") {
    const NS2 = "http://www.w3.org/2000/svg";
    const svg2 = document.createElementNS(NS2, "svg");
    svg2.setAttribute("viewBox", "0 0 252 111");
    svg2.setAttribute("fill", "none");
    svg2.setAttribute("aria-hidden", "true");
    svg2.setAttribute("focusable", "false");
    svg2.setAttribute("width", String(ancho));
    svg2.style.setProperty("width", `${ancho}px`);
    svg2.style.setProperty("height", "auto");
    svg2.style.setProperty("flex", "none");
    svg2.style.setProperty("display", "block");
    for (const d of TRAZADOS_DEL_ISOTIPO) {
      const trazo2 = document.createElementNS(NS2, "path");
      trazo2.setAttribute("d", d);
      trazo2.setAttribute("fill-rule", "evenodd");
      trazo2.setAttribute("clip-rule", "evenodd");
      trazo2.setAttribute("fill", "currentColor");
      svg2.appendChild(trazo2);
    }
    if (ojo === "grito") {
      const pupila = document.createElementNS(NS2, "circle");
      pupila.setAttribute("cx", "133.99");
      pupila.setAttribute("cy", "37.42");
      pupila.setAttribute("r", "17.62");
      pupila.setAttribute("fill", NIVELES.critico.vivo);
      svg2.appendChild(pupila);
    }
    return svg2;
  }
  var NOMBRES_DE_CAPA = {
    1: "C\xF3mo escribe habitualmente",
    2: "Con qui\xE9n se escribe tu empresa",
    3: "Dominios que imitan a otro",
    4: "Horarios fuera de lo normal",
    5: "Qu\xE9 pide el mensaje"
  };
  var RESPALDOS = {
    beto: "BETO afinado",
    baseline: "TF-IDF + reg. logistica",
    lexicon: "lexico (sin modelo entrenado)"
  };
  function nombreDeRespaldo(backend) {
    return RESPALDOS[backend] ?? backend;
  }

  // src/ui/banner.ts
  var PIE_EFIMERO = "An\xE1lisis ef\xEDmero de Tero: este correo no se guard\xF3 en ning\xFAn lado.";
  var PIE_BANDEJA = "Veredicto de tu bandeja en Tero, calculado con el correo completo. La extensi\xF3n no guard\xF3 nada nuevo.";
  var ESTILOS = `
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
     -\xABANALISIS ANTIPHISHING\xBB- y era el ultimo que quedaba en todo el producto:
     el resto se saco cuando murio la utilidad \xAB.antetitulo\xBB del panel, pero el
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
  summary::before { content: "\u25B8 "; }
  details[open] > summary::before { content: "\u25BE "; }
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
     Los mismos tres botones que \xABTu respuesta\xBB en la pagina del mensaje del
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
  var DEMORA_DE_RESPUESTA_MS = 900;
  var CONFIRMACIONES = {
    reportar: "Reportado. Queda asentado con tu nombre y lo ven los administradores de tu empresa.",
    legitimo: "Marcado como leg\xEDtimo. Queda asentado con tu nombre, y Tero deja de avisarte por este remitente.",
    ignorar: "Listo, no lo contamos m\xE1s."
  };
  function nodo(etiqueta, clase, texto = "") {
    const elemento = document.createElement(etiqueta);
    if (clase) elemento.className = clase;
    if (texto) elemento.textContent = texto;
    return elemento;
  }
  function barraDeMarca(ojo = "hueco") {
    const barra = nodo("div", "barra-marca");
    barra.appendChild(crearIsotipo(26, ojo));
    barra.appendChild(nodo("span", "nombre-marca", "Tero"));
    barra.appendChild(nodo("span", "rotulo", "An\xE1lisis antiphishing"));
    return barra;
  }
  function filaDeCapa(capa) {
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
  var NS = "http://www.w3.org/2000/svg";
  function svg(clase, ancho) {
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
  function trazo(d) {
    const camino = document.createElementNS(NS, "path");
    camino.setAttribute("d", d);
    return camino;
  }
  function iconoAlerta() {
    const icono = svg("icono", 13);
    icono.appendChild(trazo("M10 3 L18 16.5 H2 Z"));
    icono.appendChild(trazo("M10 8.5 V11.5"));
    icono.appendChild(trazo("M10 14 V14.1"));
    return icono;
  }
  function tilde() {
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
  function seccionDeRespuesta(responder) {
    const seccion = nodo("div", "respuesta");
    seccion.appendChild(nodo("p", "titulo-respuesta", "Tu respuesta"));
    seccion.appendChild(
      nodo(
        "p",
        "ayuda",
        responder ? "Si Tero se equivoc\xF3, dec\xEDselo. Cambia c\xF3mo trata a este remitente." : "Este correo todav\xEDa no entr\xF3 a Tero. Cuando se sincronice tu casilla vas a poder responder desde ac\xE1."
      )
    );
    const botonera = nodo("div", "acciones");
    const aviso = nodo("p", "ayuda error-respuesta");
    const opciones = [
      ["reportar", "responder-reportar primario", "Reportar como fraude"],
      ["legitimo", "responder-legitimo", "Es leg\xEDtimo"],
      ["ignorar", "responder-ignorar sutil", "Ignorar"]
    ];
    const botones = opciones.map(([accion, clase, texto]) => {
      const boton = nodo("button", clase);
      const contenido = () => {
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
        boton.style.minWidth = `${boton.offsetWidth}px`;
        boton.classList.add("enviando");
        boton.textContent = "";
        boton.appendChild(nodo("span", "giro"));
        boton.appendChild(document.createTextNode("Enviando\u2026"));
        const inicio = Date.now();
        responder(accion).catch(() => "No se pudo registrar tu respuesta.").then((fallo) => {
          const resto = Math.max(0, DEMORA_DE_RESPUESTA_MS - (Date.now() - inicio));
          setTimeout(() => fallo ? revertir(fallo) : confirmar(accion), resto);
        });
        function revertir(fallo) {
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
    function confirmar(accion) {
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
  function crearBanner() {
    const host = document.createElement("div");
    host.className = "tero-banner";
    const raiz = nodo("div", "tero");
    try {
      const sombra = host.attachShadow({ mode: "closed" });
      const estilos = document.createElement("style");
      estilos.textContent = ESTILOS;
      sombra.appendChild(estilos);
      sombra.appendChild(raiz);
    } catch {
      host.appendChild(raiz);
    }
    function armar(estado, ojo = "hueco") {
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
      mostrarConsentimiento(alAceptar) {
        const cuerpo = armar("consentimiento");
        cuerpo.appendChild(nodo("p", "privacidad", TEXTO_DE_PRIVACIDAD));
        const acciones = nodo("div", "acciones");
        const boton = nodo("button", "activar primario", "Activar el an\xE1lisis");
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
      mostrarCargando() {
        const cuerpo = armar("cargando");
        cuerpo.appendChild(nodo("p", "explicacion", "Tero est\xE1 analizando este mensaje\u2026"));
      },
      mostrarVeredicto(respuesta, responder) {
        const { verdict } = respuesta;
        const estilo = estiloDeNivel(verdict.level);
        const cuerpo = armar("veredicto", verdict.level === "critico" ? "grito" : "hueco");
        raiz.style.background = "";
        raiz.style.borderColor = estilo.borde;
        const fila = nodo("div", "cabecera");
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
          acciones.appendChild(nodo("summary", "", "Qu\xE9 hacer"));
          const lista = nodo("ul", "");
          for (const accion of verdict.recommended_actions) {
            lista.appendChild(nodo("li", "", accion));
          }
          acciones.appendChild(lista);
          cuerpo.appendChild(acciones);
        }
        const detalle = nodo("details", "detalle");
        detalle.appendChild(nodo("summary", "", "Detalle del an\xE1lisis"));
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
            `An\xE1lisis sem\xE1ntico: ${nombreDeRespaldo(verdict.semantic_backend)} \xB7 ${Math.round(verdict.total_latency_ms)} ms`
          )
        );
        const totalPii = Object.values(respuesta.pii_counts).reduce(
          (suma, cantidad) => suma + cantidad,
          0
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
            `Tapamos ${totalPii} datos personales antes de analizarlo.`
          )
        );
        cuerpo.appendChild(detalle);
        cuerpo.appendChild(seccionDeRespuesta(responder));
        cuerpo.appendChild(
          nodo("p", "pie", respuesta.origen === "bandeja" ? PIE_BANDEJA : PIE_EFIMERO)
        );
      },
      mostrarError(error, acciones = {}) {
        const cuerpo = armar("error");
        raiz.style.background = "";
        raiz.style.borderColor = "";
        const fila = nodo("div", "cabecera");
        const mensajes = {
          // Los tres mensajes propios iban sin acentos -"La sesion con Tero
          // expiro"- en un producto que le ensenia al usuario a desconfiar de
          // un correo mal escrito.
          SIN_TOKEN: "Tero necesita que configures la conexi\xF3n con tu servidor de an\xE1lisis.",
          NO_AUTORIZADO: "La sesi\xF3n con Tero expir\xF3.",
          RED: "No se pudo consultar a Tero.",
          TIMEOUT: "No se pudo consultar a Tero.",
          HTTP: "El servidor de Tero respondi\xF3 con un error."
        };
        fila.appendChild(
          nodo("span", "explicacion", mensajes[error.codigo] ?? mensajes.HTTP)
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
      quitar() {
        try {
          host.remove();
        } catch (error) {
          console.warn("[tero] no se pudo quitar el banner", error);
        }
      }
    };
  }
  function montarBanner(tarjeta, plataforma2 = GMAIL) {
    try {
      const punto = plataforma2.puntoDelBanner(tarjeta);
      if (!punto) return null;
      const banner = crearBanner();
      punto.padre.insertBefore(banner.host, punto.antesDe);
      return banner;
    } catch (error) {
      console.warn("[tero] no se pudo montar el banner", error);
      return null;
    }
  }

  // src/ui/marca.ts
  var ESTILOS2 = `
  .marca {
    all: initial;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    vertical-align: middle;
    margin: 0 6px 0 0;
    font-family: ${FUENTE_DISPLAY};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: -0.02em;
    line-height: 1;
    /* La marca SI recibe el mouse -sin eso el title no aparece nunca- pero el
       click no se pierde: burbujea desde el host hasta el tr, que es donde Gmail
       tiene el manejador que abre el correo. Clickear la marca abre el mensaje,
       que es lo menos sorprendente que podia pasar. */
    user-select: none;
  }
  .punto {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex: none;
  }
  .punto.discreto { width: 6px; height: 6px; opacity: 0.45; }
  .riesgo { font-variant-numeric: tabular-nums; }
`;
  var ACLARACION_PRELIMINAR = "Lectura preliminar: se calcul\xF3 solo con el remitente, el asunto y el fragmento visible. Al abrir el correo, Tero analiza el cuerpo completo y el resultado puede cambiar.";
  function tooltipDeMarca(resultado) {
    const estilo = estiloDeNivel(resultado.level);
    const riesgo = Math.round(Number.isFinite(resultado.risk) ? resultado.risk : 0);
    const consigna = resultado.consigna || estilo.consigna;
    return `Tero: ${estilo.etiqueta} (${riesgo}/100). ${consigna} ${ACLARACION_PRELIMINAR}`;
  }
  function crearMarca(resultado) {
    const host = document.createElement("span");
    host.className = "tero-marca";
    host.setAttribute("title", tooltipDeMarca(resultado));
    host.style.setProperty("display", "inline-flex");
    host.style.setProperty("align-items", "center");
    host.style.setProperty("vertical-align", "middle");
    host.style.setProperty("width", "auto");
    host.style.setProperty("height", "auto");
    host.style.setProperty("min-width", "8px");
    host.style.setProperty("max-width", "none");
    host.style.setProperty("overflow", "visible");
    host.style.setProperty("visibility", "visible");
    host.style.setProperty("opacity", "1");
    host.style.setProperty("position", "relative");
    host.style.setProperty("z-index", "1");
    host.style.setProperty("flex", "none");
    host.style.setProperty("margin", "0 6px 0 0");
    host.setAttribute("aria-hidden", "true");
    const raiz = document.createElement("span");
    raiz.className = "marca";
    const estilo = estiloDeNivel(resultado.level);
    raiz.dataset.nivel = resultado.level;
    const punto = document.createElement("span");
    punto.className = "punto";
    punto.style.backgroundColor = estilo.vivo;
    if (resultado.level === "limpio") {
      punto.classList.add("discreto");
      raiz.appendChild(punto);
    } else {
      raiz.appendChild(punto);
      const riesgo = document.createElement("span");
      riesgo.className = "riesgo";
      riesgo.textContent = String(Math.round(Number.isFinite(resultado.risk) ? resultado.risk : 0));
      riesgo.style.color = estilo.texto;
      raiz.appendChild(riesgo);
    }
    try {
      const sombra = host.attachShadow({ mode: "closed" });
      const estilos = document.createElement("style");
      estilos.textContent = ESTILOS2;
      sombra.appendChild(estilos);
      sombra.appendChild(raiz);
    } catch {
      host.appendChild(raiz);
    }
    return { host, raiz };
  }
  function anclar(fila, host, plataforma2) {
    const punto = plataforma2.puntoDeLaMarca(fila);
    if (punto) {
      punto.padre.insertBefore(host, punto.antesDe);
      return;
    }
    fila.appendChild(host);
  }
  function montarMarca(fila, resultado, plataforma2 = GMAIL) {
    try {
      fila.querySelectorAll(".tero-marca").forEach((vieja) => vieja.remove());
      const marca = crearMarca(resultado);
      anclar(fila, marca.host, plataforma2);
      return marca;
    } catch (error) {
      console.warn("[tero] no se pudo montar la marca de la fila", error);
      return null;
    }
  }
  function quitarMarcas(raiz) {
    try {
      if (!raiz || typeof raiz.querySelectorAll !== "function") return;
      raiz.querySelectorAll(".tero-marca").forEach((marca) => marca.remove());
    } catch (error) {
      console.warn("[tero] no se pudieron quitar las marcas", error);
    }
  }

  // src/content.ts
  var cola = crearCola(2);
  var plataforma = elegirPlataforma(location.hostname);
  var consentimiento = false;
  var esperandoConsentimiento = [];
  async function leerConsentimiento() {
    try {
      const guardado = await chrome.storage.local.get({ privacidadAceptada: false });
      return Boolean(guardado.privacidadAceptada);
    } catch (error) {
      console.warn("[tero] no se pudo leer el consentimiento", error);
      return false;
    }
  }
  async function aceptarConsentimiento() {
    consentimiento = true;
    try {
      await chrome.storage.local.set({ privacidadAceptada: true });
    } catch (error) {
      console.warn("[tero] no se pudo guardar el consentimiento", error);
    }
    while (esperandoConsentimiento.length > 0) {
      const pendiente = esperandoConsentimiento.shift();
      encolarAnalisis(pendiente.tarjeta, pendiente.banner, pendiente.datos);
    }
    sincronizarObservadorDeLista();
  }
  var casillaMemo = "";
  async function obtenerCasilla() {
    if (casillaMemo) return casillaMemo;
    if (!plataforma) return "";
    const claveDeCache = plataforma.nombre === "gmail" ? "casillaDetectada" : `casillaDetectada:${plataforma.nombre}`;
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
    return "";
  }
  function marcar(tarjeta, estado) {
    try {
      tarjeta.setAttribute(ATRIBUTO_DE_ESTADO, estado);
    } catch (error) {
      console.warn("[tero] no se pudo marcar la tarjeta", error);
    }
  }
  function abrirOpciones() {
    try {
      void chrome.runtime.sendMessage({ tipo: ABRIR_OPCIONES });
    } catch (error) {
      console.warn("[tero] no se pudieron abrir las opciones", error);
    }
  }
  function responderPor(messageId) {
    return async (accion) => {
      try {
        const respuesta = await chrome.runtime.sendMessage({
          tipo: REPORTAR,
          messageId,
          accion
        });
        if (respuesta?.ok) return null;
        if (respuesta && !respuesta.ok && respuesta.error.codigo === "NO_AUTORIZADO") {
          return "Tero no te dej\xF3 registrar la respuesta: revis\xE1 la clave en las opciones.";
        }
        return "No se pudo registrar tu respuesta. Prob\xE1 de nuevo.";
      } catch (error) {
        console.warn("[tero] fallo el envio de la respuesta", error);
        return "No se pudo registrar tu respuesta. Prob\xE1 de nuevo.";
      }
    };
  }
  function encolarAnalisis(tarjeta, banner, datos) {
    cola.encolar(async () => {
      try {
        banner.mostrarCargando();
        const casilla = await obtenerCasilla();
        const respuesta = await chrome.runtime.sendMessage({
          tipo: ANALIZAR,
          clave: datos.clave,
          remitente: datos.remitente,
          asunto: datos.asunto,
          cuerpo: datos.cuerpo,
          casilla
        });
        if (respuesta && respuesta.ok) {
          const { message_id: messageId } = respuesta.datos;
          banner.mostrarVeredicto(
            respuesta.datos,
            typeof messageId === "number" ? responderPor(messageId) : void 0
          );
          marcar(tarjeta, "listo");
          return;
        }
        const error = respuesta && !respuesta.ok ? respuesta.error : { codigo: "RED", detalle: "El service worker no respondio." };
        banner.mostrarError(error, {
          reintentar: () => encolarAnalisis(tarjeta, banner, datos),
          abrirOpciones
        });
        marcar(tarjeta, "error");
      } catch (excepcion) {
        console.warn("[tero] fallo el analisis de una tarjeta", excepcion);
        try {
          banner.mostrarError(
            { codigo: "RED", detalle: String(excepcion) },
            { reintentar: () => encolarAnalisis(tarjeta, banner, datos), abrirOpciones }
          );
        } catch (otra) {
          console.warn("[tero] tampoco se pudo pintar el error", otra);
        }
        marcar(tarjeta, "error");
      }
    });
  }
  function procesarTarjeta(tarjeta) {
    try {
      if (!plataforma) return;
      if (!plataforma.tieneCuerpo(tarjeta)) return;
      const datos = plataforma.extraerDatosDeTarjeta(tarjeta, document);
      if (!datos) {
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
  var marcarLista = CONFIGURACION_POR_DEFECTO.marcarLista;
  var detenerObservadorDeLista = null;
  function marcarFila(fila, estado) {
    try {
      fila.setAttribute(ATRIBUTO_DE_FILA, estado);
    } catch (error) {
      console.warn("[tero] no se pudo marcar la fila", error);
    }
  }
  function marcarLoteComo(filas, estado) {
    for (const fila of filas) marcarFila(fila, estado);
  }
  async function procesarFilas(filas) {
    if (!plataforma || !marcarLista || !consentimiento || filas.length === 0) return;
    const legibles = [];
    for (const fila of filas) {
      const datos = plataforma.extraerDatosDeFila(fila);
      if (!datos) {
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
      const respuesta = await chrome.runtime.sendMessage({
        tipo: ANALIZAR_LOTE,
        filas: legibles.map((entrada) => entrada.datos),
        casilla
      });
      if (!respuesta || !respuesta.ok) {
        const detalle = respuesta && !respuesta.ok ? respuesta.error.detalle : "sin respuesta";
        console.warn(`[tero] no se pudo analizar el lote de la lista (${detalle})`);
        marcarLoteComo(
          legibles.map((entrada) => entrada.fila),
          "error"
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
        "error"
      );
    }
  }
  function sincronizarObservadorDeLista() {
    try {
      if (!plataforma) return;
      const debeCorrer = marcarLista && consentimiento;
      if (debeCorrer && !detenerObservadorDeLista) {
        detenerObservadorDeLista = iniciarObservadorDeLista({
          plataforma,
          alEncontrarFilas: (filas) => {
            void procesarFilas(filas);
          }
        });
        return;
      }
      if (!debeCorrer && detenerObservadorDeLista) {
        detenerObservadorDeLista();
        detenerObservadorDeLista = null;
        quitarMarcas(document);
        document.querySelectorAll(`[${ATRIBUTO_DE_FILA}]`).forEach((fila) => fila.removeAttribute(ATRIBUTO_DE_FILA));
      }
    } catch (error) {
      console.warn("[tero] no se pudo sincronizar el observador de la lista", error);
    }
  }
  async function leerInterruptorDeLista() {
    try {
      const guardado = await chrome.storage.local.get({
        marcarLista: CONFIGURACION_POR_DEFECTO.marcarLista
      });
      return Boolean(guardado.marcarLista);
    } catch (error) {
      console.warn("[tero] no se pudo leer el interruptor de la lista", error);
      return CONFIGURACION_POR_DEFECTO.marcarLista;
    }
  }
  async function principal() {
    if (!plataforma) {
      console.warn(`[tero] casilla no soportada en ${location.hostname}; la extension no actua`);
      return;
    }
    asegurarFuentes();
    consentimiento = await leerConsentimiento();
    marcarLista = await leerInterruptorDeLista();
    iniciarObservador({ plataforma, alEncontrarTarjeta: procesarTarjeta });
    sincronizarObservadorDeLista();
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
})();
