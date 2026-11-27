// Tests del banner.
//
// El shadow root del banner es closed, asi que los tests no lo atraviesan: la
// factory crearBanner() expone `raiz` (el contenedor interno) y se renderiza
// directo sobre esa referencia. Ver el comentario de src/ui/banner.ts.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { crearBanner, DEMORA_DE_RESPUESTA_MS } from "../src/ui/banner";
import { NIVELES, NOMBRES_DE_CAPA } from "../src/ui/niveles";
import type { AnalyzeResponse, LayerOut } from "../src/comun/tipos";

/** jsdom normaliza los colores al guardarlos en style.*: comparar contra un
 * nodo de prueba con el mismo valor evita atarse a esa normalizacion. */
function colorNormalizado(color: string, propiedad: "backgroundColor" | "color"): string {
  const prueba = document.createElement("i");
  prueba.style[propiedad] = color;
  return prueba.style[propiedad];
}

function capa(numero: number, puntaje: number): LayerOut {
  return {
    layer: numero,
    name: `capa ${numero}`,
    score: puntaje,
    confidence: 0.9,
    latency_ms: 12,
    note: "",
    signals: [],
  };
}

function respuestaCritica(): AnalyzeResponse {
  return {
    verdict: {
      risk: 87,
      level: "critico",
      explanation: "El dominio imita al de un proveedor conocido y exige una transferencia urgente.",
      recommended_actions: [
        "No responder ni ejecutar lo que pide.",
        "Verificar con el proveedor por otro canal.",
      ],
      triggered_layers: [3, 5],
      total_latency_ms: 143.2,
      layers: [capa(1, 0.1), capa(2, 0.4), capa(3, 0.95), capa(4, 0.2), capa(5, 0.85)],
      boosts: [{ code: "homografo+urgencia", amount: 8, evidence: "capas 3 y 5 juntas", layers: [3, 5] }],
      semantic_backend: "beto",
    },
    anonymized_text: "texto anonimizado",
    pii_counts: { PERSONA: 2, CBU: 1 },
  };
}

