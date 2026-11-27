"use client";

// Contexto organizacional: con quien opera la empresa.
//
// Esta pantalla no es una agenda de contactos. Lo que se declara aca **entra al
// conocimiento del tenant y configura el motor**:
//
// - El dominio de cada contraparte se suma al conjunto de referencia de la
//   capa 3, que es contra lo que mide el parecido de un dominio entrante. Sin
//   referencia no hay homografo posible de detectar: `quimlcadelsur.com.ar` solo
//   es sospechoso si el sistema sabe que existe `quimicadelsur.com.ar`.
// - El nombre del contacto declarado se registra como nombre visible legitimo de
//   esa direccion, asi que un correo firmado con ese nombre desde otra direccion
//   activa la deteccion de suplantacion de nombre visible.
//
// Es la respuesta al arranque en frio: una empresa que se conecta hoy no tiene
// noventa dias de historial, y sin historial las capas 2 y 3 no tienen contra
// que comparar. Declarar diez proveedores cubre ese hueco desde el primer correo.
//
// **La palabra "contraparte" ya no se dice en pantalla.** En la prueba con
// usuarios ninguno de los tres perfiles supo que era, al punto de que esta misma
// pantalla habia tenido que titular una tarjeta "Esto no es una agenda de
// contactos" para desmentir lo que el usuario asumia. Ahora se dice "proveedores
// y clientes", que es lo que el usuario carga. El modelo de datos, la API y las
// variables de este archivo siguen diciendo `contraparte`: los dos vocabularios
// conviven a proposito y no hay que unificarlos.
//
// El nombre en la navegacion sigue siendo "Contexto" y vive en `Shell.tsx`, que
// esta fuera del alcance de este cambio.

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
import { OPCIONES_DE_TIPO, etiquetaDeTipo } from "@/lib/vocabulario";
import type { Contraparte, SugerenciaDeContraparte, TipoDeContraparte } from "@/lib/types";

// La lista de tipos vive en lib/vocabulario.ts. Esta pantalla y el paso 3 del
// alta tenian cada una la suya y ya se habian separado: aca "servicio" era
// "Servicio" a secas, y alla "Servicio (luz, internet, seguros)".

const VACIA: Contraparte = {
  id: 0,
  name: "",
  domain: "",
  email: "",
  contact_name: "",
  kind: "proveedor",
  handles_payments: true,
  notes: "",
  origin: "declarada",
  created_at: new Date().toISOString(),
  observed_messages: 0,
};

export default function ContextoPage() {
  // Las contrapartes declaradas son configuracion del motor: de administrador.
  return (
    <SoloRol minimo="administrador" titulo="Contexto">
      <Contexto />
    </SoloRol>
  );
}

