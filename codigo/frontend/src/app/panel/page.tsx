"use client";

// Panel de administracion.
//
// Cubre lo que la Seccion 3.3 del informe pide: amenazas detectadas por tipo y
// por periodo, casillas mas atacadas, actividad por capa y estado general. Esta
// pensado para operarse sin formacion en seguridad, de acuerdo con la persona
// "Martin, socio gerente" de la Seccion 3.5, que delega lo tecnico.
//
// Sobre como se ve: esta pantalla tenia seis renglones en mayusculas espaciadas
// apilados y estaba dibujada entera en verde y crema. Las dos cosas se
// corrigieron segun `docs/marca-interfaz.md`:
//
//   1. Queda **un solo antetitulo** -el de la banda de estado, que es el que
//      encabeza la pantalla-. Los titulos de grupo pasaron a `h2` de verdad y
//      los rotulos de cifra y de columna a texto normal de 11-12 px en
//      minuscula. Apilados, los antetitulos no ordenan: hacen ruido.
//   2. Entra el **Celeste Pampa** en todo lo que es volumen o recuento -la
//      actividad por capa, el historial, los marcadores enmascarados, las barras
//      de correos recibidos- y el **Arena** en la banda calida de arriba. El
//      ambar, el naranja y el Rojo Tero no se tocan: son la escala de riesgo, y
//      gastarlos de adorno arruina la unica senal que esta pantalla no puede
//      perder.
//
// Sobre que dice: esta era la pantalla mas lejos de su usuario. El dueño entra
// una vez por semana a preguntarse "estamos tranquilos, y vale la pena", y lo
// primero que leia despues del recuento de amenazas era "Latencia promedio ·
// las cinco capas por correo". La latencia, el nombre del modelo y la actividad
// por capa son las tres cosas que a los autores del PFI nos interesan y al
// dueño no, asi que bajaron al pliegue "Ver como lo revisamos", enteras y a un
// clic. Lo que sube en su lugar es el historial, que si le habla: explica por
// que el sistema mejora con el tiempo.

import { useCallback, useEffect, useRef, useState } from "react";
import { useSesion } from "@/components/SesionProvider";
import {
  Aviso,
  Cargando,
  Contenido,
  Encabezado,
  Etiqueta,
  Pliegue,
  Tarjeta,
} from "@/components/ui";
import { api } from "@/lib/api";
import { NIVELES, RESPALDOS, cifra, fechaDiaMes } from "@/lib/riesgo";
import type { Dashboard } from "@/lib/types";

/** Rotulo de una cifra o de una columna. Texto normal, 11,5 px, en minuscula. */
const ROTULO = "text-[11.5px] font-normal leading-tight";

