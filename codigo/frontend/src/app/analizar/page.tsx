"use client";

// Analisis en vivo: se pega un correo y se ve el veredicto al instante.
//
// Es el momento mas demostrativo de la exposicion, porque el evaluador puede
// escribir su propio correo y ver como reacciona el motor. No guarda nada: el
// mensaje se evalua y se descarta.
//
// El bloque de texto anonimizado esta abajo del veredicto a proposito: es la
// forma mas directa de mostrar la garantia de la Seccion 3.4, porque se ve el
// texto exacto que habria viajado a una inferencia remota.
//
// Los ejemplos se llamaban "BEC del gerente" y "Control negativo": nombres del
// informe, no del producto. Ahora se llaman por lo que hacen, que es lo unico
// que el que aprieta el boton puede reconocer antes de apretarlo.
//
// El asunto y el cuerpo de cada ejemplo quedan tal cual, sin tildes: son el
// correo que se analiza, no texto de la interfaz. Retocarlos cambiaria la
// entrada del motor y con ella el veredicto que la pantalla demuestra -y, de
// paso, el correo de un estafador rara vez viene bien acentuado.
//
// Los campos de esta pantalla se escriben a mano y no con las piezas de ui.tsx
// -el selector de casilla pide las casillas recien al enfocarlo-, asi que
// copian su registro en lugar de inventar uno: etiqueta de 13 px en tinta,
// control sobre papel y anillo de foco. Antes usaban un antetitulo a mano para
// rotular cada campo, que es el rotulo de una lamina, no el de un control.
//
// Copiar el registro incluye copiar **cuando se pinta**: los cuatro controles
// de aca se llenaban de velo al pasar el mouse, y los de `ui.tsx` no se pintan
// hasta recibir el foco. Era el mismo campo con dos comportamientos segun la
// pantalla. Ahora hacen las dos cosas igual: el contorno marca al pasar por
// encima y la superficie sube recien al enfocar.

import { useState } from "react";
import { useSesion } from "@/components/SesionProvider";
import {
  Aviso,
  BarraCapa,
  Boton,
  Encabezado,
  InsigniaRiesgo,
  Tarjeta,
} from "@/components/ui";
import { api } from "@/lib/api";
import { RESPALDOS, nivelStyle } from "@/lib/riesgo";
import type { AnalyzeResponse, MailboxInfo } from "@/lib/types";

interface Ejemplo {
  nombre: string;
  descripcion: string;
  sender: string;
  subject: string;
  body: string;
}

// CBU con digito verificador valido: el detector de PII lo valida de verdad, asi
// que un numero inventado al azar no seria enmascarado y el ejemplo no mostraria
// la anonimizacion funcionando.
const CBU_VALIDO = "3110001299887766554435";

const EJEMPLOS: Ejemplo[] = [
  {
    nombre: "Se hace pasar por el gerente",
    descripcion:
      "Usa el nombre del gerente desde un Gmail cualquiera, pide una transferencia y que no se lo cuentes a nadie",
    sender: "Martin Bilbao <mbilbao.direccion@gmail.com>",
    subject: "Operacion confidencial - necesito tu ayuda",
    body: `Carla, buen dia.

Estoy en una reunion con los abogados por una operacion que todavia no es publica,
asi que te pido reserva absoluta: no lo comentes con nadie del equipo.

Necesito que prepares una transferencia de $ 2.850.000,00 hoy mismo antes de las 15 h:

Titular: Consultora Lemos y Asociados
CBU: ${CBU_VALIDO}

Confirmame por este mail cuando este hecha, no me llames que estoy en reunion.

Martin`,
  },
  {
    nombre: "Proveedor con el dominio imitado",
    descripcion:
      "El dominio se diferencia en una sola letra del verdadero y pide cambiar el CBU",
    sender: "Rodolfo Ferreyra <rodolfo.ferreyra@ariiba.com.ar>",
    subject: "Actualizacion de datos bancarios - Arriba Insumos SRL",
    body: `Estimados:

Les informamos que cambiamos de entidad bancaria. Por favor actualicen nuestros
datos para las proximas ordenes de pago:

Titular: Arriba Insumos SRL
CBU nuevo: ${CBU_VALIDO}

Las facturas pendientes se abonan a esta cuenta.

Rodolfo Ferreyra
Administracion de ventas
Arriba Insumos SRL`,
  },
  {
    nombre: "Correo legítimo",
    descripcion:
      "Un proveedor conocido con un pedido de siempre: así se ve un correo que no tiene nada raro",
    sender: "Marisa Lopez <marisa.lopez@quimicadelsur.com.ar>",
    subject: "Remito 48213 - entrega programada",
    body: `Buen dia,

Confirmamos la entrega del remito 48213 para el jueves. El transporte pasa por la
manana, entre las 8 y las 11.

Cualquier cambio nos avisan.

Saludos,
Marisa Lopez
Cuentas corporativas
Quimica del Sur SA`,
  },
];

