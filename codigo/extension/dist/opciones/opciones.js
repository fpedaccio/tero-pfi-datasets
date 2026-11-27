"use strict";
(() => {
  // src/comun/mensajes.ts
  var PROBAR_CONEXION = "tero:probar-conexion";

  // src/comun/privacidad.ts
  var TEXTO_DE_PRIVACIDAD = "Cuando abr\xEDs un correo, Tero manda el remitente, el asunto y el texto al servidor de tu empresa, s\xF3lo para calcular el riesgo. Si est\xE1 activado el marcado de la bandeja, tambi\xE9n manda el remitente, el asunto y el fragmento visible de los correos de la lista, sin abrirlos. El servidor no guarda ni el correo ni el resultado, y antes de que ning\xFAn modelo lea nada, los datos personales (nombres, CUIT, CBU, tel\xE9fonos) se reemplazan por etiquetas. Pod\xE9s apagar el marcado de la bandeja ac\xE1 abajo, y el an\xE1lisis entero quitando la extensi\xF3n o borrando la clave.";
  var AYUDA_DEL_MARCADO_EN_LISTA = "Pinta el nivel de riesgo en cada fila, antes de que abras el correo. Para eso manda el remitente, el asunto y el fragmento visible de los correos que ves en pantalla, no s\xF3lo del que abr\xEDs. Si prefer\xEDs que Tero mire \xFAnicamente los que abr\xEDs, apagalo. Lo que marca la lista es preliminar: el veredicto bueno es el del correo abierto.";

  // src/comun/tipos.ts
  var CONFIGURACION_POR_DEFECTO = {
    apiBase: "http://localhost:8000",
    token: "",
    casilla: "",
    // Activado por defecto: el valor de la extension es avisar ANTES de abrir el
    // correo, y una funcion apagada de fabrica no avisa a nadie.
    marcarLista: true
  };

  // src/ui/niveles.ts
  var FUENTE_TEXTO = '"Tero Texto", "Work Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
  var FUENTE_DISPLAY = `"Tero Display", "Bricolage Grotesque", ${FUENTE_TEXTO}`;
  var RESPALDOS = {
    beto: "BETO afinado",
    baseline: "TF-IDF + reg. logistica",
    lexicon: "lexico (sin modelo entrenado)"
  };
  function nombreDeRespaldo(backend) {
    return RESPALDOS[backend] ?? backend;
  }

  // src/opciones/opciones.ts
  var $ = (id) => document.getElementById(id);
  function mostrarResultado(texto, clase) {
    const nodo = document.getElementById("resultado");
    if (!nodo) return;
    nodo.textContent = texto;
    nodo.className = clase;
  }
  function origenDe(apiBase) {
    try {
      return new URL(apiBase).origin;
    } catch {
      return null;
    }
  }
  function esLoopback(origen) {
    const url = new URL(origen);
    return url.hostname === "localhost" || url.hostname === "127.0.0.1";
  }
  async function asegurarPermiso(apiBase) {
    const origen = origenDe(apiBase);
    if (!origen) return false;
    if (esLoopback(origen)) return true;
    try {
      const patron = `${origen}/*`;
      const yaLoTiene = await chrome.permissions.contains({ origins: [patron] });
      if (yaLoTiene) return true;
      return await chrome.permissions.request({ origins: [patron] });
    } catch (error) {
      console.warn("[tero] fallo el pedido de permiso de origen", error);
      return false;
    }
  }
  async function cargar() {
    const parrafo = document.getElementById("texto-privacidad");
    if (parrafo) parrafo.textContent = TEXTO_DE_PRIVACIDAD;
    const ayuda = document.getElementById("ayuda-marcar-lista");
    if (ayuda) ayuda.textContent = AYUDA_DEL_MARCADO_EN_LISTA;
    const guardado = await chrome.storage.local.get(CONFIGURACION_POR_DEFECTO);
    $("apiBase").value = String(guardado.apiBase ?? CONFIGURACION_POR_DEFECTO.apiBase);
    $("token").value = String(guardado.token ?? "");
    $("casilla").value = String(guardado.casilla ?? "");
    $("marcarLista").checked = guardado.marcarLista !== false;
  }
  async function guardar(evento) {
    evento.preventDefault();
    const apiBase = $("apiBase").value.trim() || CONFIGURACION_POR_DEFECTO.apiBase;
    if (origenDe(apiBase) === null) {
      mostrarResultado("La URL de la API no es v\xE1lida.", "fallo");
      return;
    }
    const conPermiso = await asegurarPermiso(apiBase);
    if (!conPermiso) {
      mostrarResultado(
        "Sin permiso para ese origen, Tero no va a poder consultar la API.",
        "fallo"
      );
      return;
    }
    await chrome.storage.local.set({
      apiBase,
      token: $("token").value.trim(),
      casilla: $("casilla").value.trim().toLowerCase(),
      // El content script escucha storage.onChanged: apagarlo aca apaga el
      // marcado en las pestanias de Gmail y de Outlook abiertas, sin recargar.
      marcarLista: $("marcarLista").checked
    });
    mostrarResultado("Guardado.", "ok");
  }
  async function probar() {
    const apiBase = $("apiBase").value.trim() || CONFIGURACION_POR_DEFECTO.apiBase;
    if (origenDe(apiBase) === null) {
      mostrarResultado("La URL de la API no es v\xE1lida.", "fallo");
      return;
    }
    const conPermiso = await asegurarPermiso(apiBase);
    if (!conPermiso) {
      mostrarResultado("Chrome no otorg\xF3 permiso para ese origen.", "fallo");
      return;
    }
    mostrarResultado("Probando\u2026", "");
    try {
      const respuesta = await chrome.runtime.sendMessage({
        tipo: PROBAR_CONEXION,
        apiBase
      });
      if (respuesta && respuesta.ok) {
        mostrarResultado(
          `Conexi\xF3n OK: Tero v${respuesta.datos.version} \xB7 an\xE1lisis sem\xE1ntico: ${nombreDeRespaldo(respuesta.datos.semantic_backend)}.`,
          "ok"
        );
        return;
      }
      const detalle = respuesta && !respuesta.ok ? respuesta.error.detalle : "sin respuesta";
      mostrarResultado(`No se pudo conectar (${detalle}).`, "fallo");
    } catch (error) {
      mostrarResultado(`No se pudo conectar (${String(error)}).`, "fallo");
    }
  }
  document.getElementById("formulario")?.addEventListener("submit", (evento) => {
    guardar(evento).catch((error) => {
      console.warn("[tero] fallo el guardado", error);
      mostrarResultado("No se pudo guardar la configuraci\xF3n.", "fallo");
    });
  });
  document.getElementById("probar")?.addEventListener("click", () => {
    probar().catch((error) => {
      console.warn("[tero] fallo la prueba de conexion", error);
      mostrarResultado("No se pudo probar la conexi\xF3n.", "fallo");
    });
  });
  cargar().catch((error) => console.warn("[tero] no se pudo cargar la configuracion", error));
})();
