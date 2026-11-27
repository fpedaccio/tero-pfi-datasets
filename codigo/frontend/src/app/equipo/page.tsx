"use client";

// Equipo: las casillas que Tero analiza.
//
// "Casilla" y "cuenta" son cosas distintas y se separan a proposito en dos
// pantallas. Una casilla es una direccion **analizada**: se evalua lo que le
// llega. Una cuenta es una persona que **entra** al panel. En una PyME chica
// suelen ser la misma persona, y por eso se confunden; el tecnico de afuera que
// administra treinta clientes no tiene casilla en ninguno.
//
// En los textos visibles de esta pantalla no se habla de "vigilar": el producto
// se apoya en que esto no es vigilancia, y decirlo en la interfaz lo contradice.

import { useCallback, useEffect, useState } from "react";
import { SoloRol } from "@/components/Permiso";
import { useSesion } from "@/components/SesionProvider";
import {
  Area,
  Aviso,
  Boton,
  Campo,
  Cargando,
  Cifra,
  Contenido,
  Dialogo,
  Encabezado,
  Etiqueta,
  Interruptor,
  Selector,
  Tabla,
  Tarjeta,
  Vacio,
} from "@/components/ui";
import { api } from "@/lib/api";
import { AREAS, etiquetaDeArea } from "@/lib/vocabulario";
import type { MailboxInfo } from "@/lib/types";

// La lista de areas vive en lib/vocabulario.ts y no aca: el alta guiada
// mostraba el valor crudo de este mismo campo -"administracion", sin acento y
// en minuscula- mientras esta pantalla mostraba la etiqueta. Con una sola
// fuente, la casilla se llama igual donde se la cargue.

const VACIA: MailboxInfo = {
  id: 0,
  email: "",
  display_name: "",
  role: "empleado",
  is_high_value: false,
  messages: 0,
  alerts: 0,
  domain_outside_tenant: false,
};

export default function EquipoPage() {
  // Alta y baja de casillas analizadas: configuracion de la empresa.
  return (
    <SoloRol minimo="administrador" titulo="Equipo">
      <Equipo />
    </SoloRol>
  );
}

