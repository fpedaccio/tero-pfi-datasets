"use client";

// Datos de la empresa, notificaciones, privacidad y baja.
//
// Es la pantalla donde vive lo que el alta guiada configuro, para poder
// cambiarlo despues sin volver a recorrer el asistente. Cada bloque guarda por
// separado y manda **solo sus campos**: asi, guardar en "Notificaciones" no pisa
// lo que otra persona acaba de cambiar en "Datos de la empresa".

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { SoloRol } from "@/components/Permiso";
import { useSesion } from "@/components/SesionProvider";
import {
  Area,
  Aviso,
  Boton,
  Campo,
  Cargando,
  Cifra,
  ConfirmacionEscrita,
  Contenido,
  Encabezado,
  Etiqueta,
  Interruptor,
  Opciones,
  Selector,
  Tarjeta,
} from "@/components/ui";
import { api } from "@/lib/api";
import { cifra, fechaDia } from "@/lib/riesgo";
import type {
  NivelDeVisibilidad,
  TenantProfile,
  TenantProfileUpdate,
} from "@/lib/types";

// El valor es lo que viaja y queda guardado, asi que se deja exactamente como
// estaba: tocarlo dejaria huerfanas las empresas ya dadas de alta. Lo que se
// corrige es solo la etiqueta que se ve, que iba sin acentos.
const RUBROS = [
  { valor: "Comercio y distribucion", etiqueta: "Comercio y distribución" },
  { valor: "Industria y manufactura", etiqueta: "Industria y manufactura" },
  { valor: "Servicios profesionales", etiqueta: "Servicios profesionales" },
  { valor: "Construccion", etiqueta: "Construcción" },
  { valor: "Salud", etiqueta: "Salud" },
  { valor: "Tecnologia", etiqueta: "Tecnología" },
  { valor: "Agro", etiqueta: "Agro" },
  { valor: "Transporte y logistica", etiqueta: "Transporte y logística" },
  { valor: "Otro", etiqueta: "Otro" },
];

const TAMANOS = [
  { valor: "1-10", etiqueta: "1 a 10 empleados" },
  { valor: "11-50", etiqueta: "11 a 50 empleados" },
  { valor: "51-200", etiqueta: "51 a 200 empleados" },
  { valor: "200+", etiqueta: "Más de 200 empleados" },
];

/**
 * Los tres niveles de visibilidad, contados por lo que ve el panel.
 *
 * Se describen por consecuencia observable y no por nombre: "intermedio" no le
 * dice nada a nadie, "solo se ve el texto de los correos marcados" si. La
 * decision es de privacidad del equipo, no tecnica, y esta redactada para que la
 * pueda tomar el duenio de la PyME sin ayuda de un tecnico; por eso no se nombran
 * aca ni las capas del motor ni las secciones del informe.
 *
 * De "Minimo" se borro la aclaracion de que igual se ve quien escribio, a quien
 * y cuando: el pie de la tarjeta ya lo dice, y para los tres niveles.
 */
const NIVELES_DE_VISIBILIDAD: {
  valor: NivelDeVisibilidad;
  titulo: string;
  descripcion: string;
  detalle: string;
}[] = [
  {
    valor: "minimo",
    titulo: "Mínimo",
    descripcion:
      "Nadie ve el texto de ningún correo desde el panel.",
    detalle: "la protección funciona sin leer nada",
  },
  {
    valor: "intermedio",
    titulo: "Intermedio",
    descripcion:
      "Sólo se ve el texto de los correos marcados, con los datos personales tapados.",
    detalle: "recomendado",
  },
  {
    valor: "completo",
    titulo: "Completo",
    descripcion:
      "El panel muestra el texto original de todos los correos, como en una bandeja común.",
    detalle: "máxima visibilidad, mínima privacidad",
  },
];