function Contexto() {
  const { tenantId, tenant } = useSesion();
  const [contrapartes, setContrapartes] = useState<Contraparte[] | null>(null);
  const [sugerencias, setSugerencias] = useState<SugerenciaDeContraparte[]>([]);
  const [edicion, setEdicion] = useState<Contraparte | null>(null);
  const [importando, setImportando] = useState(false);
  const [texto, setTexto] = useState("");
  const [tipoPorDefecto, setTipoPorDefecto] = useState<TipoDeContraparte>("proveedor");
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);

  const cargar = useCallback(async () => {
    if (!tenantId) return;
    setContrapartes(null);
    try {
      const [lista, sugeridas] = await Promise.all([
        api.contrapartes(),
        api.sugerenciasDeContraparte().catch(() => []),
      ]);
      setContrapartes(lista);
      setSugerencias(sugeridas);
      setError(null);
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
      setContrapartes([]);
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
        name: edicion.name.trim() || edicion.domain.trim(),
        domain: edicion.domain.trim(),
        email: edicion.email.trim(),
        contact_name: edicion.contact_name.trim(),
        kind: edicion.kind,
        handles_payments: edicion.handles_payments,
        notes: edicion.notes,
      };
      if (edicion.id === 0) {
        await api.crearContraparte(cuerpo);
        setAviso(`${cuerpo.name} quedó cargada. Ya comparamos contra su dominio.`);
      } else {
        await api.actualizarContraparte(edicion.id, cuerpo);
        setAviso(`Actualizamos ${cuerpo.name}.`);
      }
      setEdicion(null);
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setTrabajando(false);
    }
  };

  // Quitar avisa, igual que en Equipo y en Cuentas.
  //
  // Era el unico boton destructivo del producto que no decia nada: la fila
  // desaparecia y listo. Y es el que mas lo necesita, porque lo que se pierde
  // no es una ficha de agenda sino la referencia contra la que la capa 3 mide
  // los dominios parecidos; el aviso lo dice, como el de Equipo dice que los
  // correos ya analizados se conservan.
  const eliminar = async (fila: Contraparte) => {
    if (!tenantId) return;
    setError(null);
    try {
      await api.eliminarContraparte(fila.id);
      setAviso(
        `Quitamos ${fila.name}. Dejamos de comparar contra su dominio: si alguien lo imita, no lo vamos a notar.`,
      );
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  const aceptarSugerencia = async (sugerencia: SugerenciaDeContraparte) => {
    if (!tenantId) return;
    try {
      await api.crearContraparte({
        name: sugerencia.name,
        domain: sugerencia.domain,
        email: sugerencia.email,
        kind: "proveedor",
        handles_payments: true,
      });
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  const importar = async () => {
    if (!tenantId || !texto.trim()) return;
    setTrabajando(true);
    try {
      const lista = await api.importarContrapartes(texto, tipoPorDefecto);
      setContrapartes(lista);
      setTexto("");
      setImportando(false);
      // Decia "Cargamos N", y la N es el total de la lista que vuelve, no lo
      // que acaba de entrar: la misma importacion anunciaba en Equipo cuantas
      // eran nuevas y aca daba un numero que no se podia interpretar. El
      // valor no se toca -no hay otro en la respuesta-; se dice lo que es.
      setAviso(
        `Listo. Quedaron ${lista.length} ${lista.length === 1 ? "cargado" : "cargados"}.`,
      );
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setTrabajando(false);
    }
  };

  if (contrapartes === null) return <Cargando texto="Cargando el contexto..." />;

  const conPagos = contrapartes.filter((c) => c.handles_payments).length;
  const confirmadas = contrapartes.filter((c) => c.observed_messages > 0).length;

  return (
    <>
      <Encabezado
        titulo="Contexto"
        descripcion={
          tenant
            ? `Los proveedores, clientes y organismos con los que trabaja ${tenant.name}`
            : "Con quién trabaja tu empresa"
        }
        acciones={
          <>
            {/* Las dos acciones del encabezado llevan icono porque hacen
                cosas distintas con la misma lista -una la trae pegada de
                afuera y la otra agrega de a uno- y de lejos las dos pildoras
                eran iguales. La flecha hacia adentro y el mas las separan
                antes de leerlas. */}
            <Boton onClick={() => setImportando(true)} icono="importar">
              Importar lista
            </Boton>
            <Boton
              variante="primario"
              onClick={() => setEdicion({ ...VACIA })}
              icono="mas"
            >
              Agregar
            </Boton>
          </>
        }
      />

      <Contenido className="space-y-6">
        {/* Arena: es la tarjeta que explica de que se trata la pantalla y la
            unica que no se opera. La superficie calida la separa de las que si
            tienen controles, sin pedirle un borde mas fuerte. El tono reemplaza
            al fondo escrito a mano: la superficie la decide el sistema, no la
            pantalla, asi que arena significa lo mismo en las cinco donde
            aparece. */}
        <Tarjeta tono="arena" titulo="Por qué conviene cargarlos">
          <p className="text-[14px] leading-relaxed text-tinta-suave">
            Tero marca a <span className="dato">quimlcadelsur.com.ar</span> sólo si antes
            supo que el bueno es <span className="dato">quimicadelsur.com.ar</span>. Lo
            mismo con las personas: cargás a Marisa López y un correo firmado con su
            nombre desde otra dirección queda marcado.
          </p>
        </Tarjeta>

        {error && <Aviso texto={error} tono="error" />}
        {/* Entra: es el resultado de lo que acaba de hacerse -una contraparte
            cargada, o el "Cargamos N" de una lista importada- y aparece arriba
            de todo, mientras el dialogo desde el que se importo ya se cerro.
            Sin movimiento el resultado de la importacion pasa inadvertido. El
            envoltorio esta porque Aviso no toma clases; el error queda quieto
            porque va en Rojo Tero. */}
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

        {/* Las tres cifras entran escalonadas, de izquierda a derecha, una sola
            vez al abrir la pantalla. */}
        <div className="escalera grid gap-3 sm:grid-cols-3">
          {/* Las tres se dibujan igual: misma superficie y misma tinta. El
              comentario anterior describia un reparto -una en celeste, dos en
              Monte- que ya no existe: `Cifra` perdio su prop de acento
              justamente porque la misma clase de dato no puede tener dos
              colores uno al lado del otro. */}
          <Cifra
            valor={contrapartes.length}
            etiqueta="Cargadas"
            detalle="con las que comparamos"
          />
          <Cifra
            valor={conPagos}
            etiqueta="Operan pagos"
            detalle="un pedido de cambio de CBU pesa más"
          />
          <Cifra
            valor={confirmadas}
            etiqueta="Ya te escribieron"
            detalle="las vimos en tu correo"
          />
        </div>

        {sugerencias.length > 0 && (
          // Queda en papel a proposito aunque sea una lista de volumenes: el
          // Celeste Pampa ya esta adentro, fila por fila. Si la tarjeta tomara
          // el mismo tono, las filas dejarian de verse como piezas aparte y se
          // perderia lo unico que el color esta diciendo aca.
          <Tarjeta
            titulo="Estos ya te escriben"
            descripcion="Dominios que ya le escriben a tu empresa y todavía no cargaste, ordenados por cantidad de correos. Conviene empezar por arriba."
          >
            {/* Celeste Pampa: cada fila es un volumen observado -cuantos correos,
                cuantos remitentes-, dato neutro que clasifica sin opinar. Sobre
                la superficie gris eran una lista mas. */}
            {/* Escalera: es una lista ordenada por cantidad de correos y la
                instruccion es empezar por arriba, asi que entrar en ese mismo
                orden refuerza por donde se la recorre. Cada fila se anima al
                montarse, de modo que la lista se escalona al cargar la
                pantalla y las que quedan despues de aceptar una no se vuelven
                a mover. */}
            <ul className="escalera space-y-2">
              {sugerencias.map((sugerencia) => (
                <li
                  key={sugerencia.domain}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-campo bg-pampa-velo px-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="text-[14px] font-medium">{sugerencia.name}</p>
                    <p className="dato mt-0.5 text-tinta-tenue">
                      {/* El "(s)" del plural es del programador: el usuario lee
                          una u otra forma, no las dos a la vez. */}
                      {sugerencia.domain} · {sugerencia.messages} correos ·{" "}
                      {sugerencia.mailboxes}{" "}
                      {sugerencia.mailboxes === 1 ? "remitente" : "remitentes"}
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-1.5">
                    <Boton tamano="chico" onClick={() => aceptarSugerencia(sugerencia)}>
                      Sí, lo conozco
                    </Boton>
                    <Boton
                      tamano="chico"
                      variante="sutil"
                      onClick={() =>
                        setEdicion({
                          ...VACIA,
                          name: sugerencia.name,
                          domain: sugerencia.domain,
                          email: sugerencia.email,
                        })
                      }
                    >
                      Editar antes
                    </Boton>
                  </div>
                </li>
              ))}
            </ul>
          </Tarjeta>
        )}

        {contrapartes.length === 0 ? (
          <Vacio
            ilustracion="contrapartes"
            titulo="Todavía no cargaste proveedores"
            descripcion="Un dominio que imite a un proveedor que Tero no conoce pasa sin que lo note. Cargá los principales."
            accion={
              <Boton
                variante="primario"
                onClick={() => setEdicion({ ...VACIA })}
                icono="mas"
              >
                Agregar la primera
              </Boton>
            }
          />
        ) : (
          <Tarjeta
            titulo="Cargados"
            pie="«Todavía no escribió» no es un error: el dominio nos sirve igual para comparar."
          >
            <Tabla
              columnas={[
                "Empresa",
                "Qué es",
                { texto: "Correos recibidos", alinear: "der" },
                { texto: "", alinear: "der" },
              ]}
            >
              {contrapartes.map((fila) => (
                <tr key={fila.id}>
                  <td className="py-4 pr-4">
                    <p className="flex flex-wrap items-center gap-2">
                      <span className="text-[14.5px] font-medium">{fila.name}</span>
                      {/* "Opera pagos" es un dato declarado de la relacion, no un
                          estado de alerta: va en Monte. En ambar, una lista de
                          proveedores normales se veria como una lista de
                          problemas. */}
                      {fila.handles_payments && <Etiqueta tono="acento">pagos</Etiqueta>}
                    </p>
                    <p className="dato mt-1 text-tinta-tenue">
                      {fila.domain}
                      {fila.contact_name && ` · ${fila.contact_name}`}
                    </p>
                  </td>
                  <td className="py-4 pr-4">
                    {/* El tipo de contraparte clasifica sin opinar -proveedor,
                        banco, organismo-: Celeste Pampa, el dato neutro. */}
                    <Etiqueta tono="dato">
                      {etiquetaDeTipo(fila.kind)}
                    </Etiqueta>
                  </td>
                  <td className="cifra py-4 pr-4 text-right text-tinta-suave">
                    {fila.observed_messages > 0 ? (
                      fila.observed_messages
                    ) : (
                      <span className="text-[13px] font-sans text-tinta-tenue">
                        todavía no escribió
                      </span>
                    )}
                  </td>
                  <td className="py-4 text-right">
                    <div className="flex justify-end gap-1.5">
                      <Boton tamano="chico" onClick={() => setEdicion(fila)}>
                        Editar
                      </Boton>
                      <Boton
                        tamano="chico"
                        variante="sutil"
                        onClick={() => eliminar(fila)}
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
        titulo={edicion?.id === 0 ? "Agregar proveedor o cliente" : "Editar"}
        descripcion="Alcanza con el dominio o una dirección de correo."
        pie={
          <>
            <Boton variante="sutil" onClick={() => setEdicion(null)}>
              Cancelar
            </Boton>
            <Boton
              variante="primario"
              onClick={guardar}
              disabled={trabajando || !(edicion?.domain.trim() || edicion?.email.trim())}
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
              etiqueta="Nombre de la empresa"
              valor={edicion.name}
              onChange={(name) => setEdicion({ ...edicion, name })}
              placeholder="Química del Sur SA"
              autoFocus
            />
            <Campo
              etiqueta="Dominio"
              valor={edicion.domain}
              onChange={(domain) => setEdicion({ ...edicion, domain })}
              placeholder="quimicadelsur.com.ar"
              mono
              ayuda="Podés pegar la página web o un correo de ellos."
            />
            <div className="grid gap-5 sm:grid-cols-2">
              <Campo
                etiqueta="Con quién hablás ahí"
                valor={edicion.contact_name}
                onChange={(contact_name) => setEdicion({ ...edicion, contact_name })}
                placeholder="Marisa López"
              />
              <Campo
                etiqueta="Su correo"
                valor={edicion.email}
                onChange={(email) => setEdicion({ ...edicion, email })}
                placeholder="marisa.lopez@quimicadelsur.com.ar"
                mono
              />
            </div>
            <Selector
              etiqueta="Qué es"
              valor={edicion.kind}
              onChange={(kind) => setEdicion({ ...edicion, kind })}
              opciones={OPCIONES_DE_TIPO}
            />
            <div className="border-t border-borde-suave pt-4">
              <Interruptor
                etiqueta="Le pagás o te paga"
                descripcion="Un pedido de cambio de CBU en su nombre lo miramos con más atención."
                activo={edicion.handles_payments}
                onChange={(handles_payments) => setEdicion({ ...edicion, handles_payments })}
              />
            </div>
            <Area
              etiqueta="Notas"
              valor={edicion.notes}
              onChange={(notes) => setEdicion({ ...edicion, notes })}
              filas={3}
              placeholder="Teléfono del legajo para verificar cambios de CBU: 11-4000-0000."
            />
          </div>
        )}
      </Dialogo>

      <Dialogo
        abierto={importando}
        onCerrar={() => setImportando(false)}
        titulo="Importar lista"
        descripcion="Una por línea: «Nombre, dominio», o sólo el dominio. Salteamos los tuyos y los que ya cargaste."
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
            etiqueta="Lista"
            valor={texto}
            onChange={setTexto}
            filas={8}
            mono
            placeholder={
              "Química del Sur SA, quimicadelsur.com.ar\nArriba Insumos SRL, arriba.com.ar\nbancogalicia.com.ar"
            }
          />
          <Selector
            etiqueta="Qué son las líneas que no lo aclaren"
            valor={tipoPorDefecto}
            onChange={setTipoPorDefecto}
            opciones={OPCIONES_DE_TIPO}
          />
        </div>
      </Dialogo>
    </>
  );
}
