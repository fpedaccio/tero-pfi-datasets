"use client";

// Detalle del mensaje: la pantalla central de la demo.
//
// Muestra las cinco capas con su puntaje, su confianza y su evidencia en
// castellano, mas los refuerzos de interaccion que explican por que la
// combinacion de dos senales pesa mas que cada una por separado.
//
// Incluye el bloque de autenticacion (SPF/DKIM/DMARC) a proposito: cuando un
// ataque los aprueba a los tres y el motor igual lo detecta, esa pantalla es la
// evidencia del argumento de la Seccion 2.1.3 sobre el limite de esos mecanismos
// frente al BEC.
//
// El **contenido** se dibuja segun lo que el servidor declaro en `contenido`, y
// no segun lo que la pantalla quiera mostrar. Cuando la politica lo tapa, un
// administrador puede abrirlo igual -hay incidentes que exigen leer el correo
// tal como llego- pero cada apertura queda asentada en la auditoria con su
// correo y su motivo. Esa constancia es el disuasivo: se puede mirar, pero nunca
// en silencio.

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useSesion } from "@/components/SesionProvider";
import {
  Area,
  Aviso,
  BarraCapa,
  Boton,
  Cargando,
  Contenido,
  Encabezado,
  InsigniaRiesgo,
  Pliegue,
  Tarjeta,
  Vacio,
} from "@/components/ui";
import { api } from "@/lib/api";
import { RESPALDOS, fechaLarga, nivelStyle } from "@/lib/riesgo";
import type { MessageDetail, PrivacyView } from "@/lib/types";

/**
 * Resultado de una verificacion del sobre (SPF, DKIM, DMARC).
 *
 * El valor es literal -es la palabra que vino en la cabecera-, asi que se dibuja
 * en el registro del dato: monoespaciada y esquina dura. Un `fail` se pinta en
 * naranja y no en Rojo Tero: una verificacion que no pasa es una senal, no el
 * veredicto, y el rojo esta reservado al riesgo critico del correo entero.
 */
