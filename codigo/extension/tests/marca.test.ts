// Tests de la marca de riesgo en la fila.
//
// Igual que el banner, la marca vive en un shadow root closed y la factory
// expone `raiz` para poder renderizar sobre esa referencia (ver el comentario de
// src/ui/marca.ts). Lo que se fija aca es lo que no se puede romper sin traicionar
// al usuario: el color correcto por nivel, la discrecion de los limpio y el
// tooltip que aclara que la lectura es preliminar.

import { describe, expect, it } from "vitest";

import { crearMarca, montarMarca, quitarMarcas, tooltipDeMarca } from "../src/ui/marca";
import { NIVELES } from "../src/ui/niveles";
import type { AnalyzeLoteItemOut, NivelDeRiesgo } from "../src/comun/tipos";

/** jsdom normaliza los colores al guardarlos en style.*: comparar contra un
 * nodo de prueba con el mismo valor evita atarse a esa normalizacion. */
function colorNormalizado(color: string, propiedad: "backgroundColor" | "color"): string {
  const prueba = document.createElement("i");
  prueba.style[propiedad] = color;
  return prueba.style[propiedad];
}

function veredicto(level: NivelDeRiesgo, risk: number): AnalyzeLoteItemOut {
  return {
    id: "fila:deadbeef",
    risk,
    level,
    consigna: NIVELES[level].consigna,
    triggered_layers: [3, 5],
    preliminar: true,
  };
}

/** Fila de lista minima, con el ancla que la marca prefiere (span.bog). */
function filaDePrueba(): Element {
  document.body.innerHTML = `
    <div role="main"><table><tbody>
      <tr class="zA">
        <td class="PF xY"><div role="checkbox"></div></td>
        <td class="yX xY"><span class="zF" email="a@b.com" name="A B">A B</span></td>
        <td class="xY a4W"><div class="y6"><span class="bog">Asunto</span></div></td>
        <td class="xW xY"><span title="mié, 6 ago 2026, 9:41">9:41</span></td>
      </tr>
    </tbody></table></div>`;
  return document.querySelector("tr.zA")!;
}

describe("marca de riesgo en la fila", () => {
  it("pinta_el_punto_con_el_color_del_nivel_y_el_numero_de_riesgo", () => {
    for (const nivel of ["sospechoso", "riesgoso", "critico"] as NivelDeRiesgo[]) {
      const marca = crearMarca(veredicto(nivel, 61.4));

      expect(marca.raiz.dataset.nivel).toBe(nivel);
      const punto = marca.raiz.querySelector(".punto") as HTMLElement;
      expect(punto.style.backgroundColor).toBe(
        colorNormalizado(NIVELES[nivel].vivo, "backgroundColor"),
      );
      // El riesgo se redondea: en una fila no cabe un decimal y tampoco aporta.
      expect(marca.raiz.querySelector(".riesgo")?.textContent).toBe("61");
    }
  });

  it("los_limpio_llevan_una_marca_discreta_y_sin_numero", () => {
    const marca = crearMarca(veredicto("limpio", 12));
    const punto = marca.raiz.querySelector(".punto") as HTMLElement;

    // Cuarenta y cinco puntos verdes con su numero al lado son ruido y le
    // ensenan al usuario a ignorar la columna. Pero algo tiene que quedar: la
    // ausencia de marca significa "Tero todavia no lo miro", no "esta bien".
    expect(punto).not.toBeNull();
    expect(punto.classList.contains("discreto")).toBe(true);
    expect(marca.raiz.querySelector(".riesgo")).toBeNull();
    expect(punto.style.backgroundColor).toBe(
      colorNormalizado(NIVELES.limpio.vivo, "backgroundColor"),
    );
  });

  it("el_tooltip_dice_la_consigna_y_que_la_lectura_es_preliminar", () => {
    const marca = crearMarca(veredicto("riesgoso", 68));
    const titulo = marca.host.getAttribute("title") ?? "";

    expect(titulo).toContain("Riesgoso");
    expect(titulo).toContain("68/100");
    expect(titulo).toContain("Llamá por teléfono para confirmar antes de hacer nada.");
    // La honestidad del producto: menos texto analizado, menos promesa.
    expect(titulo).toContain("preliminar");
    expect(titulo).toContain("Al abrir el correo");
    expect(tooltipDeMarca(veredicto("riesgoso", 68))).toBe(titulo);
  });

  it("se_monta_junto_al_asunto_sin_tocar_los_extremos_de_la_fila", () => {
    const fila = filaDePrueba();
    const marca = montarMarca(fila, veredicto("critico", 91));

    expect(marca).not.toBeNull();
    const host = fila.querySelector(".tero-marca") as HTMLElement;
    expect(host).not.toBeNull();

    // Pegada al asunto: ni en la celda de la casilla/estrella (primera) ni en la
    // de la hora (ultima), que es la que Gmail reemplaza por los botones de
    // archivar y borrar al pasar el mouse.
    expect(host.nextElementSibling?.className).toBe("bog");
    const celdas = Array.from(fila.querySelectorAll("td"));
    expect(celdas[0].contains(host)).toBe(false);
    expect(celdas[celdas.length - 1].contains(host)).toBe(false);

    // Informacion redundante con el asunto: no la leen los lectores de pantalla.
    expect(host.getAttribute("aria-hidden")).toBe("true");
  });

  it("montar_dos_veces_reemplaza_la_marca_en_lugar_de_acumularla", () => {
    const fila = filaDePrueba();
    montarMarca(fila, veredicto("sospechoso", 40));
    montarMarca(fila, veredicto("critico", 95));

    expect(fila.querySelectorAll(".tero-marca")).toHaveLength(1);
    expect(fila.querySelector(".tero-marca")?.getAttribute("title")).toContain("95/100");

    // Y apagar el interruptor limpia lo pintado.
    quitarMarcas(document);
    expect(document.querySelectorAll(".tero-marca")).toHaveLength(0);
  });

  it("no_lanza_ante_datos_invalidos", () => {
    // Un risk que no es numero o un level desconocido no pueden tumbar la fila:
    // la marca degrada al estilo por defecto y sigue.
    const roto = { id: "x", risk: NaN, level: "??" as NivelDeRiesgo, consigna: "", triggered_layers: [], preliminar: true };
    expect(() => crearMarca(roto)).not.toThrow();
    expect(crearMarca(roto).raiz.querySelector(".riesgo")?.textContent).toBe("0");

    const suelto = document.createElement("div");
    expect(montarMarca(suelto, veredicto("limpio", 5))).not.toBeNull();
    expect(quitarMarcas(null)).toBeUndefined();
  });
});
