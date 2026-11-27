"use client";

// Cuentas con acceso al panel.
//
// **Estas cuentas ahora si habilitan un inicio de sesion.** La version anterior
// de esta pantalla administraba un modelo de roles que no autorizaba nada,
// porque el prototipo resolvia la empresa desde el header `X-Tenant-Id`. Con la
// autenticacion real, cada fila de esta tabla es una credencial.
//
// Dos consecuencias que la pantalla tiene que hacer visibles.
//
// **Una cuenta nace sin poder entrar.** Se crea sin contrasena y no sirve hasta
// que su duenio acepta una invitacion. Por eso la tabla distingue el estado
// administrativo -activo, suspendido- de si el acceso esta activado, que es si
// existe una contrasena. Una cuenta activa que nunca acepto la invitacion no
// entra a ningun lado, y sin esa columna nadie entenderia por que.
//
// **La invitacion no viaja por correo.** El prototipo no manda mails, asi que
// invitar genera un link que se copia y se comparte por otro canal. El link se
// muestra una sola vez: la base guarda solo su hash. Un boton de "enviar
// invitacion" que no enviara nada seria peor que no ofrecerlo, porque dejaria a
// un administrador creyendo que le dio acceso a alguien que nunca lo recibio.

import { useCallback, useEffect, useState } from "react";
import { SoloRol } from "@/components/Permiso";
import { useSesion } from "@/components/SesionProvider";
import {
  Aviso,
  Boton,
  Campo,
  Cargando,
  Contenido,
  Dialogo,
  Encabezado,
  Etiqueta,
  SecretoDeUnaVez,
  Selector,
  Tabla,
  Tarjeta,
  Vacio,
} from "@/components/ui";
import { api } from "@/lib/api";
import { fechaDia, fechaLarga } from "@/lib/riesgo";
import type {
  EstadoDeCuenta,
  InvitacionCreada,
  MailboxInfo,
  RolDeCuenta,
  Usuario,
} from "@/lib/types";

const ROLES: { valor: RolDeCuenta; etiqueta: string; alcance: string }[] = [
  {
    valor: "propietario",
    etiqueta: "Propietario",
    alcance:
      "Todo: borra la empresa, maneja a los otros propietarios y decide cuánto del correo ve el equipo.",
  },
  {
    valor: "administrador",
    etiqueta: "Administrador",
    alcance:
      // "Queda registrado con su nombre" en vez de "queda auditada": es el mismo
      // hecho, pero dicho asi es lo que de verdad disuade de abrir un original.
      "Configura casillas, proveedores, avisos y el correo. Puede abrir originales, y queda registrado con su nombre.",
  },
  {
    valor: "analista",
    etiqueta: "Analista",
    alcance:
      "Revisa alertas y reporta casos de cualquier casilla. No cambia la configuración.",
  },
  {
    valor: "lector",
    etiqueta: "Lector",
    alcance:
      "Consulta el panel y la bandeja, y reporta los correos de su propia casilla.",
  },
];

const ESTADOS: { valor: EstadoDeCuenta; etiqueta: string }[] = [
  { valor: "activo", etiqueta: "Activo" },
  { valor: "invitado", etiqueta: "Invitado" },
  { valor: "suspendido", etiqueta: "Suspendido" },
];

/** El selector es de strings; esta clave representa "ninguna casilla". */
const SIN_CASILLA = "0";

const VACIA: Usuario = {
  id: 0,
  email: "",
  full_name: "",
  role: "administrador",
  status: "activo",
  invited_by: "",
  mailbox_id: null,
  mailbox_email: "",
  has_access: false,
  created_at: new Date().toISOString(),
  last_access_at: null,
};

export default function CuentasPage() {
  return (
    <SoloRol minimo="administrador" titulo="Cuentas">
      <Cuentas />
    </SoloRol>
  );
}