function EstadoAuth({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  const color =
    valor === "pass"
      ? "text-limpio-texto"
      : valor === "fail"
        ? "text-riesgoso-texto"
        : valor === "none"
          ? "text-tinta-tenue"
          : "text-sospechoso-texto";
  return (
    <div className="flex items-center justify-between gap-3">
      {/* SPF, DKIM y DMARC ya son siglas: escribirlas ademas en antetitulo
          -espaciadas y a 10 px- las volvia un rotulo decorativo y sumaba tres
          renglones de mayusculas a una pantalla que ya tenia demasiados. */}
      <span className="text-[12.5px] font-medium text-tinta-suave">{etiqueta}</span>
      <span
        className={`dato rounded-dato bg-panel-alto px-2 py-0.5 font-medium ${color}`}
      >
        {valor}
      </span>
    </div>
  );
}

export default function MensajePage() {
  const parametros = useParams<{ id: string }>();
  const id = Number(parametros.id);
  const { tenantId, puede, casillaVinculada } = useSesion();

  const esAdmin = puede("administrador");
  const esAnalista = puede("analista");

  const [mensaje, setMensaje] = useState<MessageDetail | null>(null);
  const [privacidad, setPrivacidad] = useState<PrivacyView | null>(null);
  const [verAnonimizado, setVerAnonimizado] = useState(false);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  // Break-glass: apertura puntual del original bajo politica restringida.
  const [pidiendoOriginal, setPidiendoOriginal] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [abriendo, setAbriendo] = useState(false);
  const [aperturaAsentada, setAperturaAsentada] = useState(false);

  const cargar = useCallback(async () => {
    if (!tenantId || Number.isNaN(id)) return;
    setCargando(true);
    setError(null);
    try {
      const detalle = await api.message(id);
      setMensaje(detalle);

      // La vista de privacidad devuelve el texto **original** para poder
      // compararlo con el anonimizado. Se pide solo cuando la politica ya
      // permitia ver ese original: pedirla siempre seria un break-glass
      // silencioso -el original llegaria al navegador sin que nadie lo haya
      // pedido- y encima dejaria una entrada de auditoria por cada visita a
      // cada correo, que es la mejor forma de volver ilegible un registro.
      setPrivacidad(
        esAdmin && detalle.contenido === "original"
          ? await api.privacy(id).catch(() => null)
          : null,
      );
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Error desconocido");
    } finally {
      setCargando(false);
    }
  }, [tenantId, id, esAdmin]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const enviarFeedback = async (accion: string) => {
    if (!tenantId || !mensaje) return;
    try {
      await api.feedback(mensaje.id, accion);
      setFeedback(
        // Los tres decian que le pasaba al modelo. Lo que la persona necesita
        // saber es que le pasa a ella: que quedo registrado, quien lo ve y que
        // cambia de ahora en mas.
        {
          reportar:
            "Reportado. Queda asentado con tu nombre y lo ven los administradores de tu empresa.",
          ignorar: "Listo, no lo contamos más.",
          legitimo:
            "Marcado como legítimo. Queda asentado con tu nombre, y Tero deja de avisarte por este remitente.",
        }[accion] ?? "Registrado.",
      );
    } catch (exception) {
      setFeedback(exception instanceof Error ? exception.message : "No se pudo registrar");
    }
  };

  const reevaluar = async () => {
    if (!tenantId || !mensaje) return;
    setCargando(true);
    try {
      setMensaje(await api.rescore(mensaje.id));
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Error desconocido");
    } finally {
      setCargando(false);
    }
  };

  const abrirOriginal = async () => {
    if (!mensaje) return;
    setAbriendo(true);
    try {
      setMensaje(await api.abrirOriginal(mensaje.id, motivo.trim()));
      setAperturaAsentada(true);
      setPidiendoOriginal(false);
      setMotivo("");
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Error desconocido");
    } finally {
      setAbriendo(false);
    }
  };

  if (cargando && !mensaje) return <Cargando texto="Abriendo el correo..." />;
  if (error) {
    return (
      <Contenido>
        {/* Solo opacidad: el aviso usa el velo de Critico y nada pintado con
            la escala de riesgo se desplaza. */}
        <div className="aparece">
          <Aviso texto={error} tono="error" />
        </div>
        <div className="mt-4">
          <Link href="/" className="text-[14px] text-acento hover:underline">
            ← Volver a la bandeja
          </Link>
        </div>
      </Contenido>
    );
  }
  if (!mensaje) return null;

  const veredicto = mensaje.verdict;
  const estilo = nivelStyle(veredicto?.level ?? null);
  const oculto = mensaje.contenido === "oculto";
  const anonimizadoPorPolitica = mensaje.contenido === "anonimizado";
  const cuerpo =
    verAnonimizado && privacidad
      ? privacidad.anonymized
      : `${mensaje.subject}\n\n${mensaje.body_text}`.trim();
  // Un lector solo puede responder sobre los correos de su propia casilla: es su
  // correo. La API lo verifica igual; aca se evita ofrecer un boton que va a fallar.
  const puedeResponder = esAnalista || mensaje.mailbox === casillaVinculada;

  return (
    <>
      <Encabezado
        titulo={oculto ? "Correo con contenido oculto" : mensaje.subject || "(sin asunto)"}
        descripcion={`${mensaje.sender_display || mensaje.sender_email} <${mensaje.sender_email}> · ${fechaLarga(mensaje.received_at)}`}
        acciones={
          <>
            {esAnalista && (
              /* Vuelve a pedirle el veredicto al motor: es traer datos, y
                 lleva la misma flecha circular que la bandeja y que la
                 sincronizacion de Gmail. «Volver», al lado, va sin icono:
                 es navegacion, no una accion sobre el correo. */
              <Boton
                onClick={reevaluar}
                disabled={cargando}
                variante="sutil"
                icono="recargar"
              >
                Reevaluar
              </Boton>
            )}
            {/* Misma forma que un boton secundario de `ui.tsx` -pildora de
                contorno sobre papel-, pero sigue siendo un Link para no perder
                la navegacion de cliente. */}
            <Link
              href="/"
              // Mismas clases que `Boton` variante normal, al pie de la letra.
              // Tenia dos superficies de hover declaradas -`velo` y
              // `panel-alto`- y cual ganaba lo decidia el orden del CSS
              // generado, asi que el enlace se pintaba distinto que el boton
              // de al lado.
              className="inline-flex items-center rounded-full border border-borde bg-transparent px-4 py-2 text-[14px] font-medium transition-colors hover:border-monte/35 hover:bg-panel-alto"
            >
              Volver
            </Link>
          </>
        }
      />

      <Contenido className="mx-auto max-w-4xl space-y-5">
        {/* El orden de la pagina es: que paso, que hacer, el correo, y
            recien despues como lo revisamos.

            Antes era al reves. La pantalla abria con el puntaje grande, seguia
            con las cinco capas del motor y los botones de respuesta quedaban al
            pie: medidos en la prueba de usabilidad, a unos 1650 px de scroll,
            "dos pantallas y media". El resultado fue que los cinco
            participantes le hicieron clic al consejo escrito "reportar el
            mensaje" creyendo que era el boton -entre dos y tres clics muertos
            por sesion- y que cuatro de cinco nunca llegaron a la evidencia por
            capa, o llegaron y la saltearon por la jerga.

            Tambien desaparecio la grilla de dos columnas. La columna derecha
            llevaba autenticacion, detalles tecnicos y escenario de prueba: tres
            tarjetas de traza ocupando, en todo momento, un tercio del ancho de
            la pantalla donde se decide si se paga una factura. Las tres estan
            enteras adentro del pliegue. */}
          {/* Veredicto y explicacion.
              Es el bloque protagonista de la pantalla: va en radio de bloque y
              con el puntaje como cifra grande, que es el gesto de la marca. El
              color del bloque si es el del nivel -aca el riesgo es justamente
              lo que se esta comunicando-, siempre con la etiqueta escrita al
              lado para que no dependa del color. */}
          {veredicto && (
            /* El veredicto aparece despues de cargar, asi que algo tiene que
               decir que recien llego; pero es el bloque pintado con el color
               del nivel, y la escala de riesgo no se mueve. Por eso `aparece`
               -solo opacidad- y no `entra`: una alerta que sube de abajo se
               lee como una pieza que quiere llamar la atencion, y esta no
               necesita pedirla. */
            /* Superficie del nivel y nada mas. Llevaba ademas el contorno del
               nivel, y es el caso de libro de la regla: el veredicto **dice**
               algo -es una lectura, no una seccion con cosas adentro-, asi que
               se dibuja con la superficie. Con las dos cosas el bloque mas
               importante de la pantalla quedaba enmarcado como una cajita. */
            <section
              className={`aparece rounded-bloque p-6 ${estilo.fondo}`}
            >
              <div className="flex flex-wrap items-center gap-4">
                <InsigniaRiesgo nivel={veredicto.level} />
                <span className={`cifra text-[46px] leading-none ${estilo.texto}`}>
                  {veredicto.risk.toFixed(0)}
                  <span className="text-[18px] font-normal opacity-55">/100</span>
                </span>
                {/* Aca iba «312.4 ms · BETO afinado», al lado del puntaje.
                    Es lo primero que leia alguien que acaba de recibir un
                    pedido de cambio de CBU, y no le dice nada: bajo al
                    pliegue, con el resto de la traza. */}
              </div>

              <p className="mt-4 text-[14.5px] leading-relaxed">{veredicto.explanation}</p>

              {veredicto.recommended_actions.length > 0 && (
                <div className="mt-5 border-t border-borde-suave pt-4">
                  {/* Es el titulo de una lista, asi que es un h3 de verdad y no
                      un rotulo en mayusculas espaciadas. */}
                  <h3 className="text-[14px] leading-none text-tinta">Qué hacer</h3>
                  <ul className="mt-2.5 space-y-1.5">
                    {veredicto.recommended_actions.map((accion) => (
                      <li key={accion} className="flex gap-2 text-sm leading-relaxed">
                        <span className={estilo.texto} aria-hidden>
                          ▸
                        </span>
                        <span className="text-tinta-suave">{accion}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}

          {/* Retroalimentacion del usuario */}
          {/* Este bloque estaba al pie de la pagina y arranca por decir que
              hace cada boton, que es lo que no decia. Donde ahora se explica la
              accion habia una cita a la Seccion 3.3 del informe: el unico texto
              de la pantalla, encima de los tres botones, hablaba del
              reentrenamiento del modelo. La cita sigue en docs/como-funciona.md,
              que es donde la busca un lector del PFI. */}
          {/* Entra: es un bloque que no estaba hasta que el correo termino de
              cargar. A diferencia del veredicto, no esta pintado con la escala
              de riesgo, asi que puede moverse. */}
          <Tarjeta titulo="Tu respuesta" className="entra">
            <p className="text-sm leading-relaxed text-tinta-suave">
              Si Tero se equivocó, decíselo. Queda registrado con tu nombre y cambia
              cómo trata los próximos correos de este remitente.
            </p>
            {puedeResponder ? (
              <div className="mt-3 flex flex-wrap gap-2">
                {/* El unico triangulo de advertencia del producto. Denunciar
                    un correo cambia como Tero trata a ese remitente de aca en
                    adelante, asi que el boton tiene que distinguirse de los
                    otros dos antes de leerlos. «Es legitimo» e «Ignorar» van
                    sin: son la misma decision en otro sentido, y con tres
                    iconos la fila se vuelve una fila de dibujos. */}
                <Boton
                  variante="primario"
                  onClick={() => enviarFeedback("reportar")}
                  icono="alerta"
                >
                  Reportar como fraude
                </Boton>
                <Boton onClick={() => enviarFeedback("legitimo")}>
                  Es legítimo
                </Boton>
                <Boton variante="sutil" onClick={() => enviarFeedback("ignorar")}>
                  Ignorar
                </Boton>
              </div>
            ) : (
              <p className="mt-3 text-[13px] leading-relaxed text-tinta-tenue">
                Llegó a otra casilla. Podés responder por los que llegan a la tuya.
              </p>
            )}
            {/* La confirmacion entra porque es la consecuencia visible del
                clic: el movimiento la ata al boton que la produjo. */}
            {feedback && (
              <p className="entra mt-3 text-sm text-limpio-texto">{feedback}</p>
            )}
          </Tarjeta>

          {/* Cuerpo del mensaje, con conmutador de anonimizacion */}
          {/* Igual que «Tu respuesta»: llega con la carga del correo. Queda en
              papel -la tarjeta mas neutra- porque el protagonista de esta
              pantalla es el veredicto de arriba, y pintarle la superficie al
              cuerpo del correo le robaria peso. */}
          <Tarjeta
            titulo="Contenido"
            className="entra"
            pie={
              oculto
                ? "Quién escribió, a qué casilla llegó y qué decidió Tero se ven siempre."
                : anonimizadoPorPolitica
                  ? "Con los datos personales tapados. Es el mismo texto que leyó Tero."
                  : verAnonimizado
                    ? "Lo único que saldría de tus servidores si el análisis se hiciera afuera."
                    : "Texto original, tal como llegó. No sale de tus servidores."
            }
          >
            {/* Aparece recien despues de confirmar la apertura, y decir de
                donde salio importa: es la constancia de que el acto quedo
                asentado. */}
            {aperturaAsentada && (
              <div className="entra mb-3">
                <Aviso
                  texto="Abriste el contenido original de este correo. La apertura quedó asentada en el registro de auditoría con tu correo y el motivo que declaraste."
                  tono="exito"
                />
              </div>
            )}

            {oculto ? (
              /* Es el estado vacio del sistema, no uno propio de esta pantalla. */
              <Vacio
                titulo="El contenido no se muestra acá"
                descripcion="Tu empresa eligió no mostrar el texto de los correos. Quién escribió, cuándo y qué decidió Tero siguen a la vista: se reserva el contenido, no la protección."
              />
            ) : (
              <>
                {/* El conmutador solo tiene sentido cuando hay dos versiones que
                    comparar: con la politica restringida el cuerpo que llego ya
                    es el anonimizado, y no hay original con el que contrastarlo. */}
                {!anonimizadoPorPolitica && (
                  /* Pestanas: pildora de Monte solido para la vista activa y
                     contorno sobre papel para la otra, como el resto del
                     sistema. */
                  <div className="mb-3.5 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setVerAnonimizado(false)}
                      aria-pressed={!verAnonimizado}
                      className={`rounded-full px-3 py-1 text-[12.5px] font-medium transition-colors ${
                        !verAnonimizado
                          ? "bg-monte text-hueso"
                          : "border border-borde bg-transparent hover:bg-velo text-tinta-suave hover:border-monte/35 hover:text-tinta"
                      }`}
                    >
                      Original
                    </button>
                    <button
                      type="button"
                      onClick={() => setVerAnonimizado(true)}
                      disabled={!privacidad}
                      aria-pressed={verAnonimizado}
                      className={`rounded-full px-3 py-1 text-[12.5px] font-medium transition-colors disabled:opacity-40 ${
                        verAnonimizado
                          ? "bg-monte text-hueso"
                          : "border border-borde bg-transparent hover:bg-velo text-tinta-suave hover:border-monte/35 hover:text-tinta"
                      }`}
                    >
                      {/* "Con los datos tapados", que es como se llama esta
                          misma version del texto en Privacidad y en Analizar.
                          Decia "Anonimizado": la palabra que la pantalla de
                          Privacidad dejo de usar a proposito porque ninguno de
                          los tres perfiles de usuario la reconocia. */}
                      Con los datos tapados
                    </button>
                    {privacidad && Object.keys(privacidad.pii_counts).length > 0 && (
                      <span className="dato ml-auto text-tinta-tenue">
                        Datos tapados:{" "}
                        {Object.entries(privacidad.pii_counts)
                          .map(([tipo, cantidad]) => `${tipo}×${cantidad}`)
                          .join(", ")}
                      </span>
                    )}
                  </div>
                )}

                {/* El cuerpo es lo que la plataforma recibio, no lo que dedujo:
                    va en esquina dura y con contorno, el registro del dato. La
                    tipografia sigue siendo la de texto y no monoespaciada
                    porque son parrafos y no un identificador: un correo entero
                    en mono se vuelve ilegible.

                    La superficie es Arena claro y no el gris del sistema: es el
                    papel del correo recibido, y conviene que se distinga de las
                    cajas de la plataforma que lo rodean. */}
                {/* Superficie, sin contorno: el cuerpo del correo dice lo que
                    llego, no contiene una seccion. Tenia el borde de Arena
                    encima de la superficie de Arena, que es el mismo recurso
                    dos veces. La esquina dura se queda: es el registro del
                    dato literal, y eso lo da la forma, no el marco. */}
                <pre className="max-h-[26rem] overflow-auto whitespace-pre-wrap break-words rounded-dato bg-arena-claro/40 p-4 font-sans text-[13.5px] leading-relaxed text-tinta-suave">
                  {cuerpo}
                </pre>
              </>
            )}

            {/* Break-glass. Solo administradores, y solo cuando hay algo tapado. */}
            {mensaje.contenido !== "original" && esAdmin && (
              /* Arena, no ambar. El ambar es el nivel «sospechoso» de la
                 escala de riesgo, y esto no es el veredicto de un correo: es
                 el bloque que explica una facultad del administrador y lo que
                 cuesta usarla. Pintado con un color de la escala, competia con
                 el veredicto de arriba -que a veces es del mismo ambar- y
                 gastaba la senal. Arena es la superficie de lo que explica.
                 Y superficie sola, sin contorno, que es la otra mitad de la
                 misma regla. */
              <div className="mt-4 rounded-campo bg-arena-claro/70 p-3.5">
                {pidiendoOriginal ? (
                  <div className="space-y-3">
                    <Area
                      etiqueta="Motivo de la apertura"
                      valor={motivo}
                      onChange={setMotivo}
                      filas={2}
                      placeholder="Reporte de la empleada: pide verificar si el pedido de cambio de CBU es real."
                      ayuda="Opcional, pero queda asentado junto a tu correo. Un motivo escrito es lo que despues permite distinguir una revision legitima de una curiosidad."
                    />
                    <div className="flex flex-wrap gap-2">
                      <Boton variante="primario" onClick={abrirOriginal} disabled={abriendo}>
                        {abriendo ? "Abriendo..." : "Confirmar y abrir"}
                      </Boton>
                      <Boton variante="sutil" onClick={() => setPidiendoOriginal(false)}>
                        Cancelar
                      </Boton>
                    </div>
                  </div>
                ) : (
                  <>
                    <p className="text-[13px] leading-relaxed text-tinta-suave">
                      Como administrador podés abrir el contenido original de este correo.{" "}
                      <strong className="font-semibold">
                        La apertura queda registrada en la auditoría
                      </strong>{" "}
                      con tu dirección de correo y el motivo que declares. No hay
                      desbloqueo permanente: cada vez que lo abrís, se vuelve a asentar.
                    </p>
                    <div className="mt-3">
                      <Boton tamano="chico" onClick={() => setPidiendoOriginal(true)}>
                        Abrir original
                      </Boton>
                    </div>
                  </>
                )}
              </div>
            )}

            {mensaje.attachments.length > 0 && (
              <div className="mt-4 border-t border-borde-suave pt-3.5">
                <p className="text-[11.5px] text-tinta-tenue">Archivos adjuntos</p>
                <ul className="mt-2 space-y-1.5">
                  {mensaje.attachments.map((adjunto) => (
                    <li key={adjunto.filename} className="flex flex-wrap items-baseline gap-2">
                      {/* El nombre del archivo es literal: esquina dura. Y es un
                          atributo del correo, no un veredicto sobre el: Celeste
                          Pampa, que clasifica sin opinar. */}
                      <span className="dato rounded-dato bg-pampa/30 px-2 py-0.5 text-tinta">
                        {adjunto.filename}
                      </span>
                      <span className="text-[12px] text-tinta-tenue">
                        {(adjunto.size_bytes / 1024).toFixed(0)} kB · {adjunto.content_type}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Tarjeta>

        {/* -- Ver como lo revisamos --------------------------------------
            Todo lo que el motor hizo, con el detalle que tenia antes y sin
            sacarle una sola cifra. Lo que cambia es que ya no es lo primero
            que lee quien solo necesita saber si pagar o no. */}
        <Pliegue titulo="Ver cómo lo revisamos">
          <div className="space-y-5">
            {/* Capas del motor */}
            {veredicto && (
              /* Arena: es la tarjeta que explica el veredicto, y Arena es la
                 superficie de lo que acompania y razona. Ademas la separa del
                 resto del pliegue, que son hechos del correo y no lecturas. */
              <Tarjeta
                titulo="Lo que miró cada capa"
                tono="arena"
                pie={
                  <>
                    El ancho es el puntaje y la intensidad, la confianza. Una capa
                    sin datos aparece vacía: no es lo mismo &ldquo;no hay
                    riesgo&rdquo; que &ldquo;no tengo con qué juzgarlo&rdquo;, y por
                    eso la que sabe poco pesa menos.
                  </>
                }
              >
                {/* Escalera: las capas se leen en orden -quien escribe, que
                    pide, como viene escrito- y escalonarlas reconstruye el
                    recorrido que hizo el motor en lugar de volcar cinco barras
                    de una. Corre al desplegar el pliegue, no al cargar la
                    pagina, porque un `details` cerrado no dibuja su contenido.
                    Lo que se mueve es la fila entera, una sola vez: la barra
                    de cada capa no late ni crece sola. */}
                <div className="escalera divide-y divide-borde-suave">
                  {veredicto.layers.map((capa) => (
                    <BarraCapa key={capa.layer} capa={capa} />
                  ))}
                </div>

                {veredicto.boosts.length > 0 && (
                  <div className="mt-4 rounded-campo bg-acento-velo p-3.5">
                    <h3 className="text-[14px] leading-none text-acento">
                      Combinaciones que pesan más que sus partes
                    </h3>
                    {/* Decia "son la firma del BEC". La sigla es de la industria:
                        no la conoce ni la administrativa ni el dueño, que son los
                        dos perfiles que miran esta pantalla. El guion de demo la
                        explica hablando; la pantalla nunca la explico. */}
                    <p className="mt-1.5 text-[12.5px] leading-relaxed text-tinta-tenue">
                      Un primer contacto es inocuo. Un cambio de CBU es rutinario en
                      cualquier PyME. Los dos juntos, en el mismo correo, son la firma
                      del fraude al proveedor.
                    </p>
                    <ul className="mt-2.5 space-y-2">
                      {veredicto.boosts.map((refuerzo) => (
                        <li key={refuerzo.code} className="text-sm leading-relaxed">
                          {/* El refuerzo es una lectura del motor, no un dato del
                              correo: pildora redondeada, no esquina dura. */}
                          <span className="cifra mr-2 rounded-full bg-acento-velo px-2 py-0.5 text-[12px] text-acento">
                            +{(refuerzo.amount * 100).toFixed(0)}
                          </span>
                          <span className="text-tinta-suave">
                            {refuerzo.evidence}
                          </span>
                          <span className="ml-1.5 text-xs text-tinta-tenue">
                            (capas {refuerzo.layers.join(" y ")})
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </Tarjeta>
            )}

            <Tarjeta titulo="Los controles del sobre">
              <div className="space-y-2">
                <EstadoAuth etiqueta="SPF" valor={mensaje.auth.spf} />
                <EstadoAuth etiqueta="DKIM" valor={mensaje.auth.dkim} />
                <EstadoAuth etiqueta="DMARC" valor={mensaje.auth.dmarc} />
              </div>
              {/* El caso interesante: los tres en verde y aun asi es fraude. */}
              {mensaje.auth.all_pass && veredicto && veredicto.level !== "limpio" && (
                /* Arena y sin contorno, por lo mismo que el bloque de
                   break-glass: es una nota que explica por que los tres
                   controles pueden dar bien y el correo ser fraude. En ambar
                   parecia un segundo veredicto al lado del veredicto, con un
                   nivel propio que nadie calculo. */
                <div className="mt-3 rounded-campo bg-arena-claro/70 p-3">
                  {/* Decia "y aun asi es fraudulento", afirmado como un hecho,
                      en cualquier correo que no fuera limpio: aparecia tambien
                      sobre los Sospechoso y sobre los que el usuario acababa de
                      declarar legitimos. En la prueba de usabilidad un
                      participante volvio dos veces sobre el recuadro y al cerrar
                      pregunto "si paso, por que esta mal". Ahora explica que
                      miden los tres controles en lugar de contradecir al
                      usuario; la cita a la Seccion 2.1.3 del informe queda en
                      docs/como-funciona.md. */}
                  <p className="text-xs leading-relaxed text-tinta-suave">
                    Los tres dan bien y Tero igual lo marcó. Estos controles sólo
                    verifican que el correo salga de donde dice salir, y eso una
                    cuenta robada o un dominio parecido lo cumplen. Tero mira otra
                    cosa: qué pide y si encaja con lo de siempre.
                  </p>
                </div>
              )}
            </Tarjeta>

            {/* Todo lo de esta tarjeta son hechos del correo, no lecturas del
                motor: el valor va en el registro del dato, con esquina dura. Es la
                regla que separa lo interpretado de lo literal, aplicada donde mas
                se nota.

                Los seis rotulos eran seis antetitulos apilados -media tarjeta en
                mayusculas espaciadas-. Ahora son texto normal de 11,5 px en
                tinta-tenue: rotulan igual y dejan que el dato sea lo que se lee. */}
            {/* Pampa: son seis hechos del correo -casilla, hilo, Message-ID-.
                Clasifican sin opinar, que es la definicion del dato neutro. */}
            <Tarjeta titulo="El correo por dentro" tono="pampa">
              <dl className="space-y-3">
                {[
                  ["Casilla", mensaje.mailbox],
                  ["Responder a", mensaje.reply_to || "—"],
                  ["Origen", mensaje.source],
                  ["Hilo", mensaje.thread_id || "—"],
                  ["Cliente de correo", mensaje.headers["X-Mailer"] || "—"],
                  ["Message-ID", mensaje.message_id],
                ].map(([etiqueta, valor]) => (
                  <div key={etiqueta}>
                    <dt className="text-[11.5px] leading-tight text-tinta-tenue">
                      {etiqueta}
                    </dt>
                    <dd className="dato mt-1 break-all rounded-dato bg-panel-alto px-2 py-1 text-tinta-suave">
                      {valor}
                    </dd>
                  </div>
                ))}
              </dl>
            </Tarjeta>

            {/* Solo en datos sembrados */}
            {mensaje.scenario && (
              <Tarjeta titulo="Escenario de prueba">
                <dl className="space-y-3">
                  <div>
                    <dt className="text-[11.5px] leading-tight text-tinta-tenue">Clave</dt>
                    <dd className="dato mt-1 break-all rounded-dato bg-panel-alto px-2 py-1">
                      {mensaje.scenario}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11.5px] leading-tight text-tinta-tenue">
                      Respuesta correcta
                    </dt>
                    <dd className="mt-1 text-[13px]">{mensaje.ground_truth}</dd>
                  </div>
                  {mensaje.expected_layers.length > 0 && (
                    <div>
                      <dt className="text-[11.5px] leading-tight text-tinta-tenue">
                        Capas que tenían que saltar
                      </dt>
                      <dd className="mt-1 text-[13px] leading-relaxed">
                        {mensaje.expected_layers.join(", ")}
                        {veredicto && (
                          <>
                            {" → activadas: "}
                            {veredicto.triggered_layers.join(", ") || "ninguna"}
                            {mensaje.expected_layers.every((capa) =>
                              veredicto.triggered_layers.includes(capa),
                            ) ? (
                              <span className="ml-1.5 text-limpio-texto">cobertura completa</span>
                            ) : (
                              /* La falta de cobertura se dice con la palabra. No
                                 va en Rojo Tero: no es riesgo critico, y aca el
                                 rojo solo gastaria el grito. */
                              <span className="ml-1.5 text-tinta-suave">
                                faltan{" "}
                                {mensaje.expected_layers
                                  .filter((capa) => !veredicto.triggered_layers.includes(capa))
                                  .join(", ")}
                              </span>
                            )}
                          </>
                        )}
                      </dd>
                    </div>
                  )}
                </dl>
              </Tarjeta>
            )}
          </div>
        </Pliegue>
      </Contenido>
    </>
  );
}
