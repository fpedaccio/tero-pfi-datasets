// Las tipografias de la marca, dentro de Gmail.
//
// Hasta ahora el banner nombraba "Bricolage Grotesque" y "Work Sans" y no las
// traia: si el usuario no las tenia instaladas -o sea, casi siempre-, Gmail
// caia a la fuente del sistema. La extension es la superficie que el empleado
// ve todos los dias, mucho mas seguido que el panel, asi que era justo la
// pantalla donde la marca no se estaba aplicando.
//
// El comentario que justificaba no empaquetarlas decia que cargar fuentes
// propias "agregaria pedidos de red desde el content script, que es justo lo
// que el modelo de privacidad promete que no pasa". Eso vale para una CDN -un
// `fonts.googleapis.com` le contaria a Google, en cada correo abierto, que el
// usuario abrio un correo- pero no para un archivo del propio paquete: una URL
// `chrome-extension://` la resuelve Chrome contra el disco. No hay servidor, no
// sale un byte de la maquina y no hay nada que registrar. La promesa queda
// intacta.
//
// Se cargan con la API FontFace y no con una regla `@font-face` adentro del
// Shadow DOM porque Chrome ignora las declaraciones de fuente dentro de una
// raiz de sombra: la fuente tiene que estar en el documento. Eso obliga a
// tocar el documento de Gmail, que es la unica concesion de todo el archivo, y
// por eso los nombres son **propios** -"Tero Display" y "Tero Texto"- y no los
// de las familias reales: asi, si Gmail algun dia usara Work Sans para algo
// suyo, lo nuestro no se le encima.

const FAMILIAS = [
  { nombre: "Tero Display", archivo: "fuentes/BricolageGrotesque-Variable.woff2" },
  { nombre: "Tero Texto", archivo: "fuentes/WorkSans-Variable.woff2" },
] as const;

let pedido: Promise<void> | null = null;

/** Deja las dos fuentes disponibles en el documento. Idempotente: se puede
 * llamar en cada tarjeta y carga una sola vez. */
export function asegurarFuentes(): Promise<void> {
  if (pedido) return pedido;

  pedido = (async () => {
    // Todo esto es mejor-si-se-puede: si algo falla, el banner se dibuja igual
    // con la fuente del sistema. Una tipografia nunca puede ser el motivo de
    // que una alerta de fraude no aparezca.
    try {
      if (typeof FontFace === "undefined" || !document.fonts) return;

      await Promise.all(
        FAMILIAS.map(async ({ nombre, archivo }) => {
          const url = chrome.runtime.getURL(archivo);
          // Los dos archivos son variables, asi que un solo FontFace cubre
          // todos los pesos: sin el rango, Chrome sintetiza la negrita
          // deformando la redonda y el resultado se nota en los titulos.
          const fuente = new FontFace(nombre, `url(${url}) format("woff2")`, {
            weight: "100 900",
            display: "swap",
          });
          await fuente.load();
          document.fonts.add(fuente);
        }),
      );
    } catch (error) {
      console.warn("[tero] no se pudieron cargar las fuentes de marca", error);
    }
  })();

  return pedido;
}
