// Tests del parser de la VISTA DE LISTA del buzon.
//
// Van aparte de parser.test.ts porque prueban otra cosa. Los del mensaje abierto
// verifican que se lea bien un DOM con atributos semanticos; estos verifican que
// se lea un DOM que casi no tiene ninguno, y sobre todo que cada camino de
// fallback funcione: la fixture tiene una fila por camino (ver su comentario).
//
// Son la unica red de contencion de este bloque: los selectores de la lista no
// se pudieron calibrar contra un Gmail real. Si Gmail cambia el markup, estos
// tests van a seguir pasando y la extension va a dejar de marcar; el sintoma en
// produccion es el console.warn("[tero] ...") que documenta el README.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  claveDeFila,
  extraerAsuntoDeFila,
  extraerDatosDeFila,
  extraerFilas,
  extraerFragmentoDeFila,
  extraerHoraDeFila,
  extraerRemitenteDeFila,
  LIMITE_DE_FRAGMENTO,
} from "../src/gmail/parser";

function cargarFixture(nombre: string): Document {
  const html = readFileSync(join(process.cwd(), "tests", "fixtures", nombre), "utf-8");
  document.body.innerHTML = html;
  return document;
}

describe("parser de la lista del buzon", () => {
  it("extrae_remitente_asunto_y_fragmento_de_una_fila_completa", () => {
    const documento = cargarFixture("lista_buzon.html");
    const filas = extraerFilas(documento);

    // Seis tr.zA, incluido el separador de seccion: filtrar lo que no es un
    // correo es trabajo de extraerDatosDeFila, no de extraerFilas.
    expect(filas).toHaveLength(6);

    const primera = filas[0];
    expect(extraerRemitenteDeFila(primera)).toBe(
      "Marisa Lopez <marisa.lopez@quimicadelsur.com.ar>",
    );
    expect(extraerAsuntoDeFila(primera)).toBe("Factura del mes de julio");
    // El " - " con el que Gmail separa el fragmento del asunto no viaja.
    expect(extraerFragmentoDeFila(primera)).toBe(
      "Hola Carla, te paso la factura de julio como todos los meses.",
    );
    expect(extraerHoraDeFila(primera)).toBe("mié, 6 ago 2026, 9:41");

    const datos = extraerDatosDeFila(primera);
    expect(datos).not.toBeNull();
    // Con los ids en el tr, la clave es directa: gana data-legacy-message-id.
    expect(datos!.clave).toBe("18d4f0a1b2c30001");
    expect(datos!.fragmento.length).toBeLessThanOrEqual(LIMITE_DE_FRAGMENTO);
  });

  it("manda_solo_el_nombre_visible_cuando_la_fila_no_expone_la_direccion", () => {
    const documento = cargarFixture("lista_buzon.html");
    const sinDireccion = extraerFilas(documento)[2];

    // span.yP sin atributo email: el nombre visible es todo lo que hay, y es
    // justo el vector del engano. Se manda igual.
    expect(extraerRemitenteDeFila(sinDireccion)).toBe("Banco Nación");
    const datos = extraerDatosDeFila(sinDireccion);
    expect(datos).not.toBeNull();
    expect(datos!.remitente).toBe("Banco Nación");
    expect(datos!.asunto).toBe("Verificación de tu clave de home banking");
  });

  it("cae_al_fallback_del_asunto_cuando_no_hay_span_bog_ni_fragmento", () => {
    const documento = cargarFixture("lista_buzon.html");
    const sinClases = extraerFilas(documento)[3];

    expect(extraerAsuntoDeFila(sinClases)).toBe("Recordatorio de la reunión del jueves");
    expect(extraerFragmentoDeFila(sinClases)).toBeNull();

    const datos = extraerDatosDeFila(sinClases);
    expect(datos).not.toBeNull();
    // Sin data-legacy-message-id, la clave cae a data-thread-id.
    expect(datos!.clave).toBe("thread-f:1809331592841520004");
    expect(datos!.fragmento).toBe("");
  });

  it("descarta_las_filas_que_no_son_correos", () => {
    const documento = cargarFixture("lista_buzon.html");
    const separador = extraerFilas(documento)[5];

    // El separador de seccion ("Anteriores") es un tr.zA como cualquier otro:
    // lo que lo delata es que no tiene remitente. Mandarlo al backend seria
    // ruido y pintarle una marca, una mentira.
    expect(extraerRemitenteDeFila(separador)).toBeNull();
    expect(extraerDatosDeFila(separador)).toBeNull();
  });

  it("genera_ids_estables_y_distintos_cuando_la_fila_no_trae_ninguno", () => {
    const documento = cargarFixture("lista_buzon.html");
    const filas = extraerFilas(documento);
    const derivada = filas[1];

    // Fila sin data-legacy-message-id ni data-thread-id: la clave se deriva.
    expect(derivada.hasAttribute("data-legacy-message-id")).toBe(false);
    expect(derivada.hasAttribute("data-thread-id")).toBe(false);

    const clave = claveDeFila(derivada);
    expect(clave).not.toBeNull();
    expect(clave).toMatch(/^fila:[0-9a-f]{8}$/);

    // Estable: la misma fila leida de nuevo -y el mismo HTML recargado- dan la
    // misma clave. Sin esto el cache de sesion no serviria para nada.
    expect(claveDeFila(derivada)).toBe(clave);
    const recargado = cargarFixture("lista_buzon.html");
    expect(claveDeFila(extraerFilas(recargado)[1])).toBe(clave);

    // Y distinta de la de las otras filas de la misma pantalla.
    const claves = extraerFilas(recargado).map((fila) => claveDeFila(fila));
    const unicas = new Set(claves.filter((valor) => valor !== null));
    expect(unicas.size).toBe(claves.filter((valor) => valor !== null).length);
  });

  it("usa_el_id_del_span_hijo_cuando_el_tr_no_trae_ninguno", () => {
    // El caso del Gmail real (fila 5 de la fixture): el tr no lleva ningun id
    // del correo, pero un span hijo lleva el del hilo y el del ultimo mensaje.
    // Antes de calibrar contra un buzon real, esta fila caia en la huella.
    const documento = cargarFixture("lista_buzon.html");
    const real = extraerFilas(documento)[4];

    expect(real.hasAttribute("data-legacy-message-id")).toBe(false);
    expect(real.hasAttribute("data-thread-id")).toBe(false);

    const clave = claveDeFila(real);
    expect(clave).toBe("18d4f0a1b2c30006ff");
    expect(clave).not.toMatch(/^fila:/);
  });

  it("prefiere_el_id_del_ultimo_mensaje_sobre_el_del_hilo", () => {
    // Un mensaje nuevo en el hilo deja el id de hilo igual y mueve el del
    // ultimo mensaje. Si la clave fuera la del hilo, el cache devolveria el
    // veredicto del mensaje viejo para una fila que ya muestra otro contenido.
    document.body.innerHTML = `
      <div role="main"><table><tbody>
        <tr class="zA">
          <td class="yX xY"><span class="zF" email="a@b.com" name="A B">A B</span></td>
          <td class="xY a4W">
            <span class="bog">Asunto</span><span class="y2"> - frag</span>
            <span data-legacy-thread-id="hilo-1" data-legacy-last-message-id="msg-1"></span>
          </td>
          <td class="xW xY"><span title="vie, 24 oct 2026, 15:52">15:52</span></td>
        </tr>
      </tbody></table></div>`;
    expect(claveDeFila(extraerFilas(document)[0])).toBe("msg-1");

    document.body.innerHTML = document.body.innerHTML.replace('"msg-1"', '"msg-2"');
    expect(claveDeFila(extraerFilas(document)[0])).toBe("msg-2");
  });

  it("la_clave_derivada_no_depende_del_texto_que_gmail_reescribe", () => {
    // El texto visible de la hora envejece solo: hoy "9:41", en tres dias
    // "6 ago". Si entrara en la huella, la clave de la misma fila cambiaria de
    // un dia para el otro y el cache nunca acertaria. Se usa el title, que trae
    // la fecha completa y no se mueve.
    document.body.innerHTML = `
      <div role="main"><table><tbody>
        <tr class="zA">
          <td class="yX xY"><span class="zF" email="a@b.com" name="A B">A B</span></td>
          <td class="xY a4W"><span class="bog">Asunto</span><span class="y2"> - frag</span></td>
          <td class="xW xY"><span title="mié, 6 ago 2026, 9:41">9:41</span></td>
        </tr>
      </tbody></table></div>`;
    const antes = claveDeFila(extraerFilas(document)[0]);

    document.body.innerHTML = document.body.innerHTML.replace(">9:41<", ">6 ago<");
    const despues = claveDeFila(extraerFilas(document)[0]);

    expect(antes).toBe(despues);
  });

  it("devuelve_null_ante_dom_desconocido_sin_lanzar", () => {
    const suelto = document.createElement("tr");
    suelto.innerHTML = "<td>una fila cualquiera sin la estructura de Gmail</td>";

    expect(extraerRemitenteDeFila(suelto)).toBeNull();
    expect(extraerFragmentoDeFila(suelto)).toBeNull();
    expect(extraerDatosDeFila(suelto)).toBeNull();

    // Ni un argumento invalido puede hacer lanzar al parser de filas.
    expect(extraerRemitenteDeFila(null)).toBeNull();
    expect(extraerAsuntoDeFila(undefined)).toBeNull();
    expect(extraerFragmentoDeFila(null)).toBeNull();
    expect(extraerHoraDeFila(undefined)).toBeNull();
    expect(claveDeFila(null)).toBeNull();
    expect(extraerDatosDeFila(undefined)).toBeNull();
    expect(extraerFilas(null)).toEqual([]);

    // Sin div[role="main"] no hay lista que leer, aunque el DOM tenga filas.
    document.body.innerHTML = '<table><tbody><tr class="zA"><td>hola</td></tr></tbody></table>';
    expect(extraerFilas(document)).toEqual([]);

    // Fila vacia dentro de main: null, no basura.
    document.body.innerHTML = '<div role="main"><table><tbody><tr class="zA"></tr></tbody></table></div>';
    expect(extraerDatosDeFila(extraerFilas(document)[0])).toBeNull();
  });

  it("usa_el_fallback_de_filas_cuando_no_hay_tr_zA", () => {
    // Gmail podria dejar de usar la clase zA. Mientras las filas sigan siendo
    // tr[role="row"] con los datos adentro, la extension sigue marcando.
    document.body.innerHTML = `
      <div role="main"><table><tbody>
        <tr role="row" data-legacy-message-id="18d4f0a1b2c39999">
          <td class="yX xY">
            <span email="soporte@banco-nacion-ar.com" name="Soporte">Soporte</span>
          </td>
          <td class="xY a4W">
            <span class="bog">Su cuenta será suspendida</span>
            <span class="y2"> - Confirmá tus datos en las próximas 24 horas.</span>
          </td>
        </tr>
      </tbody></table></div>`;

    const filas = extraerFilas(document);
    expect(filas).toHaveLength(1);
    const datos = extraerDatosDeFila(filas[0]);
    expect(datos).toEqual({
      clave: "18d4f0a1b2c39999",
      remitente: "Soporte <soporte@banco-nacion-ar.com>",
      asunto: "Su cuenta será suspendida",
      fragmento: "Confirmá tus datos en las próximas 24 horas.",
    });
  });
});
