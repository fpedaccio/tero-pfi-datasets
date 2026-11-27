// Tests del parser sobre fixtures del DOM de Gmail.
//
// El parser es la pieza mas fragil de la extension -Gmail cambia su markup sin
// aviso- y su contrato es doble: extraer bien sobre la estructura conocida y
// devolver null sin lanzar sobre cualquier otra.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  claveDeTarjeta,
  extraerCasillaPropia,
  extraerCuerpo,
  extraerDatosDeTarjeta,
  extraerRemitente,
  extraerTarjetas,
  LIMITE_DE_CUERPO,
} from "../src/gmail/parser";

function cargarFixture(nombre: string): Document {
  // Bajo el entorno jsdom, vitest reescribe import.meta.url a una URL http:
  // se resuelve contra la raiz del proyecto (el cwd de vitest) en su lugar.
  const html = readFileSync(join(process.cwd(), "tests", "fixtures", nombre), "utf-8");
  document.body.innerHTML = html;
  return document;
}

describe("parser de Gmail", () => {
  it("extrae_remitente_con_nombre_y_direccion", () => {
    const documento = cargarFixture("mensaje_simple.html");
    const tarjeta = extraerTarjetas(documento)[0];

    expect(extraerRemitente(tarjeta)).toBe("Marisa Lopez <marisa.lopez@quimicadelsur.com.ar>");
    // La clave de cache prefiere data-legacy-message-id.
    expect(claveDeTarjeta(tarjeta)).toBe("18c9a1b2c3d4e5f6");

    const datos = extraerDatosDeTarjeta(tarjeta, documento);
    expect(datos).not.toBeNull();
    expect(datos!.asunto).toBe("Factura del mes de julio");
    expect(datos!.cuerpo).toContain("factura de julio");
  });

  it("extrae_cuerpo_sin_el_historial_citado", () => {
    const documento = cargarFixture("mensaje_con_citas.html");
    const tarjeta = extraerTarjetas(documento)[0];

    const cuerpo = extraerCuerpo(tarjeta);
    expect(cuerpo).not.toBeNull();
    expect(cuerpo).toContain("CBU nuevo");
    // Nada del div.gmail_quote ni de los blockquote puede viajar al analisis.
    expect(cuerpo).not.toContain("como siempre transferimos");
    expect(cuerpo).not.toContain("Texto anidado");
    expect(cuerpo!.length).toBeLessThanOrEqual(LIMITE_DE_CUERPO);
  });

  it("devuelve_null_ante_dom_desconocido_sin_lanzar", () => {
    const suelto = document.createElement("div");
    suelto.innerHTML = "<p>un div cualquiera sin la estructura de Gmail</p>";

    expect(extraerRemitente(suelto)).toBeNull();
    expect(extraerCuerpo(suelto)).toBeNull();
    expect(claveDeTarjeta(suelto)).toBeNull();
    expect(extraerDatosDeTarjeta(suelto, document)).toBeNull();

    // Ni siquiera un argumento invalido puede hacer lanzar al parser.
    expect(extraerRemitente(null)).toBeNull();
    expect(extraerCuerpo(undefined)).toBeNull();
    expect(extraerCasillaPropia(null)).toBeNull();
    expect(extraerTarjetas(null)).toEqual([]);

    // Tarjeta con data-message-id pero sin remitente ni cuerpo: null, no basura.
    document.body.innerHTML = '<div role="main"><div data-message-id="x"></div></div>';
    const rota = extraerTarjetas(document)[0];
    expect(extraerDatosDeTarjeta(rota, document)).toBeNull();
  });

  it("extrae_todas_las_tarjetas_de_un_hilo", () => {
    const documento = cargarFixture("hilo_multiple.html");
    const tarjetas = extraerTarjetas(documento);

    expect(tarjetas).toHaveLength(3);
    expect(tarjetas.map((tarjeta) => claveDeTarjeta(tarjeta))).toEqual([
      "18c9a1b2c3d51001",
      "18c9a1b2c3d51002",
      "18c9a1b2c3d51003",
    ]);
    // Cada tarjeta se lee de forma independiente, con su propio remitente.
    expect(extraerRemitente(tarjetas[1])).toBe("Carla Bianchi <carla.bianchi@gmail.com>");
  });

  it("detecta_la_casilla_propia_desde_el_enlace_de_cuenta", () => {
    const documento = cargarFixture("mensaje_simple.html");
    expect(extraerCasillaPropia(documento)).toBe("carla.bianchi@gmail.com");
  });

  it("lee_un_remitente_con_dominio_homografico_en_cirilico", () => {
    // La regresion que este test fija es la peor que tuvo el producto: la
    // expresion del correo aceptaba solo ASCII, asi que un dominio escrito con
    // una "a" cirilica no coincidia, el parser devolvia null y content.ts
    // omitia la tarjeta en silencio. El unico correo de la bandeja que se abria
    // sin banner era justo el ataque homografico, que es el que Tero existe
    // para detectar.
    //
    // La "a" de "andina" de aca abajo es U+0430, no U+0061.
    const cirilico = "martin.bilbao@\u0430ndina.com.ar";
    expect(cirilico).not.toBe("martin.bilbao@andina.com.ar");

    document.body.innerHTML = `
      <div role="main">
        <div data-message-id="homografo">
          <span email="${cirilico}" name="Martín Bilbao">Martín Bilbao</span>
          <div class="a3s">Necesito que autorices el pago antes del cierre.</div>
        </div>
      </div>`;

    const tarjeta = extraerTarjetas(document)[0];
    expect(extraerRemitente(tarjeta)).toBe(`Martín Bilbao <${cirilico}>`);

    // Y la tarjeta entera se arma: sin esto el banner no llega a dibujarse.
    const datos = extraerDatosDeTarjeta(tarjeta, document);
    expect(datos).not.toBeNull();
    expect(datos?.remitente).toContain(cirilico);
  });

  it("sigue_rechazando_lo_que_no_es_una_direccion", () => {
    // Abrir la expresion a Unicode no puede volverla permisiva: un texto suelto
    // sin arroba, o con arroba pero sin punto, no es una direccion.
    document.body.innerHTML = `
      <div role="main">
        <div data-message-id="basura">
          <span email="no-es-un-correo" name="Nadie">Nadie</span>
        </div>
      </div>`;
    expect(extraerRemitente(extraerTarjetas(document)[0])).toBeNull();
  });
});