export default function PanelPage() {
  const { tenantId } = useSesion();
  const [datos, setDatos] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Descarta respuestas que llegaron tarde: sin esto, cambiar de cliente dos
  // veces seguidas puede dejar el panel de uno bajo el nombre del otro.
  const peticionActual = useRef(0);

  const cargar = useCallback(async () => {
    if (!tenantId) return;
    const miPeticion = ++peticionActual.current;
    setDatos(null);
    try {
      const respuesta = await api.dashboard();
      if (miPeticion !== peticionActual.current) return;
      if (respuesta.tenant_id !== tenantId) return;
      setDatos(respuesta);
      setError(null);
    } catch (excepcion) {
      if (miPeticion !== peticionActual.current) return;
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  }, [tenantId]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  if (error) {
    return (
      <Contenido>
        {/* `aparece` y no `entra`: el aviso esta dibujado con el velo de
            Critico, y lo que usa la escala de riesgo no se desplaza. */}
        <div className="aparece">
          <Aviso texto={error} tono="error" />
        </div>
      </Contenido>
    );
  }
  if (!datos) return <Cargando texto="Armando el resumen..." />;

  const maxDiario = Math.max(1, ...datos.daily.map((d) => d.total));
  const maxCapa = Math.max(1, ...datos.layer_activity.map((c) => c.triggered));
  const totalNiveles = Math.max(1, datos.by_level.reduce((suma, n) => suma + n.count, 0));

  return (
    <>
      <Encabezado
        titulo="Panel"
        descripcion={`${datos.tenant_name} · Tero revisó ${cifra(datos.scored_messages)} correos`}
      />

      {/* El ritmo vertical es uno solo: aire grande entre grupos (space-y-9) y
          aire chico entre el titulo del grupo y sus tarjetas. Antes cada grupo
          elegia el suyo y la pagina bajaba a saltos despareja. */}
      <Contenido className="space-y-9">
        {/* -- Banda de estado --------------------------------------------
            Es el unico antetitulo de la pantalla y encabeza la pantalla
            entera, que es para lo que sirve.

            Las cuatro cifras no valen lo mismo y antes se dibujaban en cuatro
            tarjetas identicas. Ahora la de amenazas ocupa su propio bloque
            calido en Arena y a un cuerpo mucho mayor, y las tres de soporte
            comparten una banda de papel dividida por filetes. */}
        <section className="space-y-3.5">
          <h2 className="text-[18px] leading-tight">Cómo venimos</h2>

          {/* El panel entero se monta de una sola vez, cuando la peticion
              vuelve: hasta ese momento hay un «Armando el resumen...». La
              escalera hace que las dos piezas de la banda se escriban una
              atras de la otra, que es el orden en que conviene leerlas
              -cuantos te avisamos, y sobre cuanto-. */}
          <div className="escalera grid items-stretch gap-4 lg:grid-cols-2">
            {/* La cifra de alertas no se pinta con la escala de riesgo: es un
                recuento, no el veredicto de un correo. Con naranja o rojo
                permanentes arriba de la pantalla, la alerta que de verdad
                importa deja de distinguirse. Va en Monte, que es el color de lo
                afirmativo, sobre la superficie calida de Arena.

                Se llamaba "Amenazas detectadas", que es una categoria, y ahora
                dice lo que efectivamente paso. "Frenados a tiempo" quedaria mas
                fuerte y seria mentira: Tero avisa, no bloquea, y el manual de
                marca es explicito en que no se vende lo que el producto no
                hace. */}
            <div className="rounded-bloque bg-arena-claro/70 px-6 py-5">
              <p className={`${ROTULO} text-tinta-suave`}>Correos que te avisamos</p>
              {/* Las tres cifras de la banda pasan por el mismo formateador.
                  Esta y la de al lado estaban una sin separador de miles y la
                  otra con el, a dos centimetros de distancia. */}
              <p className="cifra mt-2 text-[56px] leading-[0.9] text-monte">
                {cifra(datos.alerts)}
              </p>
              <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-suave">
                sobre {cifra(datos.total_messages)} que entraron
              </p>
            </div>

            {/* Aca habia tres celdas: latencia, historial y modelo semantico.
                Las dos primeras y la tercera eran datos para nosotros. Queda el
                historial, que es el unico que le dice algo al dueño -explica por
                que el sistema mejora solo con el tiempo-, y las otras dos bajaron
                al pliegue del pie. El historial es un volumen, no un estado: va
                en Celeste Pampa, el color del dato que no opina. */}
            {/* Las dos cifras de arriba son la misma clase de pieza -un numero
                con su rotulo- asi que van en la misma superficie. Antes una iba
                en Arena y la otra con contorno sobre el lienzo, y se leian como
                dos cosas distintas cuando son dos mitades de la misma lectura.
                Una cifra **dice** algo, no contiene nada: superficie, sin
                contorno. */}
            <div className="rounded-bloque bg-arena-claro/70 px-6 py-5">
              <p className={`${ROTULO} text-tinta-tenue`}>Correos que Tero ya conoce</p>
              <p className="cifra mt-2 text-[40px] leading-none text-monte">
                {cifra(datos.history_messages)}
              </p>
              <p className="mt-2 max-w-sm text-[12.5px] leading-relaxed text-tinta-tenue">
                Con eso sabe qué es normal en tu empresa.
              </p>
            </div>
          </div>

          <div className="grid items-start gap-5">
            <Tarjeta titulo="En qué quedó cada correo">
              <div className="space-y-4">
                {datos.by_level.map((item) => {
                  const estilo = NIVELES[item.level];
                  const porcentaje = (item.count / totalNiveles) * 100;
                  return (
                    <div key={item.level}>
                      <div className="flex items-baseline justify-between gap-3 text-[14px]">
                        <span className="flex items-center gap-2 font-medium">
                          <span
                            className={`h-2 w-2 rounded-full ${estilo.punto}`}
                            aria-hidden
                          />
                          {estilo.etiqueta}
                        </span>
                        {/* El recuento es la cifra de la fila: va en Bricolage
                            y a cuerpo grande para que la columna se lea de un
                            vistazo, que es lo que antes no pasaba. */}
                        <span className="cifra shrink-0 text-[21px] leading-none text-tinta">
                          {item.count}
                          <span className="ml-1.5 text-[12px] font-normal text-tinta-tenue">
                            {porcentaje.toFixed(0)}%
                          </span>
                        </span>
                      </div>
                      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-panel-alto">
                        <div
                          className={`h-full rounded-full ${estilo.barra}`}
                          style={{ width: `${Math.max(1, porcentaje)}%` }}
                        />
                      </div>
                      <p className="mt-1.5 text-[12px] leading-relaxed text-tinta-tenue">
                        {estilo.consigna}
                      </p>
                    </div>
                  );
                })}
              </div>
            </Tarjeta>

          </div>
        </section>

        {/* -- Donde y cuando pega ----------------------------------------- */}
        <section className="space-y-3.5">
          <h2 className="text-[18px] leading-tight">Quién lo recibe</h2>
          {/* Las dos tarjetas de la seccion entran escalonadas. El contenido
              de adentro no: el reparto por nivel y las columnas del grafico
              estan pintados con la escala de riesgo, y animarlos uno por uno
              convertiria la medida de un peligro en una animacion de carga. */}
          {/* `items-stretch` y no `items-start`: las dos tarjetas de la seccion
              llegan a la misma altura. La tabla de casillas crece con la
              cantidad de casillas y el grafico mide siempre lo mismo, asi que
              una terminaba bastante mas abajo que la otra y la fila se veia
              rota. Ahora el grafico se estira: su area de dibujo crece con el
              alto disponible en lugar de dejar un hueco debajo. */}
          <div className="escalera grid items-stretch gap-5 lg:grid-cols-2">
            {/* Pampa: la tabla es un recuento por casilla -cuantos llegaron y
                cuantos se marcaron-. Clasifica sin opinar, que es exactamente
                para lo que el manual reserva el celeste. */}
            <Tarjeta titulo="Las casillas que más reciben" tono="pampa">
              {datos.top_mailboxes.length === 0 ? (
                <p className="text-[14px] text-tinta-tenue">Sin datos.</p>
              ) : (
                /* Tabla propia y no la del sistema: la del sistema dibuja los
                   encabezados en antetitulo, y tres mayusculas espaciadas mas
                   en esta pantalla eran justamente el problema. Aca el
                   encabezado es texto normal de 11,5 px en minuscula. */
                <div className="overflow-x-auto">
                  <table className="w-full text-[14px]">
                    <thead>
                      <tr className="border-b border-borde-suave text-left align-bottom">
                        <th scope="col" className={`${ROTULO} pb-2 text-tinta-tenue`}>
                          Casilla
                        </th>
                        <th
                          scope="col"
                          className={`${ROTULO} pb-2 pl-4 text-right text-tinta-tenue`}
                        >
                          Marcados
                        </th>
                        <th
                          scope="col"
                          className={`${ROTULO} pb-2 pl-4 text-right text-tinta-tenue`}
                        >
                          El peor caso
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-borde-suave">
                      {datos.top_mailboxes.map((casilla) => (
                        <tr key={casilla.mailbox}>
                          <td className="py-3 pr-4">
                            <p className="dato truncate">{casilla.mailbox}</p>
                            {casilla.display_name && (
                              <p className="mt-0.5 text-[12.5px] text-tinta-tenue">
                                {casilla.display_name}
                              </p>
                            )}
                          </td>
                          <td className="cifra py-3 pl-4 text-right text-[17px] leading-none">
                            {casilla.alerts}
                            <span className="text-[12px] font-normal text-tinta-tenue">
                              /{casilla.total}
                            </span>
                          </td>
                          <td className="cifra py-3 pl-4 text-right text-[17px] leading-none">
                            {casilla.max_risk.toFixed(0)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Tarjeta>

            <Tarjeta
              titulo="Día por día"
              pie="En celeste, todo lo que entró. En naranja, lo que te avisamos."
              className="flex h-full flex-col [&>div:nth-child(2)]:flex-1"
            >
              {datos.daily.length === 0 ? (
                <p className="text-[14px] text-tinta-tenue">Sin datos.</p>
              ) : (
                /* El volumen recibido es un dato neutro, no un estado: va en el
                   celeste Pampa de la marca. El naranja queda reservado para la
                   porcion que si significa algo -las alertas-, que es lo unico
                   que tiene que saltar del grafico.

                   Dos arreglos de composicion: las columnas se topan a 72 px y
                   el grupo va centrado -con tres dias, barras a todo el ancho
                   parecian un error de maqueta- y hay una linea de base
                   dibujada, para que las columnas bajas se apoyen en algo en
                   lugar de flotar sueltas. */
                <div className="flex h-full flex-col">
                  <div className="flex h-full min-h-[232px] items-end justify-center gap-4 border-b border-borde">
                    {datos.daily.map((punto) => (
                      <div
                        key={punto.day}
                        className="relative flex h-full max-w-[72px] flex-1 items-end justify-center"
                      >
                        <div
                          className="w-full rounded-t-dato bg-pampa/55"
                          style={{ height: `${(punto.total / maxDiario) * 100}%` }}
                          title={`${cifra(punto.total)} correos`}
                        />
                        <div
                          className="absolute bottom-0 w-full rounded-t-dato bg-riesgoso/80"
                          style={{ height: `${(punto.alerts / maxDiario) * 100}%` }}
                          title={`${cifra(punto.alerts)} alertas`}
                        />
                      </div>
                    ))}
                  </div>
                  <div className="mt-1.5 flex justify-center gap-4">
                    {datos.daily.map((punto) => (
                      <span
                        key={punto.day}
                        className="cifra max-w-[72px] flex-1 text-center text-[10.5px] text-tinta-tenue"
                      >
                        {fechaDiaMes(punto.day)}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </Tarjeta>
          </div>
        </section>

        {Object.keys(datos.pii_markers_total).length > 0 && (
          <section className="space-y-3.5">
            <h2 className="text-[18px] leading-tight">Lo que nunca salió de tu empresa</h2>
            {/* Arena: esta tarjeta no informa un estado, explica una garantia
                -por que los valores reales nunca salieron-. Es el «lo que
                acompania» del manual. Se descarto `monte` aunque sea el bloque
                mas de marca de la pantalla: las pastillas de adentro son
                celeste sobre velo claro y sobre Verde Monte quedarian ilegibles. */}
            <Tarjeta
              // "Datos personales" y no "datos sensibles": es como los nombran
              // Privacidad, Analizar y el alta guiada. Dos nombres para lo
              // mismo en una promesa de privacidad obligan a preguntarse si
              // son dos cosas distintas.
              titulo="Datos personales que tapamos antes de analizar"
              tono="arena"
              pie="Se reemplazaron por una marca antes de que ningún modelo leyera el correo. Los valores reales no salieron de tus servidores."
            >
              <div className="flex flex-wrap gap-2">
                {Object.entries(datos.pii_markers_total).map(([tipo, cantidad]) => (
                  /* Cada marcador es un tipo de dato, no un estado: clasifica
                     sin opinar, asi que la pastilla va en Celeste Pampa. El
                     recuento adentro sigue en Monte porque es afirmativo -esto
                     se enmascaro- y no un nivel de riesgo. */
                  <span
                    key={tipo}
                    className="dato inline-flex items-center gap-2 rounded-dato bg-pampa/30 px-2.5 py-1 text-tinta-suave"
                  >
                    {tipo}
                    <span className="cifra text-[14px] text-monte">{cantidad}</span>
                  </span>
                ))}
              </div>
            </Tarjeta>
          </section>
        )}

        {/* -- Ver como lo revisamos -------------------------------------
            Todo lo que el motor hace y nadie fuera del equipo necesita leer
            primero. No se perdio nada: esta entero y a un clic. */}
        <Pliegue titulo="Ver cómo lo revisamos">
          <div className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-tarjeta bg-pampa-velo px-5 py-4">
                <p className={`${ROTULO} text-tinta-tenue`}>
                  Lo que tarda en revisar un correo
                </p>
                <p className="cifra mt-2 text-[26px] leading-none text-tinta">
                  {datos.mean_latency_ms.toFixed(0)}
                  <span className="ml-1 text-[14px] font-normal text-tinta-tenue">ms</span>
                </p>
                <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-tenue">
                  Las cinco capas, por correo.
                </p>
              </div>

              <div className="rounded-tarjeta bg-pampa-velo px-5 py-4">
                <p className={`${ROTULO} text-tinta-tenue`}>Modelo de lectura del texto</p>
                {/* No es una cifra: es el nombre del modelo. Va en la
                    tipografia de marca pero a cuerpo de texto, para no
                    competir con el numero de al lado. */}
                <p className="display mt-2 text-[19px] leading-tight text-monte">
                  {RESPALDOS[datos.semantic_backend] ?? datos.semantic_backend}
                </p>
                <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-tenue">
                  Entiende de qué habla el correo. Entrenado en español.
                </p>
              </div>
            </div>

          <Tarjeta
            titulo="Actividad por capa"
            pie="Sirve para ver si alguna capa está muda o está gritando de más."
          >
            {/* Escalera: son cinco barras del mismo tipo que se leen de arriba
                abajo, y escalonarlas da el orden de lectura. Se puede animar
                sin reparos porque la actividad de una capa es un recuento en
                Celeste Pampa, no un nivel de riesgo. Vive dentro de un
                pliegue, asi que la animacion arranca cuando se despliega: el
                `details` cerrado no dibuja su contenido. */}
            <div className="escalera space-y-4">
              {datos.layer_activity.map((capa) => (
                <div key={capa.layer}>
                  <div className="flex items-baseline justify-between gap-3 text-[14px]">
                    <span className="truncate">
                      <span className="text-tinta-tenue">Capa {capa.layer}</span>
                      <span className="mx-1.5 text-tinta-tenue">·</span>
                      {capa.name}
                    </span>
                    <span className="cifra shrink-0 text-[21px] leading-none text-tinta">
                      {capa.triggered}
                      <span className="ml-1.5 text-[12px] font-normal text-tinta-tenue">
                        prom {capa.mean_score.toFixed(2)}
                      </span>
                    </span>
                  </div>
                  {/* La actividad de una capa no es riesgo: cuenta cuantas
                      veces aporto una senal. Es un recuento, asi que la barra
                      va en Celeste Pampa -el dato neutro de la marca- y no en
                      la escala de niveles ni en el verde de la accion. */}
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-panel-alto">
                    <div
                      className="h-full rounded-full bg-pampa"
                      style={{ width: `${(capa.triggered / maxCapa) * 100}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </Tarjeta>
          </div>
        </Pliegue>

        {datos.top_scenarios.length > 0 && (
          <Pliegue titulo="Cómo le fue con los casos de prueba">
            <Tarjeta
              titulo="Escenarios de prueba"
              // "Los correos de ejemplo" es como los llama el alta guiada, que
              // es donde se eligen. "Buzon de ejemplo" era un tercer nombre
              // -ademas de "casilla" y de "bandeja"- para algo que el usuario
              // ya conocia por otro.
              pie="Compara lo que decidió Tero contra la respuesta correcta de cada caso. Sólo con los correos de ejemplo."
            >
              <div className="overflow-x-auto">
                <table className="w-full text-[14px]">
                  <thead>
                    <tr className="border-b border-borde-suave text-left align-bottom">
                      <th scope="col" className={`${ROTULO} pb-2 pr-4 text-tinta-tenue`}>
                        Caso
                      </th>
                      <th scope="col" className={`${ROTULO} pb-2 pr-4 text-tinta-tenue`}>
                        Respuesta correcta
                      </th>
                      <th
                        scope="col"
                        className={`${ROTULO} pb-2 pr-4 text-right text-tinta-tenue`}
                      >
                        Riesgo
                      </th>
                      <th scope="col" className={`${ROTULO} pb-2 pr-4 text-tinta-tenue`}>
                        Nivel
                      </th>
                      <th
                        scope="col"
                        className={`${ROTULO} pb-2 text-center text-tinta-tenue`}
                      >
                        ¿Coincidió?
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde-suave">
                    {datos.top_scenarios.map((item) => (
                      <tr key={item.escenario}>
                        <td className="dato py-3 pr-4">{item.escenario}</td>
                        <td className="py-3 pr-4 text-[13px] text-tinta-suave">
                          {item.verdad}
                        </td>
                        <td className="cifra py-3 pr-4 text-right text-[17px] leading-none">
                          {item.riesgo.toFixed(0)}
                        </td>
                        <td className="py-3 pr-4 text-[13px]">{item.nivel}</td>
                        {/* El acierto se escribe. Antes era un tilde verde contra
                            una cruz en Rojo Tero: el rojo esta reservado al riesgo
                            critico, y un simbolo de color solo deja afuera a quien
                            no lo distingue. */}
                        <td className="py-3 text-center">
                          {item.acierto ? (
                            <Etiqueta tono="exito">sí</Etiqueta>
                          ) : (
                            <Etiqueta>no</Etiqueta>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Tarjeta>
          </Pliegue>
        )}
      </Contenido>
    </>
  );
}
