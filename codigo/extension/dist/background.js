"use strict";
(() => {
  // src/comun/mensajes.ts
  var ANALIZAR = "tero:analizar";
  var ANALIZAR_LOTE = "tero:analizar-lote";
  var ABRIR_OPCIONES = "tero:abrir-opciones";
  var PROBAR_CONEXION = "tero:probar-conexion";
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

  // src/background.ts
  var TIMEOUT_MS = 2e4;
  var TTL_DE_CACHE_MS = 30 * 60 * 1e3;
  var MAXIMO_POR_LOTE = 50;
  async function leerConfiguracion() {
    try {
      const guardado = await chrome.storage.local.get(CONFIGURACION_POR_DEFECTO);
      return { ...CONFIGURACION_POR_DEFECTO, ...guardado };
    } catch (error2) {
      console.warn("[tero] no se pudo leer la configuracion", error2);
      return { ...CONFIGURACION_POR_DEFECTO };
    }
  }
  function claveDeCache(prefijo, clave) {
    return `${prefijo}:${clave}`;
  }
  async function leerCache(prefijo, clave) {
    try {
      const completa = claveDeCache(prefijo, clave);
      const registro = await chrome.storage.session.get(completa);
      const entrada = registro[completa];
      if (entrada && entrada.expira > Date.now()) return entrada.datos;
    } catch (error2) {
      console.warn("[tero] no se pudo leer el cache", error2);
    }
    return null;
  }
  async function guardarCache(prefijo, clave, datos) {
    try {
      const entrada = { datos, expira: Date.now() + TTL_DE_CACHE_MS };
      await chrome.storage.session.set({ [claveDeCache(prefijo, clave)]: entrada });
    } catch (error2) {
      console.warn("[tero] no se pudo guardar el cache", error2);
    }
  }
  async function leerCacheEnLote(prefijo, claves) {
    const encontrados = /* @__PURE__ */ new Map();
    if (claves.length === 0) return encontrados;
    try {
      const completas = claves.map((clave) => claveDeCache(prefijo, clave));
      const registro = await chrome.storage.session.get(completas);
      const ahora = Date.now();
      for (const clave of claves) {
        const entrada = registro[claveDeCache(prefijo, clave)];
        if (entrada && entrada.expira > ahora) encontrados.set(clave, entrada.datos);
      }
    } catch (error2) {
      console.warn("[tero] no se pudo leer el cache del lote", error2);
    }
    return encontrados;
  }
  async function guardarCacheEnLote(prefijo, resultados) {
    if (resultados.length === 0) return;
    try {
      const expira = Date.now() + TTL_DE_CACHE_MS;
      const registro = {};
      for (const resultado of resultados) {
        registro[claveDeCache(prefijo, resultado.id)] = { datos: resultado, expira };
      }
      await chrome.storage.session.set(registro);
    } catch (error2) {
      console.warn("[tero] no se pudo guardar el cache del lote", error2);
    }
  }
  function error(codigo, detalle) {
    return { codigo, detalle };
  }
  async function llamarApi(url, init) {
    const control = new AbortController();
    const temporizador = setTimeout(() => control.abort(), TIMEOUT_MS);
    try {
      const respuesta = await fetch(url, { ...init, signal: control.signal });
      return { respuesta };
    } catch (excepcion) {
      if (excepcion instanceof Error && excepcion.name === "AbortError") {
        return { fallo: error("TIMEOUT", `El servidor no respondi\xF3 en ${TIMEOUT_MS / 1e3} s.`) };
      }
      return { fallo: error("RED", String(excepcion)) };
    } finally {
      clearTimeout(temporizador);
    }
  }
  function baseNormalizada(apiBase) {
    return apiBase.replace(/\/+$/, "");
  }
  function encabezadosDe(config) {
    const encabezados = { "Content-Type": "application/json" };
    if (config.token) encabezados.Authorization = `Bearer ${config.token}`;
    return encabezados;
  }
  async function fallaDeHttp(respuesta, config) {
    if (respuesta.status === 401 || respuesta.status === 403) {
      return config.token ? error("NO_AUTORIZADO", `HTTP ${respuesta.status}`) : error("SIN_TOKEN", "No hay clave configurada en las opciones.");
    }
    if (!respuesta.ok) {
      const detalle = await respuesta.text().catch(() => "");
      return error("HTTP", `HTTP ${respuesta.status}: ${detalle.slice(0, 300)}`);
    }
    return null;
  }
  async function analizar(pedido) {
    const enCache = await leerCache("analisis", pedido.clave);
    if (enCache?.message_id) return { ok: true, datos: enCache, deCache: true };
    const config = await leerConfiguracion();
    const encabezados = encabezadosDe(config);
    const resultado = await llamarApi(`${baseNormalizada(config.apiBase)}/api/analyze`, {
      method: "POST",
      headers: encabezados,
      body: JSON.stringify({
        sender: pedido.remitente,
        subject: pedido.asunto,
        body: pedido.cuerpo,
        // La casilla detectada en la pagina manda; la manual de las opciones es el
        // fallback. Sin ninguna, el backend decide (400 si el tenant no tiene
        // casillas registradas).
        mailbox: pedido.casilla || config.casilla,
        // received_at NO se manda: ver la limitacion en el README.
        // Si el correo ya lo ingirio el conector, el backend devuelve su veredicto
        // guardado y su id, en lugar de analizar lo que se leyo en la pagina.
        buscar_en_bandeja: true
      })
    });
    if ("fallo" in resultado) return { ok: false, error: resultado.fallo };
    const { respuesta } = resultado;
    const falla = await fallaDeHttp(respuesta, config);
    if (falla) return { ok: false, error: falla };
    try {
      const datos = await respuesta.json();
      await guardarCache("analisis", pedido.clave, datos);
      return { ok: true, datos, deCache: false };
    } catch (excepcion) {
      return { ok: false, error: error("HTTP", `Respuesta ilegible: ${String(excepcion)}`) };
    }
  }
  async function reportar(pedido) {
    if (!Number.isInteger(pedido.messageId)) {
      return { ok: false, error: error("HTTP", "Id de mensaje invalido.") };
    }
    const config = await leerConfiguracion();
    const resultado = await llamarApi(
      `${baseNormalizada(config.apiBase)}/api/messages/${pedido.messageId}/feedback`,
      {
        method: "POST",
        headers: encabezadosDe(config),
        body: JSON.stringify({ action: pedido.accion })
      }
    );
    if ("fallo" in resultado) return { ok: false, error: resultado.fallo };
    const falla = await fallaDeHttp(resultado.respuesta, config);
    if (falla) return { ok: false, error: falla };
    return { ok: true };
  }
  async function analizarLote(pedido) {
    const config = await leerConfiguracion();
    if (!config.marcarLista) {
      console.warn("[tero] marcado de la lista desactivado: no se consulta al backend");
      return { ok: true, resultados: {} };
    }
    const filas = pedido.filas.filter((fila) => fila && fila.clave);
    const resultados = {};
    if (filas.length === 0) return { ok: true, resultados };
    const enCache = await leerCacheEnLote(
      "lista",
      filas.map((fila) => fila.clave)
    );
    for (const [clave, veredicto] of enCache) {
      resultados[clave] = veredicto;
    }
    const pendientes = filas.filter((fila) => !enCache.has(fila.clave));
    if (pendientes.length === 0) return { ok: true, resultados };
    const casilla = pedido.casilla || config.casilla;
    const encabezados = encabezadosDe(config);
    const url = `${baseNormalizada(config.apiBase)}/api/analyze/lote`;
    for (let desde = 0; desde < pendientes.length; desde += MAXIMO_POR_LOTE) {
      const tanda = pendientes.slice(desde, desde + MAXIMO_POR_LOTE);
      const mensajes = tanda.map((fila) => ({
        id: fila.clave,
        sender: fila.remitente,
        subject: fila.asunto,
        // El fragmento hace de cuerpo: es todo lo que la lista deja ver. Por eso
        // el backend marca el veredicto como preliminar.
        body: fila.fragmento,
        mailbox: casilla
      }));
      const resultado = await llamarApi(url, {
        method: "POST",
        headers: encabezados,
        body: JSON.stringify({ mensajes })
      });
      if ("fallo" in resultado) return { ok: false, error: resultado.fallo };
      const falla = await fallaDeHttp(resultado.respuesta, config);
      if (falla) return { ok: false, error: falla };
      try {
        const datos = await resultado.respuesta.json();
        const devueltos = Array.isArray(datos?.resultados) ? datos.resultados : [];
        for (const veredicto of devueltos) {
          if (veredicto && typeof veredicto.id === "string") resultados[veredicto.id] = veredicto;
        }
        await guardarCacheEnLote("lista", devueltos);
      } catch (excepcion) {
        return { ok: false, error: error("HTTP", `Respuesta ilegible: ${String(excepcion)}`) };
      }
    }
    return { ok: true, resultados };
  }
  async function probarConexion(pedido) {
    const config = await leerConfiguracion();
    const base = baseNormalizada(pedido.apiBase || config.apiBase);
    const resultado = await llamarApi(`${base}/api/health`, { method: "GET" });
    if ("fallo" in resultado) return { ok: false, error: resultado.fallo };
    if (!resultado.respuesta.ok) {
      return { ok: false, error: error("HTTP", `HTTP ${resultado.respuesta.status}`) };
    }
    try {
      const datos = await resultado.respuesta.json();
      return { ok: true, datos };
    } catch (excepcion) {
      return { ok: false, error: error("HTTP", `Respuesta ilegible: ${String(excepcion)}`) };
    }
  }
  chrome.runtime.onMessage.addListener((pedido, remitente, responder) => {
    if (remitente.id !== chrome.runtime.id) return void 0;
    if (pedido?.tipo === ANALIZAR) {
      analizar(pedido).then(responder).catch((excepcion) => {
        console.warn("[tero] fallo el analisis", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
      return true;
    }
    if (pedido?.tipo === ANALIZAR_LOTE) {
      analizarLote(pedido).then(responder).catch((excepcion) => {
        console.warn("[tero] fallo el analisis del lote", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
      return true;
    }
    if (pedido?.tipo === PROBAR_CONEXION) {
      probarConexion(pedido).then(responder).catch((excepcion) => {
        console.warn("[tero] fallo la prueba de conexion", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
      return true;
    }
    if (pedido?.tipo === REPORTAR) {
      reportar(pedido).then(responder).catch((excepcion) => {
        console.warn("[tero] fallo la respuesta", excepcion);
        responder({ ok: false, error: error("HTTP", String(excepcion)) });
      });
      return true;
    }
    if (pedido?.tipo === ABRIR_OPCIONES) {
      chrome.runtime.openOptionsPage();
      responder({ ok: true });
      return void 0;
    }
    return void 0;
  });
  chrome.action.onClicked.addListener(() => {
    chrome.runtime.openOptionsPage();
  });
})();