export default function EmpresaPage() {
  // El perfil de la empresa es configuracion: lo administra un administrador.
  // El nivel de visibilidad, ademas, solo lo cambia el propietario.
  return (
    <SoloRol minimo="administrador" titulo="Empresa">
      <Empresa />
    </SoloRol>
  );
}

function Empresa() {
  const router = useRouter();
  const { tenantId, recargar, rol } = useSesion();
  const esPropietario = rol === "propietario";
  const [perfil, setPerfil] = useState<TenantProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [guardando, setGuardando] = useState<string | null>(null);
  const [borrando, setBorrando] = useState(false);
  const [confirmando, setConfirmando] = useState(false);

  // Borradores por bloque.
  const [datos, setDatos] = useState({
    name: "",
    domains: "",
    cuit: "",
    industry: RUBROS[0].valor,
    size_range: TAMANOS[1].valor,
    province: "",
    contact_name: "",
    contact_email: "",
    contact_phone: "",
    desde: 8,
    hasta: 20,
  });
  const [avisos, setAvisos] = useState({
    notify_email: "",
    notify_min_level: "riesgoso" as "sospechoso" | "riesgoso" | "critico",
    weekly_digest: true,
  });
  const [privacidad, setPrivacidad] = useState({
    data_owner_email: "",
    retention_days: "180",
    bank_changes_by_email: false,
    payment_verification_note: "",
  });
  const [visibilidad, setVisibilidad] = useState<NivelDeVisibilidad>("intermedio");

  const cargar = useCallback(async () => {
    if (!tenantId) return;
    setPerfil(null);
    try {
      const datosPerfil = await api.empresa();
      setPerfil(datosPerfil);
      setDatos({
        name: datosPerfil.name,
        domains: datosPerfil.domains.join(", "),
        cuit: datosPerfil.cuit,
        industry: datosPerfil.industry || RUBROS[0].valor,
        size_range: datosPerfil.size_range || TAMANOS[1].valor,
        province: datosPerfil.province,
        contact_name: datosPerfil.contact_name,
        contact_email: datosPerfil.contact_email,
        contact_phone: datosPerfil.contact_phone,
        desde: datosPerfil.business_hours[0] ?? 8,
        hasta: datosPerfil.business_hours[1] ?? 20,
      });
      setAvisos({
        notify_email: datosPerfil.notify_email,
        notify_min_level: datosPerfil.notify_min_level,
        weekly_digest: datosPerfil.weekly_digest,
      });
      setPrivacidad({
        data_owner_email: datosPerfil.data_owner_email,
        retention_days: String(datosPerfil.retention_days),
        bank_changes_by_email: datosPerfil.bank_changes_by_email,
        payment_verification_note: datosPerfil.payment_verification_note,
      });
      setVisibilidad(datosPerfil.content_visibility);
      setError(null);
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  }, [tenantId]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const guardar = async (bloque: string, cambios: TenantProfileUpdate) => {
    if (!tenantId) return;
    setGuardando(bloque);
    setError(null);
    try {
      setPerfil(await api.actualizarEmpresa(cambios));
      setAviso("Cambios guardados.");
      await recargar(tenantId);
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setGuardando(null);
    }
  };

  const eliminar = async () => {
    if (!tenantId || !perfil) return;
    setBorrando(true);
    try {
      await api.eliminarEmpresa(perfil.name);
      await recargar();
      router.push("/");
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
      setBorrando(false);
      setConfirmando(false);
    }
  };

  if (!perfil) {
    return error ? (
      <Contenido>
        <Aviso texto={error} tono="error" />
      </Contenido>
    ) : (
      <Cargando texto="Cargando la empresa..." />
    );
  }

  const listaDeDominios = datos.domains
    .split(/[\s,;]+/)
    .map((d) => d.trim())
    .filter(Boolean);

  return (
    <>
      <Encabezado
        titulo="Empresa"
        descripcion={
          /* El identificador interno -«tenant-andina»- era lo primero que se
             leia debajo del titulo. Es la clave con la que la base separa una
             empresa de otra: no se la elige el usuario, no le sirve y no se
             parece a nada que reconozca. Queda el dato que si es suyo. */
          perfil.created_at ? `Dada de alta el ${fechaDia(perfil.created_at)}` : undefined
        }
        acciones={
          /* El alta incompleta es un estado administrativo, no un riesgo: va en
             Celeste Pampa. En ambar competia desde la cabecera con la escala de
             la bandeja, que es la unica que no se puede confundir. */
          perfil.onboarding.completed ? (
            <Etiqueta tono="exito">configuración completa</Etiqueta>
          ) : (
            <Etiqueta tono="dato">falta configurar</Etiqueta>
          )
        }
      />

      <Contenido className="space-y-6">
        {error && <Aviso texto={error} tono="error" />}
        {/* "Cambios guardados" entra. Es la unica senial de que el boton de un
            bloque hizo algo, y los cuatro botones de guardar estan abajo de
            todo mientras el aviso sale arriba de la pantalla: sin movimiento,
            quien guarda desde la tarjeta de privacidad no se entera de que
            aparecio. El envoltorio existe porque Aviso no recibe clases. El
            error no se anima: va en Rojo Tero y la escala de riesgo no se
            mueve. */}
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

        {/* Las cuatro cifras van en la pieza compartida y no redibujadas aca: es
            el mismo bloque que encabeza Equipo y Contexto, y cuando se dibuja a
            mano termina con otro antetitulo y otro cuerpo de cifra. */}
        {/* Escalera en las cuatro cifras: son tarjetas hermanas de una misma
            fila y escalonarlas dice que se leen en orden. Corre al entrar a la
            pantalla y nada mas: guardar un bloque no vuelve a montar la fila,
            asi que las cifras no se mueven mientras se completa el
            formulario de abajo. */}
        <div className="escalera grid gap-3 sm:grid-cols-4">
          {[
            // "Vigiladas" quedo afuera a proposito: el producto se apoya en que
            // esto no es vigilancia, y la propia pantalla lo dice mas abajo al
            // explicar cuanto del correo puede leer cada cuenta.
            // "direcciones que analizamos", igual que en Equipo. Decia
            // "direcciones que miramos", que es la misma cifra contada con
            // otro verbo: el producto se apoya en que esto no es vigilancia y
            // "mirar" es justo el verbo que la insinua.
            ["Casillas", perfil.counts.casillas ?? 0, "direcciones que analizamos"],
            ["Cuentas", perfil.counts.cuentas ?? 0, "personas con acceso al panel"],
            [
              "Proveedores y clientes",
              perfil.counts.contrapartes ?? 0,
              "con los que comparamos los dominios",
            ],
            ["Correos", perfil.counts.correos ?? 0, "analizados hasta hoy"],
          ].map(([etiqueta, valor, detalle]) => (
            // Las cuatro son recuentos puros: no opinan, solo cuentan. Ese es
            // exactamente el reparto del Celeste Pampa, y le saca a la fila el
            // aspecto de cuatro bloques de Monte repetidos.
            //
            // El separador de miles lo pone la pieza y ya no esta pantalla: si
            // lo escribe cada una, la misma clase de recuento termina con dos
            // formatos distintos en dos pantallas vecinas.
            <Cifra
              key={String(etiqueta)}
              etiqueta={String(etiqueta)}
              valor={Number(valor)}
              detalle={String(detalle)}
            />
          ))}
        </div>

        <Tarjeta
          titulo="Datos de la empresa"
          descripcion="Los dominios son con lo que comparamos. El horario dice cuándo no hay nadie."
          /* El pie dice el mismo riesgo que antes -un dominio de mas apaga la
             deteccion de homografos sobre el- pero en consecuencias, porque es
             la advertencia mas grave de la pantalla y nadie la puede atender si
             primero tiene que saber que es un homografo. */
          pie="Un dominio de más y dejamos de revisar los correos que vienen de ahí. Uno de menos y marcamos como sospechoso tu propio correo."
        >
          <div className="space-y-5">
            <div className="grid gap-5 sm:grid-cols-2">
              <Campo
                etiqueta="Nombre de la empresa"
                valor={datos.name}
                onChange={(name) => setDatos({ ...datos, name })}
                requerido
              />
              <Campo
                etiqueta="CUIT"
                valor={datos.cuit}
                onChange={(cuit) => setDatos({ ...datos, cuit })}
                mono
              />
            </div>
            <Campo
              etiqueta="Los dominios de tu correo"
              valor={datos.domains}
              onChange={(domains) => setDatos({ ...datos, domains })}
              mono
              requerido
              // El "(s)" del plural es del programador: se resuelve aca para que
              // la ayuda se lea como una frase y no como una plantilla.
              ayuda={`${listaDeDominios.length} ${
                listaDeDominios.length === 1 ? "dominio" : "dominios"
              }: ${listaDeDominios.join(" · ") || "—"}`}
            />
            <div className="grid gap-5 sm:grid-cols-3">
              <Selector
                etiqueta="Rubro"
                valor={datos.industry}
                onChange={(industry) => setDatos({ ...datos, industry })}
                opciones={RUBROS}
              />
              <Selector
                etiqueta="Tamaño"
                valor={datos.size_range}
                onChange={(size_range) => setDatos({ ...datos, size_range })}
                opciones={TAMANOS}
              />
              <Campo
                etiqueta="Provincia"
                valor={datos.province}
                onChange={(province) => setDatos({ ...datos, province })}
              />
            </div>
            <div className="grid gap-5 sm:grid-cols-3">
              <Campo
                etiqueta="Responsable"
                valor={datos.contact_name}
                onChange={(contact_name) => setDatos({ ...datos, contact_name })}
              />
              <Campo
                etiqueta="Correo"
                valor={datos.contact_email}
                onChange={(contact_email) => setDatos({ ...datos, contact_email })}
                tipo="email"
                mono
              />
              <Campo
                etiqueta="Teléfono"
                valor={datos.contact_phone}
                onChange={(contact_phone) => setDatos({ ...datos, contact_phone })}
              />
            </div>
            <div>
              <p className="text-[13px] font-medium">Horario de trabajo</p>
              <div className="mt-2 flex items-center gap-3">
                {(["desde", "hasta"] as const).map((extremo, indice) => (
                  <div key={extremo} className="flex items-center gap-3">
                    {indice === 1 && <span className="text-[14px] text-tinta-tenue">a</span>}
                    <select
                      value={datos[extremo]}
                      onChange={(event) =>
                        setDatos({ ...datos, [extremo]: Number(event.target.value) })
                      }
                      aria-label={extremo === "desde" ? "Hora de inicio" : "Hora de fin"}
                      // Se pinta al enfocar y no al pasar el mouse, que es lo
                      // que hacen los controles de `ui.tsx`. Con el velo en el
                      // hover, los dos selectores de hora se comportaban
                      // distinto que los campos de arriba de la misma tarjeta.
                      // Unico desplegable del producto que no tenia ni la
                      // transicion ni el anillo de foco que llevan los otros
                      // cinco: el borde cambiaba de golpe y el foco se veia
                      // distinto que en la pantalla de al lado. Mismas clases
                      // que los demas, para que el control se comporte igual
                      // en todas partes.
                      className="selector cifra cursor-pointer rounded-campo border border-borde bg-transparent px-3 py-2 text-[14px] outline-none transition-colors hover:border-monte/35 hover:bg-velo focus:border-acento focus:bg-lienzo focus:ring-2 focus:ring-acento-velo"
                    >
                      {Array.from({ length: 24 }, (_, hora) => hora + indice).map((hora) => (
                        <option key={hora} value={hora}>
                          {String(hora).padStart(2, "0")}:00
                        </option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
            </div>
            <div className="border-t border-borde-suave pt-5">
              {/* Los cuatro botones de esta pantalla escriben, y los cuatro
                  llevan el mismo disquete. No es repetir por repetir: la
                  pantalla son cuatro tarjetas independientes que se guardan
                  por separado, y el icono repetido es lo que avisa que cada
                  una se guarda sola y que apretar una no guarda las otras. Lo
                  que no lo lleva es «Eliminar», que es lo unico que no
                  escribe un cambio sino que borra la empresa entera. */}
              <Boton
                variante="primario"
                icono="guardar"
                disabled={guardando === "datos" || datos.desde >= datos.hasta}
                onClick={() =>
                  guardar("datos", {
                    name: datos.name,
                    domains: listaDeDominios,
                    cuit: datos.cuit,
                    industry: datos.industry,
                    size_range: datos.size_range,
                    province: datos.province,
                    contact_name: datos.contact_name,
                    contact_email: datos.contact_email,
                    contact_phone: datos.contact_phone,
                    business_hours_start: datos.desde,
                    business_hours_end: datos.hasta,
                  })
                }
              >
                {guardando === "datos" ? "Guardando..." : "Guardar datos"}
              </Boton>
            </div>
          </div>
        </Tarjeta>

        <Tarjeta
          titulo="Avisos"
          descripcion="Adónde te avisamos y cada cuánto."
          /* El pie sigue admitiendo que todavia no sale ningun correo. Es lo que
             evita que alguien se quede esperando un aviso que no va a llegar,
             asi que se dice sin nombrar el prototipo ni el modulo que falta. */
          pie="Tero todavía no manda correos: lo que configures acá queda guardado para cuando esa parte esté lista."
        >
          <div className="space-y-5">
            <Campo
              etiqueta="Correo para avisos"
              valor={avisos.notify_email}
              onChange={(notify_email) => setAvisos({ ...avisos, notify_email })}
              tipo="email"
              mono
              placeholder="seguridad@andina.com.ar"
            />
            <Selector
              etiqueta="Avisame a partir de"
              valor={avisos.notify_min_level}
              onChange={(notify_min_level) => setAvisos({ ...avisos, notify_min_level })}
              opciones={[
                { valor: "sospechoso", etiqueta: "Sospechoso: todo lo que llame la atención" },
                { valor: "riesgoso", etiqueta: "Riesgoso: probablemente sea un fraude" },
                { valor: "critico", etiqueta: "Crítico: sólo lo grave" },
              ]}
            />
            <Interruptor
              etiqueta="Resumen semanal"
              descripcion="Un correo por semana con lo que detectamos y qué cambió."
              activo={avisos.weekly_digest}
              onChange={(weekly_digest) => setAvisos({ ...avisos, weekly_digest })}
            />
            <div className="border-t border-borde-suave pt-5">
              <Boton
                variante="primario"
                icono="guardar"
                disabled={guardando === "avisos"}
                onClick={() => guardar("avisos", avisos)}
              >
                {guardando === "avisos" ? "Guardando..." : "Guardar avisos"}
              </Boton>
            </div>
          </div>
        </Tarjeta>

        <Tarjeta
          titulo="Privacidad y política de pagos"
          descripcion="Lo que pide la Ley 25.326, más la política de pagos que las alertas citan textualmente."
        >
          <div className="space-y-5">
            <div className="grid gap-5 sm:grid-cols-2">
              <Campo
                etiqueta="Responsable de datos personales"
                valor={privacidad.data_owner_email}
                onChange={(data_owner_email) =>
                  setPrivacidad({ ...privacidad, data_owner_email })
                }
                tipo="email"
                mono
                ayuda="A quién se dirige alguien que quiere reclamar por sus datos."
              />
              <Campo
                etiqueta="Conservación de correos (días)"
                valor={privacidad.retention_days}
                onChange={(retention_days) => setPrivacidad({ ...privacidad, retention_days })}
                tipo="number"
                // La ayuda la tenia el alta y aca faltaba: quien vuelve meses
                // despues ya no se acuerda de que significaba el numero.
                ayuda="Pasado ese plazo los borramos."
              />
            </div>
            <div className="border-t border-borde-suave pt-4">
              <Interruptor
                etiqueta="¿Aceptan cambios de CBU por correo?"
                descripcion="Si decís que no, todo pedido de cambio de CBU por correo queda marcado."
                activo={privacidad.bank_changes_by_email}
                onChange={(bank_changes_by_email) =>
                  setPrivacidad({ ...privacidad, bank_changes_by_email })
                }
              />
            </div>
            <Area
              // Mismo texto exacto que el paso 5 del alta: es el mismo dato y si
              // se redacta distinto en cada pantalla parecen dos cosas.
              etiqueta="¿Cómo verifican un cambio de CBU?"
              valor={privacidad.payment_verification_note}
              onChange={(payment_verification_note) =>
                setPrivacidad({ ...privacidad, payment_verification_note })
              }
              filas={3}
              ayuda="Tu gente lo va a leer dentro de la alerta, en el momento de la duda. Poné una instrucción concreta, no «verificar por otro canal»."
            />
            {perfil.accepted_terms_at && (
              <p className="text-[12.5px] text-tinta-tenue">
                Tratamiento de datos confirmado el {fechaDia(perfil.accepted_terms_at)}.
              </p>
            )}
            <div className="border-t border-borde-suave pt-5">
              <Boton
                variante="primario"
                icono="guardar"
                disabled={guardando === "privacidad"}
                onClick={() =>
                  guardar("privacidad", {
                    data_owner_email: privacidad.data_owner_email,
                    retention_days: Number(privacidad.retention_days) || 180,
                    bank_changes_by_email: privacidad.bank_changes_by_email,
                    payment_verification_note: privacidad.payment_verification_note,
                  })
                }
              >
                {guardando === "privacidad" ? "Guardando..." : "Guardar"}
              </Boton>
            </div>
          </div>
        </Tarjeta>

        <Tarjeta
          /* Celeste Pampa, y es la unica tarjeta con tono de la pantalla. Las
             otras tres son formularios de configuracion equivalentes entre si:
             si todas llevaran superficie propia, ninguna destacaria y la
             pantalla quedaria peor que monocroma. Esta es la que no es
             configuracion sino una decision de privacidad sobre el equipo, y la
             toma solo el propietario, asi que tiene que leerse distinta de las
             demas antes de leerla. El celeste es el tono que dice "distinto"
             sin decir "peligroso": no hay nada que atender aca, y el ambar y el
             rojo se reservan para la bandeja, que es donde significan. */
          tono="pampa"
          // El titulo nombra personas y no el panel: el panel no lee nada, lo
          // leen las cuentas, y es la decision mas delicada del producto.
          titulo="Quién puede leer los correos"
          descripcion="Cuánto del correo del equipo pueden leer las otras cuentas del panel: es la diferencia entre una herramienta de seguridad y una de vigilancia."
          pie="En los tres niveles se ven siempre el remitente, la casilla, la fecha, el riesgo y por qué Tero lo marcó: esto regula el contenido, no la protección. Cada persona ve completos los correos de su propia casilla."
        >
          {esPropietario ? (
            <div className="space-y-5">
              <Opciones
                columnas={3}
                valor={visibilidad}
                onChange={setVisibilidad}
                opciones={NIVELES_DE_VISIBILIDAD}
              />
              <div className="flex flex-wrap items-center gap-3 border-t border-borde-suave pt-5">
                <Boton
                  variante="primario"
                  icono="guardar"
                  disabled={
                    guardando === "visibilidad" ||
                    visibilidad === perfil.content_visibility
                  }
                  onClick={() => guardar("visibilidad", { content_visibility: visibilidad })}
                >
                  {guardando === "visibilidad" ? "Guardando..." : "Guardar visibilidad"}
                </Boton>
                {visibilidad !== perfil.content_visibility && (
                  <span className="text-[12.5px] text-tinta-tenue">
                    Sin guardar. El cambio se aplica a toda la empresa y queda asentado en
                    la auditoría.
                  </span>
                )}
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              {/* No alcanza con deshabilitar el control: hay que decir por que. Un
                  boton apagado sin explicacion se lee como una falla. */}
              {/* Arena: es un bloque informativo, lo unico que esta cuenta
                  puede hacer aca es leerlo. El rotulo baja a texto normal de
                  12 px: rotula una cifra, no encabeza la pantalla. */}
              <div className="rounded-tarjeta bg-arena-claro/70 px-5 py-4">
                <p className="text-[12px] text-tinta-tenue">Nivel actual</p>
                <p className="mt-1 text-[17px] font-semibold">
                  {
                    NIVELES_DE_VISIBILIDAD.find(
                      (nivel) => nivel.valor === perfil.content_visibility,
                    )?.titulo
                  }
                </p>
                <p className="mt-1.5 max-w-xl text-[13.5px] leading-relaxed text-tinta-suave">
                  {
                    NIVELES_DE_VISIBILIDAD.find(
                      (nivel) => nivel.valor === perfil.content_visibility,
                    )?.descripcion
                  }
                </p>
              </div>
              <Aviso
                texto={
                  <>
                    Este nivel lo cambia únicamente el{" "}
                    <strong className="font-semibold">propietario</strong>. Cuánto puede
                    leer un administrador del correo de sus compañeros no lo decide ese
                    mismo administrador.
                  </>
                }
              />
            </div>
          )}
        </Tarjeta>

        {/* En papel, sin el contorno en Rojo Tero que llevaba. El rojo es la
            escala de riesgo de la bandeja y no un tono de tarjeta: gastado en
            el contorno de una tarjeta que esta siempre en pantalla, deja de
            distinguir a la alerta que si hay que atender. Lo destructivo de
            esta accion no lo cargaba el borde de todos modos: lo cargan el
            boton de peligro y la confirmacion que obliga a escribir el nombre
            exacto, que es donde el rojo significa. Ademas el contorno rojo
            peleaba con el borde fino del tono papel: dos clases de color de
            borde sobre el mismo elemento, resueltas por el orden del CSS
            generado y no por la pantalla. */}
        <Tarjeta titulo="Eliminar la empresa">
          <p className="text-[13.5px] leading-relaxed text-tinta-suave">
            {/* Los veredictos, los perfiles de remitente y el grafo de
                relaciones se borran igual; quedan dichos como "analisis" porque
                en una lista de borrado irreversible lo que hay que transmitir es
                la magnitud, y tres nombres internos no la transmiten. */}
            Borra la empresa y{" "}
            <strong className="font-semibold text-tinta">todo lo que tiene adentro</strong>:
            correos, análisis, casillas, cuentas, proveedores y el registro de quién hizo
            qué. No se puede deshacer.
          </p>
          <div className="mt-4">
            <Boton variante="peligro" onClick={() => setConfirmando(true)}>
              Eliminar {perfil.name}
            </Boton>
          </div>
        </Tarjeta>
      </Contenido>

      <ConfirmacionEscrita
        abierto={confirmando}
        onCerrar={() => setConfirmando(false)}
        onConfirmar={eliminar}
        trabajando={borrando}
        titulo="Eliminar la empresa"
        nombreExacto={perfil.name}
        advertencia={
          <>
            Se van a borrar {cifra(perfil.counts.correos ?? 0)} correos,{" "}
            {cifra(perfil.counts.casillas ?? 0)} casillas,{" "}
            {cifra(perfil.counts.cuentas ?? 0)} cuentas y todo el registro. No se puede
            deshacer.
          </>
        }
      />
    </>
  );
}