describe("banner de veredicto", () => {
  let banner: ReturnType<typeof crearBanner>;

  beforeEach(() => {
    document.body.innerHTML = "";
    banner = crearBanner();
    document.body.appendChild(banner.host);
  });

  it("pinta_el_nivel_critico_con_su_color_y_consigna", () => {
    banner.mostrarVeredicto(respuestaCritica());
    const raiz = banner.raiz;

    expect(raiz.dataset.estado).toBe("veredicto");

    const punto = raiz.querySelector(".punto") as HTMLElement;
    expect(punto).not.toBeNull();
    expect(punto.style.backgroundColor).toBe(
      colorNormalizado(NIVELES.critico.vivo, "backgroundColor"),
    );

    const etiqueta = raiz.querySelector(".etiqueta") as HTMLElement;
    expect(etiqueta.textContent).toBe("Crítico");
    expect(etiqueta.style.color).toBe(colorNormalizado(NIVELES.critico.texto, "color"));

    expect(raiz.querySelector(".riesgo")?.textContent).toBe("87/100");
    expect(raiz.querySelector(".consigna")?.textContent).toBe(
      "No respondas ni hagas lo que pide.",
    );
    // La promesa de analisis efimero acompania cada veredicto.
    expect(raiz.textContent).toContain("este correo no se guardó en ningún lado");
  });

  it("el_error_de_red_no_usa_colores_de_veredicto", () => {
    banner.mostrarError({ codigo: "RED", detalle: "fetch fallo" }, { reintentar: () => {} });
    const raiz = banner.raiz;

    expect(raiz.dataset.estado).toBe("error");
    expect(raiz.textContent).toContain("No se pudo consultar a Tero.");
    expect(raiz.querySelector("button")?.textContent).toBe("Reintentar");

    // Ningun color de la escala de riesgo puede aparecer en el estado de error:
    // un fallo de red pintado de rojo se leeria como "correo peligroso".
    const html = raiz.outerHTML.toLowerCase();
    for (const nivel of Object.values(NIVELES)) {
      for (const color of [nivel.vivo, nivel.texto, nivel.velo, nivel.borde]) {
        expect(html).not.toContain(color.toLowerCase());
        expect(html).not.toContain(colorNormalizado(color, "backgroundColor").toLowerCase());
      }
    }
    expect(raiz.style.background).toBe("");
    expect(raiz.style.borderColor).toBe("");
  });

  it("el_detalle_lista_las_cinco_capas", () => {
    banner.mostrarVeredicto(respuestaCritica());
    const raiz = banner.raiz;

    const filas = raiz.querySelectorAll(".detalle .capa");
    expect(filas).toHaveLength(5);

    const nombres = Array.from(filas).map(
      (fila) => fila.querySelector(".nombre")?.textContent ?? "",
    );
    expect(nombres).toEqual([1, 2, 3, 4, 5].map((numero) => NOMBRES_DE_CAPA[numero]));

    // Las barras usan los cortes de colorPorPuntaje: 0.95 -> critico, 0.1 -> limpio.
    const barras = Array.from(raiz.querySelectorAll(".detalle .barra")) as HTMLElement[];
    expect(barras[2].style.backgroundColor).toBe(
      colorNormalizado(NIVELES.critico.vivo, "backgroundColor"),
    );
    expect(barras[0].style.backgroundColor).toBe(
      colorNormalizado(NIVELES.limpio.vivo, "backgroundColor"),
    );

    // El respaldo semantico se muestra en su version legible y la PII sumada.
    expect(raiz.textContent).toContain("BETO afinado");
    expect(raiz.textContent).toContain("143 ms");
    expect(raiz.textContent).toContain("Tapamos 3 datos personales antes de analizarlo.");
  });

  describe("tu respuesta", () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    function botones(): HTMLButtonElement[] {
      return Array.from(banner.raiz.querySelectorAll(".respuesta .acciones button"));
    }

    function enLaBandeja(): AnalyzeResponse {
      return { ...respuestaCritica(), origen: "bandeja", message_id: 42 };
    }

    it("el_veredicto_ofrece_los_tres_botones_del_panel", () => {
      banner.mostrarVeredicto(enLaBandeja(), async () => null);
      expect(botones().map((boton) => boton.textContent)).toEqual([
        "Reportar como fraude",
        "Es legítimo",
        "Ignorar",
      ]);
      expect(botones().some((boton) => boton.disabled)).toBe(false);
      // El veredicto de la bandeja no promete "efimero": lo dice el pie.
      expect(banner.raiz.querySelector(".pie")?.textContent).toContain("Veredicto de tu bandeja");
    });

    it("sin_correo_en_la_bandeja_los_botones_quedan_deshabilitados_con_el_motivo", () => {
      banner.mostrarVeredicto(respuestaCritica());
      expect(botones()).toHaveLength(3);
      expect(botones().every((boton) => boton.disabled)).toBe(true);
      expect(banner.raiz.textContent).toContain("todavía no entró a Tero");
      expect(banner.raiz.querySelector(".pie")?.textContent).toContain("Análisis efímero");
    });

    it("reportar_manda_la_accion_gira_y_confirma", async () => {
      const responder = vi.fn(async () => null);
      banner.mostrarVeredicto(enLaBandeja(), responder);

      botones()[0].click();
      expect(responder).toHaveBeenCalledWith("reportar");
      // Mientras se envia, ningun boton acepta un segundo clic.
      expect(botones().every((boton) => boton.disabled)).toBe(true);
      expect(botones()[0].textContent).toBe("Enviando…");

      await vi.advanceTimersByTimeAsync(DEMORA_DE_RESPUESTA_MS);

      const confirmacion = banner.raiz.querySelector(".confirmacion");
      expect(confirmacion?.getAttribute("role")).toBe("status");
      expect(confirmacion?.textContent).toContain("Reportado. Queda asentado con tu nombre");
      expect(banner.raiz.querySelector(".tilde")).not.toBeNull();
      expect(botones()).toHaveLength(0);
    });

    it("si_falla_vuelven_los_botones_y_se_dice_por_que", async () => {
      banner.mostrarVeredicto(enLaBandeja(), async () => "No se pudo registrar tu respuesta.");

      botones()[2].click();
      await vi.advanceTimersByTimeAsync(DEMORA_DE_RESPUESTA_MS);

      expect(banner.raiz.querySelector(".confirmacion")).toBeNull();
      expect(botones()).toHaveLength(3);
      expect(botones().some((boton) => boton.disabled)).toBe(false);
      expect(botones()[2].textContent).toBe("Ignorar");
      expect(banner.raiz.querySelector(".error-respuesta")?.textContent).toBe(
        "No se pudo registrar tu respuesta.",
      );
    });
  });
});
