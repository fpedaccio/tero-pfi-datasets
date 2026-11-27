"use client";

// Bandeja: la vista del usuario final.
//
// La Seccion 3.3 del informe describe este modulo como "senalizacion visual sobre
// el correo". Cada fila muestra el nivel de riesgo, y la explicacion en lenguaje
// claro aparece en la fila misma cuando hay algo que decir: la Seccion 2.1.2
// documenta que la mediana entre recibir un correo malicioso y hacer clic es
// menor a un minuto, asi que el motivo tiene que leerse sin abrir nada.
//
// Lo que cada fila muestra del **contenido** depende de la politica de la
// empresa, y el servidor lo declara mensaje por mensaje en `contenido`. El
// veredicto, el remitente, la casilla y la fecha se ven siempre: la politica
// regula el contenido, no la proteccion. Es la diferencia entre una herramienta
// de seguridad y una de vigilancia -un jefe puede saber que a Carla le llego un
// intento de fraude sin leer lo que Carla escribe-.

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSesion } from "@/components/SesionProvider";
import {
  Aviso,
  Boton,
  Cargando,
  Contenido,
  Encabezado,
  InsigniaRiesgo,
  Vacio,
} from "@/components/ui";
import { api } from "@/lib/api";
import { cifra, fechaCorta } from "@/lib/riesgo";
import type { InboxPage, MailboxInfo, MessageSummary, RiskLevel } from "@/lib/types";

const LEYENDA_DE_VISIBILIDAD: Record<string, string> = {
  minimo: "No se muestra el texto de los correos. Ves quién escribió y si es seguro.",
  // "Datos personales", que es como los nombran Empresa, Privacidad y el alta.
  // Decia "datos sensibles": es la misma politica descrita con otra palabra, y
  // esta leyenda y la tarjeta de Empresa que la configura se leen una enfrente
  // de la otra.
  intermedio:
    "Sólo se muestra el texto de los correos marcados, con los datos personales tapados.",
};

/** Si el veredicto del motor coincide con la respuesta correcta del ejemplo.
 *
 * El motor no dice "phishing" o "legitimo": dice un nivel. La equivalencia es
 * que cualquier nivel distinto de limpio cuenta como "lo marco". */
function coincide(mensaje: MessageSummary): boolean {
  return (mensaje.level !== "limpio") === (mensaje.ground_truth === "phishing");
}

/** Los cuatro desenlaces, cada uno con su nombre.
 *
 * Antes eran dos -«acierto» y «discrepa»-, que es la mitad de la informacion:
 * un ataque que se escapa y una alarma falsa son los dos «discrepa», y no se
 * parecen en nada. Dejar pasar un fraude y molestar de mas tienen costos muy
 * distintos para la empresa, y el contraste del PFI se defiende mejor si la
 * pantalla los distingue. */
function resultadoDelMotor(mensaje: MessageSummary): string {
  const esAtaque = mensaje.ground_truth === "phishing";
  if (coincide(mensaje)) return esAtaque ? "lo detectamos" : "sin alerta";
  return esAtaque ? "se nos pasó" : "falsa alarma";
}

const FILTROS: { valor: string; etiqueta: string }[] = [
  { valor: "", etiqueta: "Todos" },
  { valor: "alertas", etiqueta: "Para revisar" },
  { valor: "critico", etiqueta: "Críticos" },
  { valor: "riesgoso", etiqueta: "Riesgosos" },
  { valor: "sospechoso", etiqueta: "Sospechosos" },
  { valor: "limpio", etiqueta: "Limpios" },
];

