// Pagina de opciones: URL de la API, token y casilla manual.
//
// Todo va a chrome.storage.local y NO a storage.sync a proposito: el token es
// una credencial de la empresa y no debe replicarse a cualquier Chrome donde el
// usuario haya iniciado sesion personal. El "Probar conexion" viaja al service
// worker (el fetch vive SOLO ahi, ver comun/mensajes.ts).

import { PROBAR_CONEXION, type RespuestaProbarConexion } from "../comun/mensajes";
import { AYUDA_DEL_MARCADO_EN_LISTA, TEXTO_DE_PRIVACIDAD } from "../comun/privacidad";
import { CONFIGURACION_POR_DEFECTO } from "../comun/tipos";
import { nombreDeRespaldo } from "../ui/niveles";

const $ = (id: string): HTMLInputElement => document.getElementById(id) as HTMLInputElement;

function mostrarResultado(texto: string, clase: "ok" | "fallo" | ""): void {
  const nodo = document.getElementById("resultado");
  if (!nodo) return;
  nodo.textContent = texto;
  nodo.className = clase;
}

function origenDe(apiBase: string): string | null {
  try {
    return new URL(apiBase).origin;
  } catch {
    return null;
  }
}

function esLoopback(origen: string): boolean {
  const url = new URL(origen);
  return url.hostname === "localhost" || url.hostname === "127.0.0.1";
}

/** Un origen que no es loopback no esta en los host_permissions fijos del
 * manifest: hay que pedirlo en caliente (optional_host_permissions). */
async function asegurarPermiso(apiBase: string): Promise<boolean> {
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

async function cargar(): Promise<void> {
  const parrafo = document.getElementById("texto-privacidad");
  if (parrafo) parrafo.textContent = TEXTO_DE_PRIVACIDAD;
  const ayuda = document.getElementById("ayuda-marcar-lista");
  if (ayuda) ayuda.textContent = AYUDA_DEL_MARCADO_EN_LISTA;

  const guardado = await chrome.storage.local.get(CONFIGURACION_POR_DEFECTO);
  $("apiBase").value = String(guardado.apiBase ?? CONFIGURACION_POR_DEFECTO.apiBase);
  $("token").value = String(guardado.token ?? "");
  $("casilla").value = String(guardado.casilla ?? "");
  // El default es true, asi que la ausencia de valor guardado tiene que quedar
  // marcada: un ?? sobre undefined haria aparecer la casilla vacia mientras la
  // funcion esta encendida.
  $("marcarLista").checked = guardado.marcarLista !== false;
}

async function guardar(evento: Event): Promise<void> {
  evento.preventDefault();
  const apiBase = $("apiBase").value.trim() || CONFIGURACION_POR_DEFECTO.apiBase;

  if (origenDe(apiBase) === null) {
    mostrarResultado("La URL de la API no es válida.", "fallo");
    return;
  }
  const conPermiso = await asegurarPermiso(apiBase);
  if (!conPermiso) {
    mostrarResultado(
      "Sin permiso para ese origen, Tero no va a poder consultar la API.",
      "fallo",
    );
    return;
  }

  await chrome.storage.local.set({
    apiBase,
    token: $("token").value.trim(),
    casilla: $("casilla").value.trim().toLowerCase(),
    // El content script escucha storage.onChanged: apagarlo aca apaga el
    // marcado en las pestanias de Gmail y de Outlook abiertas, sin recargar.
    marcarLista: $("marcarLista").checked,
  });
  mostrarResultado("Guardado.", "ok");
}

async function probar(): Promise<void> {
  const apiBase = $("apiBase").value.trim() || CONFIGURACION_POR_DEFECTO.apiBase;
  if (origenDe(apiBase) === null) {
    mostrarResultado("La URL de la API no es válida.", "fallo");
    return;
  }
  const conPermiso = await asegurarPermiso(apiBase);
  if (!conPermiso) {
    mostrarResultado("Chrome no otorgó permiso para ese origen.", "fallo");
    return;
  }

  mostrarResultado("Probando…", "");
  try {
    const respuesta = (await chrome.runtime.sendMessage({
      tipo: PROBAR_CONEXION,
      apiBase,
    })) as RespuestaProbarConexion | undefined;

    if (respuesta && respuesta.ok) {
      mostrarResultado(
        `Conexión OK: Tero v${respuesta.datos.version} · análisis semántico: ` +
          `${nombreDeRespaldo(respuesta.datos.semantic_backend)}.`,
        "ok",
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
    mostrarResultado("No se pudo guardar la configuración.", "fallo");
  });
});
document.getElementById("probar")?.addEventListener("click", () => {
  probar().catch((error) => {
    console.warn("[tero] fallo la prueba de conexion", error);
    mostrarResultado("No se pudo probar la conexión.", "fallo");
  });
});

cargar().catch((error) => console.warn("[tero] no se pudo cargar la configuracion", error));
