// Diagnostico de la marca de riesgo en la lista de Gmail.
//
// Pegar en la consola de la PESTANA DE GMAIL (no en la del service worker) y
// mandar la salida. Dice en cual de los cuatro escalones se corta:
// encontrar filas -> procesarlas -> insertar la marca -> que se vea.
(() => {
  const main = document.querySelector('div[role="main"]');
  const filas = document.querySelectorAll("tr.zA");
  const procesadas = document.querySelectorAll("tr.zA[data-tero-fila]");
  const marcas = document.querySelectorAll(".tero-marca");

  const salida = {
    "1_hay_region_main": Boolean(main),
    "2_filas_tr_zA": filas.length,
    "2b_filas_alternativas": document.querySelectorAll('tr[role="row"]').length,
    "3_filas_procesadas_por_tero": procesadas.length,
    "4_marcas_insertadas": marcas.length,
    ancla_span_bog: document.querySelectorAll("span.bog").length,
    ancla_td_xY: document.querySelectorAll("td.xY, td.xT").length,
  };

  if (marcas.length) {
    const m = marcas[0];
    const cs = getComputedStyle(m);
    const r = m.getBoundingClientRect();
    salida["5_primera_marca"] = {
      display: cs.display,
      visibility: cs.visibility,
      opacity: cs.opacity,
      ancho: Math.round(r.width),
      alto: Math.round(r.height),
      tiene_shadow: Boolean(m.shadowRoot) || "cerrado (esperado)",
      padre: m.parentElement ? m.parentElement.tagName + "." + m.parentElement.className : "?",
    };
    salida["6_veredicto"] =
      r.width === 0 || r.height === 0
        ? "SE INSERTA PERO MIDE CERO -> la aplasta el CSS de Gmail"
        : cs.display === "none" || cs.visibility === "hidden"
          ? "SE INSERTA PERO ESTA OCULTA"
          : "LA MARCA ESTA VISIBLE (mirar cerca del asunto)";
  } else if (procesadas.length) {
    salida["6_veredicto"] = "TERO PROCESO LAS FILAS PERO NO INSERTO NINGUNA MARCA";
  } else if (filas.length) {
    salida["6_veredicto"] = "HAY FILAS PERO TERO NO LAS TOCO (selector, interruptor o consentimiento)";
  } else {
    salida["6_veredicto"] = "NO SE ENCONTRARON FILAS: el selector de lista no coincide";
  }

  // Una fila de muestra, con la estructura pero SIN texto, para poder calibrar
  // los selectores sin ver contenido de tus correos.
  const muestra = filas[0];
  if (muestra) {
    const clon = muestra.cloneNode(true);
    clon.querySelectorAll("*").forEach((n) => {
      for (const hijo of Array.from(n.childNodes)) {
        if (hijo.nodeType === 3) hijo.textContent = "x";
      }
      for (const attr of ["email", "name", "title", "aria-label", "data-legacy-message-id", "data-thread-id"]) {
        if (n.hasAttribute && n.hasAttribute(attr)) n.setAttribute(attr, "x");
      }
    });
    salida["7_estructura_de_una_fila"] = clon.outerHTML.slice(0, 1200);
  }

  console.log(JSON.stringify(salida, null, 2));
  return salida;
})();
