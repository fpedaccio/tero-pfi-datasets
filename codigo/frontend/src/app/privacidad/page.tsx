"use client";

// Vista de privacidad: original y anonimizado lado a lado.
//
// Es la demostracion visual de la primera garantia de la Seccion 3.4 del informe.
// La columna derecha es literalmente el unico texto que puede abandonar el
// perimetro del cliente, y las diferencias resaltadas hacen evidente que dato se
// enmascaro y que dato -a proposito- no.
//
// La pantalla es de **administrador**: para comparar hay que mostrar el original,
// y el original es el correo de otra persona. Cuando la politica de la empresa no
// es "completo", cada consulta queda asentada en la auditoria igual que un
// break-glass, aunque la vista no lo pida a mano.
//
// En pantalla ya no se dice "marcador" sino "etiqueta": ninguno de los tres
// perfiles de usuario reconocia la palabra. El codigo y la API siguen diciendo
// `marker` / `markers`, asi que los dos vocabularios conviven a proposito y no
// hay que "corregir" uno con el otro.
//
// El orden tambien cambio: la tarjeta que explica la anonimizacion esta abajo y
// no arriba. El argumento de esta pantalla es visual -ver los dos textos uno al
// lado del otro convence en dos segundos-, y antes habia que atravesar dos
// parrafos de teoria para llegar a el. La tarjeta quedo fuera del bloque
// condicionado por `vista` para que siga apareciendo cuando todavia no hay
// comparacion cargada: moverla adentro habria cambiado cuando se ve.

import { useCallback, useEffect, useState } from "react";
import { SoloRol } from "@/components/Permiso";
import { useSesion } from "@/components/SesionProvider";
import {
  Aviso,
  Cargando,
  Contenido,
  Encabezado,
  Etiqueta,
  Selector,
  Tarjeta,
} from "@/components/ui";
import { api } from "@/lib/api";
import { fechaCorta } from "@/lib/riesgo";
import type { MessageSummary, PrivacyView } from "@/lib/types";

const MARCADOR_RE = /\[[A-Z_]+_\d+\]/g;

/**
 * Los dos paneles de texto del correo.
 *
 * El texto de un correo es el caso mas puro de **dato literal**: no es algo que
 * la plataforma dedujo, es exactamente lo que llego. Por eso los dos paneles van
 * en monoespaciada y esquina dura (`.dato`, `rounded-dato`) sobre superficie
 * hundida, y no en la tipografia de interfaz con la esquina blanda que usa todo
 * lo interpretado. Es la regla que ordena el sistema entero, y esta pantalla es
 * donde tiene que verse de un vistazo.
 */
function PanelDeTexto({ children }: { children: React.ReactNode }) {
  return (
    <pre className="dato max-h-[30rem] overflow-auto whitespace-pre-wrap break-words rounded-dato bg-panel-alto p-4 leading-relaxed text-tinta">
      {children}
    </pre>
  );
}

/** Resalta los marcadores de anonimizacion dentro del texto. */
function TextoConMarcadores({ texto }: { texto: string }) {
  const partes: React.ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  const regex = new RegExp(MARCADOR_RE);

  while ((match = regex.exec(texto)) !== null) {
    if (match.index > cursor) {
      partes.push(texto.slice(cursor, match.index));
    }
    partes.push(
      // La etiqueta tambien es literal -es el texto que efectivamente sale-,
      // asi que conserva la esquina dura. Va en Celeste Pampa y no en el verde
      // de "limpio": el verde es el nivel mas bajo de la escala de riesgo, y
      // una etiqueta de anonimizacion no es un veredicto sobre el correo sino
      // la marca de que ahi habia un dato y ya no esta. Es exactamente lo que
      // el manual reserva para el celeste: clasifica sin opinar.
      <mark
        key={`${match.index}-${match[0]}`}
        className="rounded-dato bg-pampa/35 px-1 font-semibold text-pampa-texto"
      >
        {match[0]}
      </mark>,
    );
    cursor = match.index + match[0].length;
  }
  if (cursor < texto.length) partes.push(texto.slice(cursor));

  return <PanelDeTexto>{partes}</PanelDeTexto>;
}

export default function PrivacidadPage() {
  return (
    <SoloRol minimo="administrador" titulo="Privacidad">
      <Privacidad />
    </SoloRol>
  );
}