function Cuentas() {
  const { tenantId, tenant, usuario: propio } = useSesion();
  const [usuarios, setUsuarios] = useState<Usuario[] | null>(null);
  const [casillas, setCasillas] = useState<MailboxInfo[]>([]);
  const [edicion, setEdicion] = useState<Usuario | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);
  // Invitacion recien generada: se muestra una sola vez, en su propio dialogo.
  const [invitacion, setInvitacion] = useState<
    (InvitacionCreada & { email: string }) | null
  >(null);
  const [invitando, setInvitando] = useState<number | null>(null);

  const cargar = useCallback(async () => {
    if (!tenantId) return;
    setUsuarios(null);
    try {
      const [lista, buzones] = await Promise.all([api.usuarios(), api.mailboxes()]);
      setUsuarios(lista);
      setCasillas(buzones);
      setError(null);
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
      setUsuarios([]);
    }
  }, [tenantId]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const invitar = async (usuario: Usuario) => {
    setError(null);
    setInvitando(usuario.id);
    try {
      const creada = await api.generarInvitacion(usuario.id);
      setInvitacion({ ...creada, email: usuario.email });
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setInvitando(null);
    }
  };

  const guardar = async () => {
    if (!tenantId || !edicion) return;
    setTrabajando(true);
    setError(null);
    try {
      const cuerpo = {
        email: edicion.email.trim(),
        full_name: edicion.full_name,
        role: edicion.role,
        status: edicion.status,
        mailbox_id: edicion.mailbox_id,
      };
      if (edicion.id === 0) {
        const creada = await api.crearUsuario(cuerpo);
        setAviso(`Creamos la cuenta de ${cuerpo.email}.`);
        setEdicion(null);
        await cargar();
        // Se ofrece el link en el acto: crear una cuenta y no invitarla deja a
        // alguien esperando un acceso que nunca le llego.
        await invitar(creada);
        return;
      }
      await api.actualizarUsuario(edicion.id, cuerpo);
      setAviso(`Actualizamos la cuenta de ${cuerpo.email}.`);
      setEdicion(null);
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setTrabajando(false);
    }
  };

  const eliminar = async (usuario: Usuario) => {
    if (!tenantId) return;
    setError(null);
    try {
      await api.eliminarUsuario(usuario.id);
      setAviso(`Eliminamos la cuenta de ${usuario.email}.`);
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  if (usuarios === null) return <Cargando texto="Cargando cuentas..." />;

  const opcionesDeCasilla = [
    { valor: SIN_CASILLA, etiqueta: "Sin casilla vinculada" },
    ...casillas.map((casilla) => ({
      valor: String(casilla.id),
      etiqueta: casilla.display_name
        ? `${casilla.email} · ${casilla.display_name}`
        : casilla.email,
    })),
  ];

  return (
    <>
      <Encabezado
        titulo="Cuentas"
        descripcion={
          tenant ? `Quién entra al panel de ${tenant.name}` : "Quién accede al panel"
        }
        acciones={
          /* El mas en la accion que agrega. Es la unica accion del
              encabezado, asi que el icono no compite con nada y adelanta de
              que se trata la pantalla antes de leer la tabla. */
          <Boton
            variante="primario"
            onClick={() => setEdicion({ ...VACIA })}
            icono="mas"
          >
            Agregar cuenta
          </Boton>
        }
      />

      <Contenido className="space-y-6">
        {/* No es un estado de la pantalla sino la explicacion que ordena la
            tabla de abajo, asi que va sobre Arena y no en la caja gris de un
            aviso, que en esta pantalla se reserva para lo que acaba de pasar. */}
        <div className="rounded-tarjeta bg-arena-claro/70 px-5 py-4 text-[13.5px] leading-relaxed text-tinta-suave">
          <strong className="font-semibold text-tinta">
            Cada cuenta de esta tabla es un acceso real al panel.
          </strong>{" "}
          Nace sin contraseña y no sirve hasta que su dueño acepta la invitación. Tero
          todavía no manda correos: el link se lo pasás vos.
        </div>

        {error && <Aviso texto={error} tono="error" />}
        {/* Entra porque es la confirmacion de algo que acaba de pasar -una
            cuenta creada, actualizada o eliminada- y aparece arriba de todo,
            lejos de la fila de la tabla donde se hizo clic: el movimiento es
            lo que avisa que hay algo nuevo que leer. El envoltorio esta porque
            Aviso no toma clases. El error no se anima: es Rojo Tero. */}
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

        {usuarios.length === 0 ? (
          <Vacio
            ilustracion="cuentas"
            titulo="Sin cuentas cargadas"
            descripcion="Sin cuentas nadie puede administrar la empresa. Cargá al menos al responsable como propietario."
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
          // Celeste Pampa: es el padron de quienes entran, un recuento de
          // personas que clasifica sin opinar. Ninguna fila de esta tabla es
          // una alerta -una invitacion sin aceptar no es un problema, es un
          // tramite-, asi que la superficie tiene que decir "dato" y no
          // "atender esto". El velo es translucido, de modo que las pastillas
          // Pampa de adentro siguen sumando su propia capa y se leen igual.
          <Tarjeta
            /* En papel, no en celeste. Es la lista principal de la
               pantalla: el tono destaca una pieza contra las demas, y
               aca no hay demas. Pintarla deja la pantalla entera de un
               color y el recurso pierde sentido. */
            titulo="Accesos al panel"
            descripcion="Que la cuenta esté activa y que pueda entrar son dos cosas distintas."
          >
            <Tabla
              // Sin columna de fecha de alta: la de acceso ya cuenta lo unico que
              // se mira de una cuenta -si puede entrar y cuando entro-, y seis
              // columnas con tres acciones no entran sin scroll horizontal.
              columnas={[
                "Persona",
                "Rol",
                "Acceso",
                "Su casilla",
                { texto: "", alinear: "der" },
              ]}
            >
              {usuarios.map((usuario) => (
                <tr key={usuario.id}>
                  <td className="py-4 pr-4">
                    <p className="text-[14.5px] font-medium">
                      {usuario.full_name || usuario.email}
                      {propio?.id === usuario.id && (
                        <span className="ml-2 text-[12px] font-normal text-tinta-tenue">
                          (tu cuenta)
                        </span>
                      )}
                    </p>
                    <p className="dato mt-1 text-tinta-tenue">{usuario.email}</p>
                  </td>
                  <td className="py-4 pr-4">
                    {/* El propietario va en Monte porque es el unico rol que
                        habilita lo irreversible; los demas son clasificacion
                        neutra y van en Celeste Pampa. */}
                    <Etiqueta tono={usuario.role === "propietario" ? "acento" : "dato"}>
                      {ROLES.find((r) => r.valor === usuario.role)?.etiqueta ?? usuario.role}
                    </Etiqueta>
                  </td>
                  <td className="py-4 pr-4">
                    {/* El estado administrativo y el acceso real son cosas
                        distintas: una cuenta "activa" que nunca acepto su
                        invitacion no puede entrar a ningun lado. */}
                    <div className="flex flex-col items-start gap-1.5">
                      {/* Una invitacion pendiente y una cuenta suspendida son
                          estados administrativos, no riesgo: Celeste Pampa. En
                          ambar, una tabla de cuentas recien creadas se veia
                          como una tabla de problemas. */}
                      <Etiqueta tono={usuario.has_access ? "exito" : "dato"}>
                        {usuario.has_access ? "puede entrar" : "falta que acepte"}
                      </Etiqueta>
                      {usuario.status !== "activo" && (
                        <Etiqueta tono={usuario.status === "suspendido" ? "neutro" : "dato"}>
                          {usuario.status}
                        </Etiqueta>
                      )}
                      {usuario.last_access_at && (
                        <span className="cifra text-[11.5px] text-tinta-tenue">
                          último ingreso {fechaDia(usuario.last_access_at)}
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="py-4 pr-4">
                    {usuario.mailbox_email ? (
                      <span className="dato text-tinta-suave">{usuario.mailbox_email}</span>
                    ) : (
                      <span className="text-[13px] text-tinta-tenue">sin casilla</span>
                    )}
                  </td>
                  <td className="py-4 text-right">
                    <div className="flex justify-end gap-1.5">
                      <Boton
                        tamano="chico"
                        disabled={invitando === usuario.id}
                        onClick={() => invitar(usuario)}
                        title={
                          usuario.has_access
                            ? "Genera un link nuevo para que esta persona vuelva a elegir contraseña."
                            : "Genera el link con el que esta persona elige su contraseña."
                        }
                      >
                        {/* Etiquetas cortas a proposito: con seis columnas y tres
                            acciones por fila, un boton de tres palabras empuja la
                            tabla fuera de la pantalla. El titulo explica el resto. */}
                        {invitando === usuario.id
                          ? "Generando..."
                          : usuario.has_access
                            ? "Restablecer"
                            : "Generar link"}
                      </Boton>
                      <Boton tamano="chico" onClick={() => setEdicion(usuario)}>
                        Editar
                      </Boton>
                      <Boton
                        tamano="chico"
                        variante="sutil"
                        onClick={() => eliminar(usuario)}
                      >
                        Eliminar
                      </Boton>
                    </div>
                  </td>
                </tr>
              ))}
            </Tabla>
          </Tarjeta>
        )}

        {/* Queda en papel: la pantalla ya tiene el bloque de Arena que explica
            arriba y el padron en Celeste Pampa abajo, y si esta tambien tomara
            un tono no quedaria superficie neutra contra la cual leer las otras
            dos. Un tono de mas no destaca nada: cancela el contraste. */}
        <Tarjeta
          titulo="Qué puede hacer cada rol"
          /* Sin descripcion: la lista de abajo dice rol por rol lo mismo que
             resumia la bajada, y el titulo ya anuncia que es. */
        >
          {/* Los cuatro alcances se leen comparandolos entre si, asi que van
              separados por linea y no como un bloque corrido de parrafos. */}
          {/* Los cuatro alcances entran escalonados: se leen de arriba hacia
              abajo y comparandolos entre si, y la escalera dibuja justamente
              ese recorrido. Es una lista fija, asi que corre al abrir la
              pantalla y no vuelve a correr. */}
          <dl className="escalera divide-y divide-borde-suave">
            {ROLES.map((rol) => (
              <div
                key={rol.valor}
                className="flex flex-wrap items-baseline gap-3 py-3.5 first:pt-0 last:pb-0"
              >
                <dt className="w-32 shrink-0">
                  <Etiqueta tono={rol.valor === "propietario" ? "acento" : "dato"}>
                    {rol.etiqueta}
                  </Etiqueta>
                </dt>
                <dd className="min-w-0 flex-1 text-[13.5px] leading-relaxed text-tinta-suave">
                  {rol.alcance}
                </dd>
              </div>
            ))}
          </dl>
          <p className="mt-4 border-t border-borde-suave pt-4 text-[12.5px] leading-relaxed text-tinta-tenue">
            Siempre tiene que quedar al menos un propietario: Tero no te deja degradar ni
            borrar al último. Para crear, cambiar o borrar un propietario hay que ser
            propietario.
          </p>
        </Tarjeta>
      </Contenido>

      <Dialogo
        abierto={edicion !== null}
        onCerrar={() => setEdicion(null)}
        titulo={edicion?.id === 0 ? "Agregar cuenta" : "Editar cuenta"}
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
              etiqueta="Correo"
              valor={edicion.email}
              onChange={(email) => setEdicion({ ...edicion, email })}
              placeholder="direccion@andina.com.ar"
              tipo="email"
              requerido
              mono
              autoFocus
            />
            <Campo
              etiqueta="Nombre y apellido"
              valor={edicion.full_name}
              onChange={(full_name) => setEdicion({ ...edicion, full_name })}
              placeholder="Martin Bilbao"
            />
            <Selector
              etiqueta="Rol"
              valor={edicion.role}
              onChange={(role) => setEdicion({ ...edicion, role })}
              opciones={ROLES.map((rol) => ({ valor: rol.valor, etiqueta: rol.etiqueta }))}
              ayuda={ROLES.find((r) => r.valor === edicion.role)?.alcance}
            />
            <Selector
              etiqueta="Casilla vinculada"
              valor={
                edicion.mailbox_id === null ? SIN_CASILLA : String(edicion.mailbox_id)
              }
              onChange={(valor) =>
                setEdicion({
                  ...edicion,
                  mailbox_id: valor === SIN_CASILLA ? null : Number(valor),
                })
              }
              opciones={opcionesDeCasilla}
              ayuda="Le deja ver completos y reportar los correos de esa casilla; si no tiene correo en tu empresa, dejala sin casilla."
            />
            <Selector
              etiqueta="Estado"
              valor={edicion.status}
              onChange={(status) => setEdicion({ ...edicion, status })}
              opciones={ESTADOS}
              ayuda="Suspender una cuenta la saca en cuanto intente hacer algo, aunque ya esté adentro."
            />
          </div>
        )}
      </Dialogo>

      <Dialogo
        abierto={invitacion !== null}
        onCerrar={() => setInvitacion(null)}
        titulo="Link de invitación"
        descripcion={
          invitacion
            ? `Con este link, ${invitacion.email} elige su contraseña y entra al panel.`
            : undefined
        }
        pie={
          <Boton variante="primario" onClick={() => setInvitacion(null)}>
            Listo, ya lo copié
          </Boton>
        }
      >
        {/* El link de invitacion es el caso mas claro de bloque que aparece
            despues de una accion: se genera recien al apretar el boton, se
            muestra una sola vez y hay que copiarlo antes de cerrar. Entra para
            que se note que aparecio algo nuevo. No hay ningun campo de
            escritura adentro -el valor se copia con un boton-, asi que nada se
            mueve mientras alguien escribe. */}
        {invitacion && (
          <div className="entra space-y-4">
            <SecretoDeUnaVez
              etiqueta="Link de invitación"
              valor={invitacion.link}
              nota={
                <>
                  <strong className="font-semibold">
                    Copialo antes de cerrar: se muestra una sola vez.
                  </strong>{" "}
                  {/* Sale "no lo guardamos": el "se muestra una sola vez" de
                      arriba ya dice lo mismo para quien lee. Queda lo accionable:
                      que hay salida si se pierde, y hasta cuando sirve. */}
                  Si se pierde, generás otro y el anterior deja de servir. Vence el{" "}
                  {fechaLarga(invitacion.vence)}.
                </>
              }
            />
            <p className="text-[13px] leading-relaxed text-tinta-suave">
              Pasáselo por fuera del correo de la empresa. Hasta que lo acepte, cualquiera
              que tenga el link puede ponerle contraseña a esta cuenta.
            </p>
          </div>
        )}
      </Dialogo>
    </>
  );
}