export default function AnalizarPage() {
  const { tenantId } = useSesion();
  const [sender, setSender] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [mailbox, setMailbox] = useState("");
  const [casillas, setCasillas] = useState<MailboxInfo[]>([]);
  const [resultado, setResultado] = useState<AnalyzeResponse | null>(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Las casillas se piden una sola vez, cuando se abre el selector.
  const cargarCasillas = async () => {
    if (!tenantId || casillas.length > 0) return;
    try {
      setCasillas(await api.mailboxes());
    } catch {
      /* el selector queda con la opcion por defecto */
    }
  };

  const analizar = async () => {
    if (!tenantId || !sender.trim()) {
      setError("Falta el remitente: sin eso no hay nada que evaluar.");
      return;
    }
    setCargando(true);
    setError(null);
    try {
      setResultado(
        await api.analyze({
          sender,
          subject,
          body,
          mailbox: mailbox || undefined,
        }),
      );
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Error desconocido");
    } finally {
      setCargando(false);
    }
  };

  const usarEjemplo = (ejemplo: Ejemplo) => {
    setSender(ejemplo.sender);
    setSubject(ejemplo.subject);
    setBody(ejemplo.body);
    setResultado(null);
    setError(null);
  };

  const veredicto = resultado?.verdict;
  const estilo = nivelStyle(veredicto?.level ?? null);

  return (
    <>
      <Encabezado
        titulo="Analizar un correo"
        descripcion="Se evalúa en el momento y no se guarda nada"
      />

      {/* `items-start` para que la columna derecha no se estire al alto de la
          izquierda: el formulario es largo y el resultado no tiene con que
          llenar ese alto. */}
      <div className="mx-auto grid max-w-[1180px] items-start gap-6 px-8 py-7 xl:grid-cols-2">
        <div className="space-y-4">
          {/* Los ejemplos eran tres bloques con titulo y descripcion de dos
              renglones, adentro de su propia tarjeta: ocupaban media pantalla
              para lo que en el fondo es un atajo. Ahora son tres pildoras en
              una fila, sin tarjeta y precedidas por su rotulo. La descripcion
              pasa al `title`: sirve para elegir, no para leer, y quien ya sabe
              cual quiere no tiene que atravesarla. */}
          <div>
            <p className="rotulo text-tinta-tenue">Probá con un ejemplo</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {EJEMPLOS.map((ejemplo) => (
                <button
                  key={ejemplo.nombre}
                  type="button"
                  onClick={() => usarEjemplo(ejemplo)}
                  title={ejemplo.descripcion}
                  className="rounded-full border border-borde bg-transparent px-3.5 py-1.5 text-[13px] font-medium text-tinta-suave transition-colors hover:border-monte/35 hover:bg-velo hover:text-tinta"
                >
                  {ejemplo.nombre}
                </button>
              ))}
            </div>
          </div>

          <Tarjeta titulo="Correo a evaluar">
            <div className="space-y-3">
              <div>
                <label
                  htmlFor="sender"
                  className="block text-[13px] font-medium text-tinta"
                >
                  Remitente
                </label>
                <input
                  id="sender"
                  value={sender}
                  onChange={(event) => setSender(event.target.value)}
                  placeholder="Nombre Visible <direccion@dominio.com>"
                  className="mt-1.5 w-full rounded-campo border border-borde bg-transparent px-3 py-2 text-[14px] outline-none transition-colors hover:border-monte/35 focus:border-acento focus:bg-lienzo focus:ring-2 focus:ring-acento-velo"
                />
              </div>

              <div>
                <label
                  htmlFor="subject"
                  className="block text-[13px] font-medium text-tinta"
                >
                  Asunto
                </label>
                <input
                  id="subject"
                  value={subject}
                  onChange={(event) => setSubject(event.target.value)}
                  className="mt-1.5 w-full rounded-campo border border-borde bg-transparent px-3 py-2 text-[14px] outline-none transition-colors hover:border-monte/35 focus:border-acento focus:bg-lienzo focus:ring-2 focus:ring-acento-velo"
                />
              </div>

              <div>
                <label
                  htmlFor="mailbox"
                  className="block text-[13px] font-medium text-tinta"
                >
                  Casilla que lo recibe
                </label>
                <select
                  id="mailbox"
                  value={mailbox}
                  onFocus={cargarCasillas}
                  onChange={(event) => setMailbox(event.target.value)}
                  className="selector mt-1.5 w-full rounded-campo border border-borde bg-transparent px-3 py-2 text-[14px] outline-none transition-colors hover:border-monte/35 focus:border-acento focus:bg-lienzo focus:ring-2 focus:ring-acento-velo"
                >
                  <option value="">(la primera de tu empresa)</option>
                  {casillas.map((item) => (
                    <option key={item.email} value={item.email}>
                      {item.email}
                    </option>
                  ))}
                </select>
                <p className="mt-1.5 text-[12.5px] leading-relaxed text-tinta-tenue">
                  Importa cuál elijas: Tero mira cómo se vinieron tratando este
                  remitente y esta casilla en particular.
                </p>
              </div>

              <div>
                <label
                  htmlFor="body"
                  className="block text-[13px] font-medium text-tinta"
                >
                  Cuerpo
                </label>
                <textarea
                  id="body"
                  value={body}
                  onChange={(event) => setBody(event.target.value)}
                  rows={8}
                  className="dato mt-1.5 w-full resize-y rounded-campo border border-borde bg-transparent px-3 py-2 leading-relaxed outline-none transition-colors hover:border-monte/35 focus:border-acento focus:bg-lienzo focus:ring-2 focus:ring-acento-velo"
                />
              </div>

              <div className="flex items-center gap-2">
                {/* La lupa en la accion principal: lo que hace el boton es
                    mirar el correo de al lado, y esta pantalla existe para
                    eso. «Limpiar», que esta pegado, va sin icono a proposito:
                    si los dos lo llevan, ninguno de los dos destaca. */}
                <Boton
                  variante="primario"
                  onClick={analizar}
                  disabled={cargando}
                  icono="buscar"
                >
                  {cargando ? "Evaluando..." : "Evaluar"}
                </Boton>
                <Boton
                  variante="sutil"
                  onClick={() => {
                    setSender("");
                    setSubject("");
                    setBody("");
                    setResultado(null);
                    setError(null);
                  }}
                >
                  Limpiar
                </Boton>
              </div>

              {/* Solo opacidad: el aviso va en el velo de Critico, y lo que
                  esta pintado con la escala de riesgo no se desplaza. */}
              {error && (
                <div className="aparece">
                  <Aviso texto={error} tono="error" />
                </div>
              )}
            </div>
          </Tarjeta>
        </div>

        {/* La columna del resultado queda fija mientras se scrollea el
            formulario. El cuerpo del correo es el campo mas largo de la
            pantalla y se escribe mirando hacia abajo: sin esto, el veredicto
            -que es para lo que la persona vino- se va de la vista apenas
            empieza a escribir, y despues de evaluar hay que volver a subir
            para leerlo. Fija arriba, el resultado esta siempre a la vista.
            Solo desde `xl`: en una pantalla angosta las dos columnas se apilan
            y fijar la de arriba taparia la de abajo. */}
        {/* La columna del resultado acompania el scroll y ocupa el alto de la
            pantalla. El formulario es largo y se escribe mirando hacia abajo:
            si el resultado se va de la vista, despues de evaluar hay que volver
            a subir para leerlo, que es justo lo que la persona vino a hacer.

            `top-7` empareja el `py-7` de la grilla, y el alto se calcula contra
            `100dvh` -no `100vh`- porque en un telefono la barra del navegador
            entra y sale y `vh` no se entera. Igual esto solo corre desde `xl`:
            mas angosto las dos columnas se apilan y fijar la de arriba taparia
            la de abajo. */}
        <div className="space-y-4 xl:sticky xl:top-7 xl:h-[calc(100dvh-5.5rem)]">
          {/* El estado vacio de la columna derecha.
              Era un `Aviso` pegado arriba de una columna por lo demas vacia, y
              se leia como una etiqueta suelta flotando al costado. Ahora es una
              tarjeta con el alto de su columna, centrada, que dice que va a
              aparecer ahi. El espacio vacio sigue estando -no hay con que
              llenarlo hasta que la persona evalue algo-, pero deja de parecer
              un error de maqueta. */}
          {!resultado && (
            <Tarjeta
              tono="arena"
              /* La tarjeta ocupa el alto entero de su columna y su contenido se
                 centra adentro. Antes tenia un alto minimo fijo de 340 px: al
                 lado de un formulario de mil y pico de pixeles terminaba a un
                 tercio de la pantalla y el hueco de abajo se leia como un error
                 de maqueta. */
              className="h-full min-h-[340px] [&>div]:flex [&>div]:h-full [&>div]:items-center [&>div]:justify-center"
            >
              <div className="mx-auto max-w-[22rem] text-center">
                {/* Un sobre abierto con una lupa: el gesto de revisar un
                    correo. Va en trazo, en tinta tenue: acompania al texto, no
                    compite con el. */}
                <svg
                  viewBox="0 0 48 48"
                  aria-hidden
                  className="mx-auto h-10 w-10 text-arena"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M6 14h30v21H6zM6 15l15 11 15-11" />
                  <circle cx="35" cy="31" r="7.5" />
                  <path d="M40.5 36.5 45 41" />
                </svg>
                <p className="mt-4 text-[15px] font-medium">
                  Completá un correo y tocá Evaluar
                </p>
                <p className="mt-1.5 text-balance text-[13px] leading-relaxed text-tinta-suave">
                  Acá va a aparecer el veredicto, en qué se basó y el texto con
                  los datos personales ya tapados.
                </p>
              </div>
            </Tarjeta>
          )}

          {veredicto && (
            <>
              {/* El veredicto es lo que el boton «Evaluar» produjo y antes no
                  estaba, asi que tiene que notarse que llego. Pero lleva el
                  color del nivel: `aparece` -opacidad sola- y nunca `entra`.
                  Una alerta que se desplaza se lee como un cartel.

                  Este comentario estaba escrito como un comentario de bloque
                  suelto adentro del JSX, sin las llaves: JSX lo tomaba como
                  texto y las cuatro lineas se dibujaban en pantalla, arriba
                  del veredicto. */}
              {/* Superficie del nivel y nada mas, igual que en el detalle del
                  mensaje: el veredicto dice algo, no contiene una seccion, asi
                  que no lleva ademas el contorno del nivel. */}
              <section className={`aparece rounded-tarjeta p-5 ${estilo.fondo}`}>
                <div className="flex flex-wrap items-center gap-3">
                  <InsigniaRiesgo nivel={veredicto.level} />
                  <span className={`cifra text-[34px] leading-none ${estilo.texto}`}>
                    {veredicto.risk.toFixed(0)}
                    <span className="text-[16px] font-normal opacity-55">/100</span>
                  </span>
                  <span className="ml-auto text-[12.5px] text-tinta-tenue">
                    {veredicto.total_latency_ms.toFixed(1)} ms ·{" "}
                    {RESPALDOS[veredicto.semantic_backend] ?? veredicto.semantic_backend}
                  </span>
                </div>
                <p className="mt-3.5 text-[14px] leading-relaxed">{veredicto.explanation}</p>
                {veredicto.recommended_actions.length > 0 && (
                  <ul className="mt-3 space-y-1.5 border-t border-borde-suave pt-3">
                    {veredicto.recommended_actions.map((accion) => (
                      <li key={accion} className="flex gap-2 text-[13.5px] leading-relaxed">
                        <span className={estilo.texto} aria-hidden>
                          ▸
                        </span>
                        <span className="text-tinta-suave">{accion}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              {/* Arena y `entra`, por los mismos motivos que en el detalle del
                  mensaje: es la tarjeta que razona el veredicto, y es un
                  bloque que no existia hasta que se apreto «Evaluar». La
                  escalera de adentro ordena la lectura de las cinco capas. */}
              <Tarjeta titulo="Lo que miró cada capa" tono="arena" className="entra">
                <div className="escalera divide-y divide-borde-suave">
                  {veredicto.layers.map((capa) => (
                    <BarraCapa key={capa.layer} capa={capa} />
                  ))}
                </div>
                {veredicto.boosts.length > 0 && (
                  <div className="mt-4 rounded-tarjeta bg-acento-velo p-4">
                    <h3 className="text-[14px] leading-none text-acento">
                      Combinaciones que pesan más que sus partes
                    </h3>
                    <ul className="mt-2 space-y-1.5">
                      {veredicto.boosts.map((refuerzo) => (
                        <li key={refuerzo.code} className="text-[13.5px] leading-relaxed">
                          <span className="cifra mr-2 rounded-dato bg-acento-velo px-1.5 py-0.5 text-[12px] text-acento">
                            +{(refuerzo.amount * 100).toFixed(0)}
                          </span>
                          <span className="text-tinta-suave">
                            {refuerzo.evidence}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </Tarjeta>

              {/* Pampa: el texto anonimizado es el dato literal, lo que
                  efectivamente saldria. No opina sobre el correo, lo muestra.
                  Entra con el resultado porque tampoco estaba antes del clic. */}
              <Tarjeta
                titulo="Con los datos tapados"
                tono="pampa"
                className="entra"
                pie="Esto, y sólo esto, es lo que saldría si alguna vez hiciera falta consultar una IA externa. Cada dato personal quedó reemplazado por una etiqueta, que deja constancia de que el dato estaba sin mostrar cuál era."
              >
                {Object.keys(resultado.pii_counts).length > 0 ? (
                  <div className="mb-3 flex flex-wrap gap-1.5">
                    {Object.entries(resultado.pii_counts).map(([tipo, cantidad]) => (
                      <span
                        key={tipo}
                        // Celeste Pampa, que es como se dibuja el mismo dato en
                        // el panel y en los adjuntos del detalle. Un marcador
                        // de dato tapado clasifica sin opinar: no es el verde
                        // de «limpio», que es un nivel de la escala de riesgo
                        // y aca no hay ningun nivel que informar.
                        className="dato rounded-full bg-pampa/30 px-2.5 py-0.5 text-[11.5px] text-pampa-texto"
                      >
                        {tipo} ×{cantidad}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="mb-3 text-[12.5px] text-tinta-tenue">
                    Este correo no tenía datos personales para tapar.
                  </p>
                )}
                <pre className="dato max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-dato bg-panel-alto p-3.5 leading-relaxed text-tinta-suave">
                  {resultado.anonymized_text}
                </pre>
              </Tarjeta>
            </>
          )}
        </div>
      </div>
    </>
  );
}