export default function BandejaPage() {
  const {
    tenantId,
    loading: cargandoTenant,
    visibilidad,
    casillaVinculada,
  } = useSesion();
  const [pagina, setPagina] = useState<InboxPage | null>(null);
  const [casillas, setCasillas] = useState<MailboxInfo[]>([]);
  const [filtro, setFiltro] = useState("");
  const [casilla, setCasilla] = useState("");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Contador de peticiones para descartar respuestas que llegaron tarde.
  //
  // Sin esto, dos cambios de cliente seguidos dejaban en pantalla la respuesta
  // que llegaba ultima y no la del cliente elegido: se veia la bandeja del
  // cliente B rotulada como cliente A, y quedaba mal de forma permanente. Ocurria
  // justo en la pantalla con la que se demuestra el aislamiento logico, y no hace
  // falta una red lenta para provocarlo: la primera peticion despues de sembrar
  // tarda segundos porque tiene que puntuar la bandeja entera.
  const peticionActual = useRef(0);

  const cargar = useCallback(async () => {
    if (!tenantId) return;
    const miPeticion = ++peticionActual.current;

    // Se limpia el estado del cliente anterior: el indicador de carga solo
    // aparece con la lista vacia, asi que si no se limpia queda la lista vieja
    // visible bajo el nombre del cliente nuevo.
    setPagina(null);
    setCargando(true);
    setError(null);
    try {
      const opciones = {
        onlyAlerts: filtro === "alertas",
        level: filtro && filtro !== "alertas" ? filtro : undefined,
        mailbox: casilla || undefined,
      };
      const [inbox, mailboxes] = await Promise.all([
        api.inbox(opciones),
        api.mailboxes(),
      ]);

      // Llego una peticion mas nueva: esta respuesta ya no corresponde.
      if (miPeticion !== peticionActual.current) return;
      // Defensa adicional: la respuesta declara su tenant, asi que se verifica
      // que sea el vigente antes de mostrarla.
      if (inbox.tenant_id !== tenantId) return;

      setPagina(inbox);
      setCasillas(mailboxes);
    } catch (excepcion) {
      if (miPeticion !== peticionActual.current) return;
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      if (miPeticion === peticionActual.current) setCargando(false);
    }
  }, [tenantId, filtro, casilla]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  if (cargandoTenant) return <Cargando texto="Cargando..." />;

  const mensajes = pagina?.messages ?? [];
  const alertas = mensajes.filter((m) => m.level && m.level !== "limpio").length;
  const hayFiltro = Boolean(filtro || casilla);

  return (
    <>
      <Encabezado
        titulo="Bandeja"
        descripcion={
          pagina
            ? `${cifra(alertas)} correos para revisar, de ${cifra(pagina.total)} que entraron`
            : "Todo lo que entró, con lo que conviene revisar arriba de todo"
        }
        acciones={
          /* Con icono: es la accion de la pantalla y ademas es la que va a
              buscar datos al servidor. La flecha circular dice "traeme lo que
              haya" sin que haga falta leer, que es justo lo que se aprieta
              muchas veces por dia. */
          <Boton onClick={cargar} disabled={cargando} icono="recargar">
            {cargando ? "Buscando..." : "Buscar correos nuevos"}
          </Boton>
        }
      />

      <Contenido>
        {/* Las pestanas de filtro son pildoras: la activa en Monte solido y las
            demas en contorno sobre papel. El nivel elegido no se pinta con el
            color de su escala -una pestana "Criticos" en Rojo Tero gastaria el
            grito en un control de navegacion-. */}
        <div className="mb-6 flex flex-wrap items-center gap-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Filtrar por nivel">
            {FILTROS.map((item) => (
              <button
                key={item.valor}
                type="button"
                onClick={() => setFiltro(item.valor)}
                aria-pressed={filtro === item.valor}
                className={`rounded-full px-3.5 py-1.5 text-[13px] font-medium transition-colors ${
                  filtro === item.valor
                    ? "bg-monte text-hueso shadow-[0_1px_2px_rgba(10,38,22,0.18)]"
                    : "border border-borde bg-transparent text-tinta-suave hover:border-monte/35 hover:bg-velo hover:text-tinta"
                }`}
              >
                {item.etiqueta}
              </button>
            ))}
          </div>

          <select
            value={casilla}
            onChange={(event) => setCasilla(event.target.value)}
            aria-label="Filtrar por casilla"
            className="selector ml-auto cursor-pointer rounded-campo border border-borde bg-transparent px-3.5 py-1.5 text-[13px] outline-none transition-colors hover:border-monte/35 hover:bg-velo focus:border-acento focus:ring-2 focus:ring-acento-velo"
          >
            <option value="">Todas las casillas</option>
            {casillas.map((item) => (
              <option
                key={item.email}
                value={item.email}
                title={
                  item.is_high_value
                    ? "Casilla sensible: maneja pagos o datos de la empresa"
                    : undefined
                }
              >
                {item.email}
                {item.is_high_value ? " ★" : ""}
              </option>
            ))}
          </select>
        </div>

        {/* El error aparece recien despues de que la peticion vuelve, asi que
            se le nota la llegada; pero va en `aparece` y no en `entra`: esta
            pintado con el velo de Critico, y lo que se dibuja con la escala de
            riesgo no se mueve. Un cartel rojo que sube seis pixeles se parece
            demasiado a una pieza de publicidad. */}
        {error && (
          <div className="aparece">
            <Aviso texto={error} tono="error" />
          </div>
        )}

        {/* La politica se declara arriba de la lista: sin esto, un panel con
            filas sin asunto parece un panel roto. */}
        {!error && visibilidad !== "completo" && mensajes.length > 0 && (
          /* Entra con la lista: es una aclaracion que recien tiene sentido
             cuando hay filas abajo, y el movimiento la ata a ellas en lugar de
             dejarla aparecida de la nada arriba de todo. */
          <div className="entra mb-4">
            <Aviso
              texto={
                <>
                  {LEYENDA_DE_VISIBILIDAD[visibilidad]}
                  {casillaVinculada && " Los de tu casilla, enteros."}
                </>
              }
            />
          </div>
        )}

        {!error && cargando && mensajes.length === 0 && (
          <Cargando texto="Revisando tus correos..." />
        )}

        {/* Dos situaciones distintas que hasta ahora compartian un texto: no
            quedo nada con este filtro, y todavia no entro ningun correo. Con el
            texto unico, la bandeja recien conectada se leia como un error. La
            instruccion de terminal -«make seed»- sale de aca: quien mira esta
            pantalla no tiene una terminal abierta. Queda en el README y en el
            guion de demo, que es donde la busca quien arma la demostracion. */}
        {!error && !cargando && mensajes.length === 0 && (
          <Vacio
            ilustracion="sin-resultados"
            titulo={hayFiltro ? "Nada por acá" : "Todavía no entró ningún correo"}
            descripcion={
              hayFiltro
                ? "Probá con «Todos»."
                : "Conectá tu casilla y Tero empieza a revisar lo que llegue."
            }
          />
        )}

        {mensajes.length > 0 && (
          /* La escalera va en el contenedor de filas y no en cada fila: las
             filas llegan juntas de una peticion, y escalonarlas cuenta de
             donde salieron -se estan escribiendo recien ahora- en lugar de
             aparecer de golpe como si siempre hubieran estado. Se mueve la
             fila entera, nunca la insignia de nivel por su cuenta: el
             veredicto viaja con su correo y no se senala solo.

             Y la lista no tiene superficie propia: las filas son del mismo
             color que la pagina y lo unico que las separa es el filete entre
             una y otra. Antes iba sobre `panel`, y el bloque entero se leia
             como una tarjeta apoyada encima del papel con el correo adentro;
             la bandeja no es una tarjeta, es la hoja. El color aparece recien
             al pasar el mouse, que es la regla de todo lo que se puede tocar:
             se dibuja con el contorno y se pinta cuando se lo toca. */
          <div className="escalera divide-y divide-borde-suave">
            {mensajes.map((mensaje) => (
              <Link
                key={mensaje.id}
                href={`/mensaje/${mensaje.id}`}
                className="block px-5 py-4 transition-colors hover:bg-velo"
              >
                <div className="flex items-start gap-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <InsigniaRiesgo nivel={mensaje.level} riesgo={mensaje.risk} />
                      <span className="truncate text-[14px] font-medium">
                        {mensaje.sender_display || mensaje.sender_email}
                      </span>
                      <span className="dato truncate text-tinta-tenue">
                        {mensaje.sender_email}
                      </span>
                      {mensaje.has_attachments && (
                        <span className="text-[12px] text-tinta-tenue">
                          con archivo adjunto
                        </span>
                      )}
                    </div>

                    {/* El asunto y el adelanto son lo unico que la politica de
                        visibilidad puede tapar. Cuando esta tapado se dice, en
                        lugar de dejar la fila con un hueco que se lee como un
                        correo sin asunto. */}
                    {mensaje.contenido === "oculto" ? (
                      <p className="mt-1.5 text-[13.5px] italic text-tinta-tenue">
                        · el contenido no se muestra acá ·
                      </p>
                    ) : (
                      <div className="mt-1.5 flex items-center gap-2">
                        <span className="truncate text-[14px]">{mensaje.subject}</span>
                        {/* Es un atributo del dato -como se trato este texto-,
                            no un estado que haya que atender: va en la pastilla
                            de Celeste Pampa, que clasifica sin opinar. Antes era
                            un antetitulo en mayusculas espaciadas repetido en
                            cada fila, que gritaba mas que el propio veredicto. */}
                        {mensaje.contenido === "anonimizado" && (
                          <span
                            className="shrink-0 rounded-full bg-pampa/30 px-2.5 py-0.5 text-[11.5px] font-medium text-pampa-texto"
                            title="Los CBU, CUIT y montos de este texto se reemplazaron por marcadores antes de mostrarlo."
                          >
                            datos tapados
                          </span>
                        )}
                      </div>
                    )}
                    <p className="mt-0.5 truncate text-[12.5px] text-tinta-tenue">
                      para {mensaje.mailbox}
                      {mensaje.contenido !== "oculto" && mensaje.preview
                        ? ` · ${mensaje.preview}`
                        : ""}
                    </p>

                    {/* El motivo se muestra en la fila cuando hay alerta: la
                        Seccion 2.1.2 documenta que hay menos de un minuto entre
                        recibir el correo y hacer clic. */}
                    {/* El motivo va sobre la superficie calida de Arena y con
                        un filete al costado: se lee como una nota al margen de
                        la fila y no como otro campo mas del correo. Antes era
                        una caja gris identica al resto y se perdia. */}
                    {mensaje.level && mensaje.level !== "limpio" && mensaje.explanation && (
                      /* El recorte va en un `span` interior y no en la caja.
                         Estaba en el mismo elemento que el relleno, y
                         `line-clamp` corta el contenido pero no el padding: la
                         tercera linea se dibujaba dentro de esos 8 px de abajo
                         y se veia cortada por la mitad. Con el recorte adentro,
                         el corte cae exactamente al final de la segunda linea.
                         Es el hallazgo que los cinco evaluadores levantaron por
                         separado. */
                      <div className="mt-2.5 rounded-r-campo border-l-2 border-arena/70 bg-arena-claro/50 px-3 py-2">
                        <span className="line-clamp-2 text-[12.5px] leading-relaxed text-tinta-suave">
                          {mensaje.explanation}
                        </span>
                      </div>
                    )}
                  </div>

                  <div className="shrink-0 text-right">
                    <p className="cifra text-[12px] text-tinta-tenue">
                      {fechaCorta(mensaje.received_at)}
                    </p>
                    {/* Aca iban los numeros de capa disparada -1 2 3 5-, en la
                        esquina de la fila. Se fueron al detalle, adentro de «Ver
                        como lo revisamos», donde cada capa aparece con nombre,
                        puntaje y evidencia. El numero solo no significa nada sin
                        la tabla de nombres, y el nombre vivia unicamente en el
                        `title`: inalcanzable con teclado y en tactil. En la
                        prueba con usuarios, de cinco participantes uno los
                        dedujo, otro pregunto dos veces y otro nunca entendio que
                        eran. */}
                    {/* Solo en datos sembrados: permite ver si el motor acerto.
                        El acierto se escribe, no se pinta: antes el fallo iba en
                        Rojo Tero, que esta reservado al riesgo critico, y ademas
                        dejaba la lectura a cargo del color. */}
                    {mensaje.ground_truth && (
                      <p
                        className={`mt-2 text-[11px] ${
                          coincide(mensaje) ? "text-limpio-texto" : "text-tinta-tenue"
                        }`}
                        title="Respuesta correcta de los correos de ejemplo"
                      >
                        {mensaje.ground_truth === "phishing" ? "ataque" : "legítimo"}
                        <span className="text-tinta-tenue">
                          {" · "}
                          {resultadoDelMotor(mensaje)}
                        </span>
                      </p>
                    )}
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}

        {mensajes.some((m) => m.ground_truth) && (
          <p className="mt-3.5 text-[12.5px] text-tinta-tenue">
            Al pie de cada fila, la respuesta correcta de los correos de ejemplo y si
            Tero coincidió. Sólo con datos de prueba.
          </p>
        )}
      </Contenido>
    </>
  );
}

export type { RiskLevel };
