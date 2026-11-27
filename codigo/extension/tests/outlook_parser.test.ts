// Tests del parser de Outlook en la Web y de la plataforma que lo envuelve.
//
// Mismo contrato que el de Gmail: extraer bien sobre la estructura conocida y
// devolver null sin lanzar sobre cualquier otra. Mismo limite tambien: las
// fixtures reproducen el patron conocido de Outlook, no una captura real. Si
// Microsoft cambia el markup, estos tests siguen pasando y la extension deja de
// pintar; el sintoma en produccion es el console.warn("[tero] ...") del README.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { GMAIL } from "../src/gmail/plataforma";
import { iniciarObservador } from "../src/observador";
import {
  claveDeFila,
  claveDeTarjeta,
  extraerAsunto,
  extraerCasillaPropia,
  extraerCuerpo,
  extraerDatosDeFila,
  extraerDatosDeTarjeta,
  extraerFilas,
  extraerHoraDeFila,
  extraerRegionPrincipal,
  extraerRemitenteDeTarjeta,
  extraerTarjetas,
  tarjetaDeCuerpo,
} from "../src/outlook/parser";
import { OUTLOOK } from "../src/outlook/plataforma";
import { elegirPlataforma } from "../src/plataforma";
import { montarBanner } from "../src/ui/banner";
import { montarMarca } from "../src/ui/marca";
import type { AnalyzeLoteItemOut } from "../src/comun/tipos";

function cargarFixture(nombre: string): Document {
  const html = readFileSync(join(process.cwd(), "tests", "fixtures", nombre), "utf-8");
  document.body.innerHTML = html;
  return document;
}

const VEREDICTO: AnalyzeLoteItemOut = {
  id: "x",
  risk: 91,
  level: "critico",
  consigna: "No actuar.",
  triggered_layers: [3, 5],
  preliminar: true,
};

describe("eleccion de plataforma", () => {
  it("elige_por_host_y_no_actua_fuera_de_las_casillas_soportadas", () => {
    expect(elegirPlataforma("mail.google.com")).toBe(GMAIL);
    for (const host of [
      "outlook.live.com",
      "outlook.office.com",
      "outlook.office365.com",
      "outlook.cloud.microsoft",
      "OUTLOOK.LIVE.COM",
    ]) {
      expect(elegirPlataforma(host)).toBe(OUTLOOK);
    }
    expect(elegirPlataforma("outlook.com.evil.example")).toBeNull();
    expect(elegirPlataforma("")).toBeNull();
  });

  it("gmail_sigue_igual_detras_de_la_plataforma", () => {
    // El observador ya no tiene selectores propios: en Gmail tiene que seguir
    // encontrando las tarjetas div[data-message-id] y el banner, yendo antes
    // del div.a3s.
    const documento = cargarFixture("mensaje_simple.html");
    const encontradas: Element[] = [];
    iniciarObservador({
      plataforma: GMAIL,
      raiz: documento,
      alEncontrarTarjeta: (tarjeta) => encontradas.push(tarjeta),
    })();
    expect(encontradas.length).toBeGreaterThan(0);
    const banner = montarBanner(encontradas[0], GMAIL);
    expect(banner!.host.nextElementSibling?.classList.contains("a3s")).toBe(true);
  });
});

describe("parser de Outlook: mensaje abierto", () => {
  it("lee_remitente_asunto_y_cuerpo_del_mensaje_expandido", () => {
    const documento = cargarFixture("outlook_mensaje.html");
    const tarjetas = extraerTarjetas(documento);

    // Dos mensajes en el hilo, pero solo uno expandido: el colapsado no tiene
    // cuerpo y no es una tarjeta.
    expect(tarjetas).toHaveLength(1);
    const datos = extraerDatosDeTarjeta(tarjetas[0], documento);
    expect(datos).not.toBeNull();
    expect(datos!.remitente).toBe("Marisa Lopez <marisa.lopez@quimicadelsur.com.ar>");
    expect(datos!.asunto).toBe("Factura del mes de julio");
    expect(datos!.cuerpo).toContain("te paso la factura de julio");
    // Una direccion dentro del cuerpo no se confunde con el remitente.
    expect(datos!.remitente).not.toContain("otra@ejemplo.com");
    expect(datos!.clave).toMatch(/^owa:[0-9a-f]{8}$/);
  });

  it("la_clave_es_determinista", () => {
    const documento = cargarFixture("outlook_mensaje.html");
    const primera = claveDeTarjeta(extraerTarjetas(documento)[0], documento);
    const documentoDeNuevo = cargarFixture("outlook_mensaje.html");
    expect(claveDeTarjeta(extraerTarjetas(documentoDeNuevo)[0], documentoDeNuevo)).toBe(primera);
  });

  it("quita_el_historial_citado_y_lee_el_remitente_del_aria_label", () => {
    const documento = cargarFixture("outlook_mensaje_con_citas.html");
    const [tarjeta] = extraerTarjetas(documento);

    expect(extraerRemitenteDeTarjeta(tarjeta)).toBe(
      "Marisa Lopez <pagos@quimica-delsur.com.ar>",
    );
    expect(extraerAsunto(documento, tarjeta)).toBe("RE: Cambio de CBU para el pago");

    const cuerpo = extraerCuerpo(tarjeta)!;
    expect(cuerpo).toContain("Te reenvio el CBU nuevo");
    // Todo lo que viene despues de x_appendonsend es el mensaje citado.
    expect(cuerpo).not.toContain("Enviado:");
    expect(cuerpo).not.toContain("como siempre transferimos");
    expect(cuerpo).not.toContain("Cita suelta");
    // Y lo que el usuario ve no se toca: el corte se hace sobre un clon.
    expect(documento.querySelector("#x_divRplyFwdMsg")).not.toBeNull();
  });

  it("detecta_la_casilla_propia_del_control_de_cuenta", () => {
    const documento = cargarFixture("outlook_mensaje.html");
    expect(extraerCasillaPropia(documento)).toBe("carla.bianchi@andina.com.ar");
  });

  it("una_tarjeta_nunca_mezcla_dos_mensajes", () => {
    // Dos cuerpos bajo un mismo contenedor y ningun remitente propio de cada
    // uno: subir hasta el contenedor mezclaria los dos mensajes. Null.
    document.body.innerHTML = `
      <div id="conversacion">
        <span title="a@ejemplo.com">A</span>
        <div><div id="UniqueMessageBody_1">uno</div></div>
        <div><div id="UniqueMessageBody_2">dos</div></div>
      </div>`;
    const cuerpo = document.querySelector("#UniqueMessageBody_1");
    expect(tarjetaDeCuerpo(cuerpo)).toBeNull();
  });
});