function Equipo() {
  const { tenantId, tenant } = useSesion();
  const [casillas, setCasillas] = useState<MailboxInfo[] | null>(null);
  const [edicion, setEdicion] = useState<MailboxInfo | null>(null);
  const [importando, setImportando] = useState(false);
  const [texto, setTexto] = useState("");
  const [rolPorDefecto, setRolPorDefecto] = useState("empleado");
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);

  const cargar = useCallback(async () => {
    if (!tenantId) return;
    setCasillas(null);
    try {
      setCasillas(await api.mailboxes());
      setError(null);
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
      setCasillas([]);
    }
  }, [tenantId]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const guardar = async () => {
    if (!tenantId || !edicion) return;
    setTrabajando(true);
    setError(null);
    try {
      const cuerpo = {
        email: edicion.email.trim(),
        display_name: edicion.display_name,
        role: edicion.role,
        is_high_value: edicion.is_high_value,
      };
      if (edicion.id === 0) {
        await api.crearCasilla(cuerpo);
        setAviso(`Agregamos ${cuerpo.email}.`);
      } else {
        await api.actualizarCasilla(edicion.id, cuerpo);
        setAviso(`Actualizamos ${cuerpo.email}.`);
      }
      setEdicion(null);
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setTrabajando(false);
    }
  };

  const eliminar = async (casilla: MailboxInfo) => {
    if (!tenantId) return;
    try {
      await api.eliminarCasilla(casilla.id);
      // El aviso dice que los correos siguen ahi despues de quitar la casilla:
      // sin esa frase parece un error y alguien va a pedir que se borren, que es
      // justo lo que dejaria al motor sin lo que aprendio.
      setAviso(
        `Dejamos de analizar ${casilla.email}. Los correos que ya entraron se conservan.`,
      );
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  const importar = async () => {
    if (!tenantId || !texto.trim()) return;
    setTrabajando(true);
    try {
      const salida = await api.importarCasillas(texto, rolPorDefecto);
      setCasillas(salida.mailboxes);
      setTexto("");
      setImportando(false);
      // Los "(s)" eran del programador: el plural se resuelve aca para que el
      // aviso se lea como una frase.
      setAviso(
        `${salida.created} ${salida.created === 1 ? "nueva" : "nuevas"}, ` +
          `${salida.updated} ${salida.updated === 1 ? "actualizada" : "actualizadas"}` +
          (salida.rejected.length
            ? `. No entendimos: ${salida.rejected.join(", ")}`
            : "."),
      );
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setTrabajando(false);
    }
  };

  if (casillas === null) return <Cargando texto="Cargando el equipo..." />;

  const criticas = casillas.filter((c) => c.is_high_value).length;
  const conAlertas = casillas.filter((c) => c.alerts > 0).length;

  return (
    <>
      <Encabezado
        titulo="Equipo"
        descripcion={
          tenant
            ? `Las casillas de ${tenant.name} que Tero analiza`
            : "Las casillas que Tero analiza"
        }
        acciones={
          <>
            {/* Mismo par que en Contexto y con los mismos dos iconos: son la
                misma operacion sobre otra lista, y repetir el dibujo es lo que
                hace que se reconozca de una pantalla a la otra. */}
            <Boton onClick={() => setImportando(true)} icono="importar">
              Importar lista
            </Boton>
            <Boton
              variante="primario"
              onClick={() => setEdicion({ ...VACIA })}
              icono="mas"
            >
              Agregar casilla
            </Boton>
          </>
        }
      />

      <Contenido className="space-y-6">
        {error && <Aviso texto={error} tono="error" />}
        {/* El aviso de lo que acaba de pasar -se agrego una casilla, se quito,
            entro una lista importada- entra en lugar de aparecer de golpe: es
            la unica confirmacion de que la accion surtio efecto y aparece
            arriba de todo, lejos del boton que la disparo. El movimiento es lo
            que lleva la vista hasta ahi. El envoltorio existe porque Aviso no
            recibe clases y la pieza es compartida. No se anima el error, que
            va en Rojo Tero: la escala de riesgo no se mueve. */}
        {aviso && (
          <div className="entra">
            <Aviso
              texto={aviso}
              tono="exito"
              accion={
                <Boton tamano="chico" variante="sutil" onClick={() => setAviso(null)}>
                  Cerrar
                </Boton>
              }
            />
          </div>
        )}

        {/* El recuento sin juicio -cuantas casillas hay- va en Celeste Pampa,
            que es el color del dato neutro. Las dos cifras que si dicen algo
            de la empresa quedan en Verde Monte. Asi la fila deja de ser una
            hilera de tres numeros iguales sin tocar la escala de riesgo. */}
        {/* Escalera en la fila de cifras: son tres tarjetas hermanas que se
            leen de izquierda a derecha, y escalonarlas marca ese orden sin
            decir nada. Corre una sola vez, al entrar a la pantalla: las cifras
            se recalculan con la lista pero el contenedor no se vuelve a
            montar, asi que guardar una casilla no las hace bailar. */}
        <div className="escalera grid gap-3 sm:grid-cols-3">
          <Cifra
            valor={casillas.length}
            etiqueta="Casillas"
            detalle="direcciones que analizamos"
          />
          {/* La etiqueta pasa a ser el criterio y el detalle el porque: antes
              estaban al reves y "criticas" no se podia interpretar sin leer el
              detalle. */}
          <Cifra
            valor={criticas}
            etiqueta="Manejan pagos"
            detalle="las que un estafador apunta primero"
          />
          <Cifra
            valor={conAlertas}
            etiqueta="Con alertas"
            detalle="recibieron al menos un correo marcado"
          />
        </div>

        {casillas.length === 0 ? (
          <Vacio
            ilustracion="equipo"
            titulo="Todavía no cargaste ninguna casilla"
            descripcion="Sin casillas, Tero no sabe a quién proteger. Cargalas de a una o pegá la lista entera."
            accion={
              <>
                <Boton
                  variante="primario"
                  onClick={() => setEdicion({ ...VACIA })}
                  icono="mas"
                >
                  Agregar la primera
                </Boton>
                <Boton onClick={() => setImportando(true)} icono="importar">
                  Importar lista
                </Boton>
              </>
            }
          />
        ) : (
          <Tarjeta
            /* En papel, no en celeste. Es la lista principal de la
               pantalla: el tono destaca una pieza contra las demas, y
               aca no hay demas. Pintarla deja la pantalla entera de un
               color y el recurso pierde sentido. */
            // La tarjeta lleva titulo aunque sea la unica de la pantalla: una
            // tabla suelta sobre papel no dice de que es la lista, y el encabezado
            // de pagina queda arriba de todo, fuera del campo visual al hacer
            // scroll sobre treinta filas.
            titulo="Casillas"
            /* Sin descripcion: "las casillas de X que Tero analiza" ya esta en
               el encabezado de la pantalla, dos lineas mas arriba. */
            /* El pie pasa de descripcion a instruccion, y "BEC" sale de la
               interfaz entera: queda su definicion, que es lo unico que el
               usuario necesita para decidir a quien marcar. */
            pie="Marcá las casillas que pueden pagar o cambiar un CBU: las priorizamos."
          >
            <Tabla
              columnas={[
                "Casilla",
                "Área",
                { texto: "Correos", alinear: "der" },
                { texto: "Alertas", alinear: "der" },
                { texto: "", alinear: "der" },
              ]}
            >
              {casillas.map((casilla) => (
                <tr key={casilla.id} className="align-middle">
                  <td className="py-4 pr-4">
                    <p className="flex flex-wrap items-center gap-2">
                      <span className="text-[14.5px] font-medium">
                        {casilla.display_name || casilla.email}
                      </span>
                      {/* Manejar pagos es un atributo permanente de la casilla, no
                          una alerta: va en Monte. El ambar queda para lo que de
                          verdad esta fuera de lugar -un dominio ajeno a la empresa-,
                          que es lo que hay que mirar al recorrer la lista. */}
                      {casilla.is_high_value && <Etiqueta tono="acento">pagos</Etiqueta>}
                      {/* En Celeste Pampa, como en el paso 2 del alta. La
                          misma pastilla salia ambar aca y celeste alla: que
                          una casilla este fuera de los dominios declarados es
                          un atributo de la direccion, no un veredicto sobre un
                          correo, y el ambar es el segundo escalon de la escala
                          de riesgo. Gastarlo en una tabla de configuracion es
                          lo que hace que suene mas flojo en la bandeja. */}
                      {casilla.domain_outside_tenant && (
                        <Etiqueta tono="dato">fuera de tu dominio</Etiqueta>
                      )}
                    </p>
                    <p className="dato mt-1 text-tinta-tenue">{casilla.email}</p>
                  </td>
                  <td className="py-4 pr-4">
                    {/* El area es el caso de libro del dato neutro: clasifica la
                        casilla y no dice nada sobre su riesgo. Celeste Pampa. */}
                    <Etiqueta tono="dato">{etiquetaDeArea(casilla.role)}</Etiqueta>
                  </td>
                  <td className="cifra py-4 pr-4 text-right text-tinta-suave">
                    {casilla.messages}
                  </td>
                  {/* Misma tinta que la columna «Correos» de al lado. Las
                      alertas iban en naranja: dos cifras de la misma fila con
                      dos colores distintos, y el naranja es un nivel de la
                      escala de riesgo, no el color de un recuento. En la tabla
                      de casillas del panel el mismo par de numeros ya se dibuja
                      sin color. El cero se queda en tinta tenue, que es ausencia
                      de dato y no un estado. */}
                  <td className="cifra py-4 pr-4 text-right">
                    {casilla.alerts > 0 ? (
                      <span className="text-tinta-suave">{casilla.alerts}</span>
                    ) : (
                      <span className="text-tinta-tenue">0</span>
                    )}
                  </td>
                  <td className="py-4 text-right">
                    <div className="flex justify-end gap-1.5">
                      <Boton tamano="chico" onClick={() => setEdicion(casilla)}>
                        Editar
                      </Boton>
                      <Boton
                        tamano="chico"
                        variante="sutil"
                        onClick={() => eliminar(casilla)}
                      >
                        Quitar
                      </Boton>
                    </div>
                  </td>
                </tr>
              ))}
            </Tabla>
          </Tarjeta>
        )}
      </Contenido>

      <Dialogo
        abierto={edicion !== null}
        onCerrar={() => setEdicion(null)}
        titulo={edicion?.id === 0 ? "Agregar casilla" : "Editar casilla"}
        descripcion="Con la dirección alcanza. El nombre nos deja detectar a quien firme con él desde otra dirección."
        pie={
          <>
            <Boton variante="sutil" onClick={() => setEdicion(null)}>
              Cancelar
            </Boton>
            <Boton
              variante="primario"
              onClick={guardar}
              disabled={trabajando || !edicion?.email.trim()}
              icono="guardar"
            >
              {trabajando ? "Guardando..." : "Guardar"}
            </Boton>
          </>
        }
      >
        {edicion && (
          <div className="space-y-5">
            <Campo
              etiqueta="Dirección de correo"
              valor={edicion.email}
              onChange={(email) => setEdicion({ ...edicion, email })}
              placeholder="pagos@andina.com.ar"
              requerido
              mono
              autoFocus
            />
            <Campo
              etiqueta="Nombre y apellido"
              valor={edicion.display_name}
              onChange={(display_name) => setEdicion({ ...edicion, display_name })}
              placeholder="Carla Bianchi"
            />
            <Selector
              etiqueta="Área"
              valor={edicion.role}
              onChange={(role) => setEdicion({ ...edicion, role })}
              opciones={AREAS}
            />
            <div className="border-t border-borde-suave pt-4">
              <Interruptor
                etiqueta="Maneja pagos"
                descripcion="Puede pagar, firmar o cambiar un CBU."
                activo={edicion.is_high_value}
                onChange={(is_high_value) => setEdicion({ ...edicion, is_high_value })}
              />
            </div>
          </div>
        )}
      </Dialogo>

      <Dialogo
        abierto={importando}
        onCerrar={() => setImportando(false)}
        titulo="Importar casillas"
        descripcion="Una por línea: la dirección sola, o «Nombre <dirección>, área». Si alguna no se entiende, te avisamos y las demás entran igual."
        pie={
          <>
            <Boton variante="sutil" onClick={() => setImportando(false)}>
              Cancelar
            </Boton>
            <Boton
              variante="primario"
              onClick={importar}
              disabled={trabajando || !texto.trim()}
              icono="importar"
            >
              {trabajando ? "Importando..." : "Importar"}
            </Boton>
          </>
        }
      >
        <div className="space-y-5">
          <Area
            etiqueta="Lista de casillas"
            valor={texto}
            onChange={setTexto}
            filas={8}
            mono
            placeholder={
              "Carla Bianchi <pagos@andina.com.ar>, administracion\ncompras@andina.com.ar\nMartin Bilbao <direccion@andina.com.ar>, direccion"
            }
          />
          <Selector
            etiqueta="Área para las líneas que no la aclaren"
            valor={rolPorDefecto}
            onChange={setRolPorDefecto}
            opciones={AREAS}
          />
        </div>
      </Dialogo>
    </>
  );
}