function Privacidad() {
  const { tenantId } = useSesion();
  const [mensajes, setMensajes] = useState<MessageSummary[]>([]);
  const [seleccionado, setSeleccionado] = useState<number | null>(null);
  const [vista, setVista] = useState<PrivacyView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    let cancelado = false;
    async function cargar() {
      if (!tenantId) return;
      setCargando(true);
      try {
        const inbox = await api.inbox();
        if (cancelado) return;
        setMensajes(inbox.messages);
        // Se abre por defecto el primero que tenga PII: es el que hace visible
        // la garantia, y abrir uno sin PII daria la impresion de que no funciona.
        const conPii = inbox.messages.find(
          (m) => m.level && m.level !== "limpio",
        );
        setSeleccionado((conPii ?? inbox.messages[0])?.id ?? null);
        setError(null);
      } catch (exception) {
        if (!cancelado) {
          setError(exception instanceof Error ? exception.message : "Error desconocido");
        }
      } finally {
        if (!cancelado) setCargando(false);
      }
    }
    cargar();
    return () => {
      cancelado = true;
    };
  }, [tenantId]);

  const cargarVista = useCallback(async () => {
    if (!tenantId || seleccionado === null) return;
    try {
      setVista(await api.privacy(seleccionado));
      setError(null);
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Error desconocido");
    }
  }, [tenantId, seleccionado]);

  useEffect(() => {
    cargarVista();
  }, [cargarVista]);

  if (cargando && mensajes.length === 0) return <Cargando />;

  return (
    <>
      <Encabezado
        titulo="Privacidad"
        descripcion="Qué ve Tero y qué podría salir de tu empresa"
      />

      <Contenido className="space-y-5">
        {error && <Aviso texto={error} tono="error" />}

        <Tarjeta>
          {/* Bajo politica restringida la bandeja llega sin asunto, asi que la
              lista se rotula con lo que si se ve: el remitente y la fecha. Sin
              esto, media lista eran opciones en blanco. */}
          <Selector
            etiqueta="Correo a comparar"
            valor={seleccionado === null ? "" : String(seleccionado)}
            onChange={(valor) => setSeleccionado(Number(valor))}
            opciones={mensajes.map((mensaje) => ({
              valor: String(mensaje.id),
              etiqueta: `${mensaje.subject || "(asunto no visible)"} · ${
                mensaje.sender_email
              } · ${fechaCorta(mensaje.received_at)}`,
            }))}
            ayuda="Abrimos uno que tenga datos personales: es donde se ve mejor."
          />

          {vista && (
            <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-borde-suave pt-4">
              {/* Rotula una fila de cifras: texto normal de 12 px en
                  tinta-tenue, no un antetitulo. */}
              <p className="text-[12px] text-tinta-tenue">Lo que tapamos en este correo</p>
              <div className="flex flex-wrap items-center gap-2">
                {Object.keys(vista.pii_counts).length > 0 ? (
                  Object.entries(vista.pii_counts).map(([tipo, cantidad]) => (
                    // Celeste y no verde: el recuento de lo que se tapo es la
                    // misma informacion que las etiquetas del texto de abajo y
                    // tiene que leerse igual. Ademas el verde es el nivel mas
                    // bajo de la escala de riesgo y esto no es un veredicto.
                    <Etiqueta key={tipo} tono="dato">
                      <span className="dato text-[12px]">{tipo}</span>
                      <span className="cifra">×{cantidad}</span>
                    </Etiqueta>
                  ))
                ) : (
                  <span className="text-[13px] text-tinta-tenue">
                    Este correo no tenía datos personales para tapar.
                  </span>
                )}
              </div>
              {vista.reconstructible && (
                <span className="ml-auto text-[12.5px] text-tinta-tenue">
                  <span className="cifra">{vista.markers.length}</span> etiquetas que sólo
                  se pueden reconstruir acá adentro
                </span>
              )}
            </div>
          )}
        </Tarjeta>

        {vista && (
          <>
            {/* Escalera en el par de paneles: la comparacion es lo que la
                pantalla viene a demostrar y aparece recien cuando hay un correo
                cargado, asi que entra en vez de estar ahi de golpe. Primero el
                original y despues el tapado, que es el orden en que se lee el
                argumento. El bloque no se vuelve a montar al cambiar de correo
                en el selector -solo cambia su contenido-, de modo que la
                animacion corre una sola vez y nada se mueve alrededor del
                selector mientras se lo esta operando. */}
            <div className="escalera grid gap-4 lg:grid-cols-2">
              <Tarjeta
                titulo="Original"
                descripcion="Lo que llegó a la casilla, sin tocar."
                pie="Se queda acá adentro. Nunca sale."
              >
                <PanelDeTexto>{vista.original}</PanelDeTexto>
              </Tarjeta>

              {/* La columna de la derecha es la que importa: es lo unico que
                  sale de la empresa, y es el argumento de venta del producto.
                  Pasa de distinguirse por el contorno a distinguirse por la
                  superficie, que es como se separan las tarjetas acá, y asi se
                  ve cual es cual de reojo y no mirando los bordes. Celeste
                  Pampa y no un tono de riesgo: lo que sale es distinto, no
                  peligroso, y en la pantalla que promete que nada se filtra un
                  ambar diria exactamente lo contrario. Solo la tapada lleva
                  tono; el original queda en papel para que se distingan entre
                  si. */}
              <Tarjeta
                tono="pampa"
                titulo="Con los datos tapados"
                descripcion="El mismo texto, con cada dato personal reemplazado por una etiqueta."
                pie="Sólo esto saldría si hiciera falta consultar una IA externa."
              >
                <TextoConMarcadores texto={vista.anonymized} />
              </Tarjeta>
            </div>

            {/* Aca se dibujaba `vista.note`, que el backend arma asi: "Los
                datos sensibles se reemplazaron por marcadores antes de
                cualquier inferencia. La correspondencia queda cifrada con una
                clave derivada de este tenant...". Dos problemas: dice en jerga
                -"inferencia", "tenant"- lo mismo que la tarjeta "Que sale de
                aca y que no" dice tres bloques mas abajo en castellano, y
                aparecia suelto entre dos tarjetas, sin titulo ni caja, donde
                nadie lo iba a leer.
                No se toco el backend: el campo sigue viajando en la respuesta,
                solo que la pantalla ya no lo dibuja. */}

            <Tarjeta tono="arena" titulo="Por qué no tapamos todo">
              <p className="text-[14px] leading-relaxed text-tinta-suave">
                Tapamos los nombres de tus contactos, no toda palabra con mayúscula. Si
                &ldquo;Banco Nación&rdquo; se volviera una etiqueta, Tero perdería el
                indicio de que el correo se hace pasar por un banco.
              </p>
            </Tarjeta>
          </>
        )}

        {/* Arena para las dos tarjetas que explican y no se operan -esta y la
            de arriba-: separan la lectura de la comparacion sin usar un color
            que signifique riesgo, que en esta pantalla seria un contrasentido.
            Va al final y no al principio porque el argumento de la pantalla es
            la comparacion misma; la teoria se lee despues, si se quiere. Las
            dos pasan del fondo escrito a mano al tono de la pieza, que es el
            mismo Arena dicho una sola vez y en un solo lugar. */}
        <Tarjeta tono="arena" titulo="Qué sale de acá y qué no">
          <p className="text-[14px] leading-relaxed text-tinta-suave">
            Antes de analizar nada, Tero reemplaza cada dato personal por{" "}
            <strong className="font-semibold text-tinta">una etiqueta</strong>: deja
            constancia de que el dato estaba, pero esconde su valor. La tabla que las
            relaciona con los valores reales queda cifrada con una clave de tu empresa,
            así que sólo se reconstruye acá adentro.
          </p>
          <p className="mt-3 text-[14px] leading-relaxed text-tinta-suave">
            Los CUIT y los CBU se verifican de verdad, no sólo por la pinta: un número de
            remito de once dígitos no es un CUIT.
          </p>
          {/* El como se validan no se tira: a un lector tecnico es justamente el
              dato que vuelve creible la promesa, y esconderlo no cuesta nada.
              Mismo patron de desplegable que usa Ajustes. */}
          <details className="mt-3">
            <summary className="cursor-pointer text-[12.5px] text-tinta-tenue transition-colors hover:text-tinta-suave rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
              Para el técnico
            </summary>
            <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-tenue">
              CUIT y CBU se validan por dígito verificador y las tarjetas por Luhn, no
              sólo por su forma.
            </p>
          </details>
        </Tarjeta>
      </Contenido>
    </>
  );
}