describe("parser de Outlook: lista del buzon", () => {
  it("lee_la_fila_completa", () => {
    const documento = cargarFixture("outlook_lista.html");
    const filas = extraerFilas(documento);
    expect(filas).toHaveLength(4);

    const datos = extraerDatosDeFila(filas[0]);
    expect(datos).toEqual({
      clave: expect.stringMatching(/^AAQkADconv0001:[0-9a-f]{8}$/),
      remitente: "Marisa Lopez <marisa.lopez@quimicadelsur.com.ar>",
      asunto: "Factura del mes de julio",
      fragmento: "Hola Carla, te paso la factura de julio como todos los meses.",
    });
    // La hora sale del title (fecha completa), no del texto que envejece.
    expect(extraerHoraDeFila(filas[0])).toBe("mié 6/8/2026 9:41");
  });

  it("sin_data_convid_deriva_la_clave_y_toma_la_primera_linea_como_asunto", () => {
    const documento = cargarFixture("outlook_lista.html");
    const fila = extraerFilas(documento)[1];
    const datos = extraerDatosDeFila(fila);

    expect(datos).not.toBeNull();
    expect(datos!.clave).toMatch(/^owa-fila:[0-9a-f]{8}$/);
    expect(datos!.remitente).toBe("Banco Nacion <avisos@banco-nacion-seguro.com>");
    // Las iniciales del avatar (BN) no son el asunto.
    expect(datos!.asunto).toBe("Accion requerida: valide su cuenta");
    expect(datos!.fragmento).toBe("Su cuenta sera suspendida si no ingresa hoy.");
    expect(extraerHoraDeFila(fila)).toBe("2026-08-05T18:02:00");
    expect(claveDeFila(fila)).toBe(datos!.clave);
  });

  it("descarta_filas_sin_remitente_y_encabezados_de_grupo", () => {
    const documento = cargarFixture("outlook_lista.html");
    const filas = extraerFilas(documento);
    expect(extraerDatosDeFila(filas[2])).toBeNull();
    expect(extraerDatosDeFila(filas[3])).toBeNull();
  });
});

describe("parser de Outlook: DOM desconocido", () => {
  it("devuelve_null_o_vacio_sin_lanzar", () => {
    const documento = cargarFixture("outlook_desconocido.html");
    expect(extraerTarjetas(documento)).toEqual([]);
    expect(extraerFilas(documento)).toEqual([]);
    expect(extraerCasillaPropia(documento)).toBeNull();
    expect(extraerRegionPrincipal(documento)).not.toBeNull();

    expect(extraerTarjetas(null)).toEqual([]);
    expect(extraerFilas(undefined)).toEqual([]);
    expect(extraerDatosDeTarjeta(null, null)).toBeNull();
    expect(extraerDatosDeFila(null)).toBeNull();
    expect(extraerCuerpo({} as Element)).toBeNull();
    expect(extraerCasillaPropia(null)).toBeNull();
    expect(extraerRegionPrincipal(null)).toBeNull();
  });
});

describe("superficies en Outlook", () => {
  it("el_banner_se_monta_antes_del_cuerpo", () => {
    const documento = cargarFixture("outlook_mensaje.html");
    const [tarjeta] = extraerTarjetas(documento);
    const banner = montarBanner(tarjeta, OUTLOOK);

    expect(banner).not.toBeNull();
    expect(banner!.host.nextElementSibling?.id).toBe("UniqueMessageBody_1");
  });

  it("la_marca_se_monta_pegada_al_asunto_de_la_fila", () => {
    const documento = cargarFixture("outlook_lista.html");
    const fila = extraerFilas(documento)[0];
    montarMarca(fila, VEREDICTO, OUTLOOK);

    const host = fila.querySelector(".tero-marca") as HTMLElement;
    expect(host).not.toBeNull();
    expect(host.nextElementSibling?.getAttribute("title")).toBe("Factura del mes de julio");
    // Y ya montada, la marca no cambia lo que el parser lee de la fila.
    expect(extraerDatosDeFila(fila)?.asunto).toBe("Factura del mes de julio");
  });

  it("el_observador_encuentra_los_mensajes_de_outlook", () => {
    const documento = cargarFixture("outlook_mensaje.html");
    const encontradas: Element[] = [];
    const detener = iniciarObservador({
      plataforma: OUTLOOK,
      raiz: documento,
      alEncontrarTarjeta: (tarjeta) => encontradas.push(tarjeta),
    });
    detener();
    expect(encontradas).toHaveLength(1);
    expect(OUTLOOK.tieneCuerpo(encontradas[0])).toBe(true);
  });
});
