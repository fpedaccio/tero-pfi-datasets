"use client";

// Aceptar una invitacion: la cuenta existe, esta pantalla le pone contrasena.
//
// El link llega por el canal que eligio quien administra -chat, telefono, en
// persona- porque el prototipo no envia correo. Eso tiene una consecuencia que
// esta pantalla no puede disimular: **el link es la credencial** hasta que se
// acepta. Por eso el token se usa una sola vez, vence, y la API responde lo
// mismo para un link inexistente, uno vencido y uno ya usado: un link de
// invitacion no debe servir para sondear que direcciones tienen cuenta.
//
// La direccion no se puede cambiar aca. Viene de la cuenta que se invito, y
// dejar editarla convertiria un link filtrado en una via para crearse un acceso
// con otra identidad.
//
// Para quien recibe la invitacion esta es, casi siempre, la primera pantalla de
// Tero que ve. Por eso comparte la lamina de Verde Monte del login en lugar de
// una tarjeta suelta: llegar por un link de un tercero y encontrarse con un
// formulario sin marca es exactamente lo que parece un phishing.

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Insignia, Logotipo } from "@/components/Marca";
import { useSesion } from "@/components/SesionProvider";
import { Aviso, Boton, Campo, Cargando } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { fechaLarga } from "@/lib/riesgo";
import type { Invitacion } from "@/lib/types";

const MINIMO_DE_CONTRASENA = 10;

/**
 * La lamina de marca que acompana al formulario.
 *
 * Es la misma pieza que abre el login: Verde Monte a sangre, el logotipo
 * completo arriba y una sola frase. Sobre Monte el texto va en hueso con
 * opacidades y el contenedor lleva `sobre-monte` para que el anillo de foco no
 * desaparezca.
 */
function LaminaDeMarca({ empresa }: { empresa?: string }) {
  return (
    /* La lamina solo aparece: es el fondo de la pantalla, no una pieza que
       llegue de algun lado. Si se desplazara junto al formulario la pagina
       entera se moveria, que es justo lo que `entra-pantalla` evita en el
       resto de la aplicacion. Esta ruta va sin el Shell, asi que el
       movimiento de entrada hay que ponerlo a mano. */
    <aside className="sobre-monte aparece flex flex-col justify-between gap-12 bg-monte px-8 py-10 text-hueso lg:px-12 lg:py-14">
      <Logotipo className="w-[128px] text-hueso" />
      <div>
        <p className="rotulo text-hueso/55">Te dieron acceso</p>
        <p className="display mt-4 max-w-[22rem] text-[24px] leading-[1.25] text-hueso">
          {empresa
            ? `Vas a ver el correo de ${empresa} con el criterio que definió tu empresa.`
            : "Vas a ver el correo de tu empresa con el criterio que definió tu empresa."}
        </p>
      </div>
      <p className="max-w-[24rem] text-[13.5px] leading-relaxed text-hueso/70">
        Este link sirve una sola vez y vence. Si llegaste hasta acá, nadie más lo
        puede usar después de vos.
      </p>
    </aside>
  );
}

export default function InvitacionPage() {
  const parametros = useParams<{ token: string }>();
  const token = parametros.token;
  const router = useRouter();
  const { entrar } = useSesion();

  const [invitacion, setInvitacion] = useState<Invitacion | null>(null);
  const [nombre, setNombre] = useState("");
  const [password, setPassword] = useState("");
  const [repetida, setRepetida] = useState("");
  const [cargando, setCargando] = useState(true);
  const [invalida, setInvalida] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aceptando, setAceptando] = useState(false);

  useEffect(() => {
    let cancelado = false;
    api
      .invitacion(token)
      .then((datos) => {
        if (cancelado) return;
        setInvitacion(datos);
        setNombre(datos.full_name);
      })
      .catch((excepcion) => {
        if (cancelado) return;
        if (excepcion instanceof ApiError && excepcion.status === 404) {
          setInvalida(
            "Este link de invitación no es válido. Puede haber vencido, puede haberse usado ya, o puede estar incompleto porque se cortó al copiarlo.",
          );
        } else {
          setInvalida(
            excepcion instanceof Error ? excepcion.message : "Error desconocido",
          );
        }
      })
      .finally(() => {
        if (!cancelado) setCargando(false);
      });
    return () => {
      cancelado = true;
    };
  }, [token]);

  const aceptar = async () => {
    setError(null);
    if (password.length < MINIMO_DE_CONTRASENA) {
      setError(`La contraseña tiene que tener al menos ${MINIMO_DE_CONTRASENA} caracteres.`);
      return;
    }
    if (password !== repetida) {
      setError("Las dos contraseñas no coinciden.");
      return;
    }
    setAceptando(true);
    try {
      const resultado = await api.aceptarInvitacion(token, {
        password,
        full_name: nombre.trim(),
      });
      if (!resultado.token) {
        setError("La cuenta se activó pero la API no devolvió una sesión. Entrá desde el login.");
        return;
      }
      await entrar(resultado);
      router.replace("/panel");
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setAceptando(false);
    }
  };

  // La espera se centra en la pagina: suelto arriba a la izquierda parecia un
  // error de carga mas que una verificacion en curso.
  if (cargando) {
    return (
      <div className="grid min-h-screen place-items-center">
        <Cargando texto="Verificando la invitación..." />
      </div>
    );
  }

  if (invalida !== null) {
    return (
      // Un link vencido no es una alerta: es un tramite. Va en la insignia de
      // marca y en tinta, no en Rojo Tero, que esta reservado al riesgo real.
      <div className="grid min-h-screen place-items-center px-6 py-12">
        {/* Entra: es el desenlace de la verificacion del link, y hasta hace un
            instante habia un «Verificando la invitacion...» en su lugar. El
            movimiento dice que esto es la respuesta a esa espera. No usa
            ningun color de la escala de riesgo -un link vencido es un tramite,
            no una alerta-, asi que puede desplazarse. */}
        <div className="entra w-full max-w-[28rem] text-center">
          <div className="flex justify-center">
            <Insignia tamano="grande" />
          </div>
          <h1 className="mt-6 text-[28px] leading-[1.12]">La invitación ya no sirve</h1>
          <p className="mt-3 text-[14.5px] leading-relaxed text-tinta-suave">{invalida}</p>
          <p className="mt-4 text-[13.5px] leading-relaxed text-tinta-tenue">
            Pedile a quien administra la empresa que genere un link nuevo desde la pantalla
            de Cuentas. Cada link sirve una sola vez.
          </p>
          <div className="mt-7">
            <Link
              href="/login"
              // Las mismas clases que `Boton` variante normal. Declaraba dos
              // superficies de hover -`velo` y `panel-alto`- y cual ganaba lo
              // decidia el orden del CSS generado, no la pantalla.
              className="inline-flex rounded-full border border-borde bg-transparent px-4 py-2 text-[14px] font-medium text-tinta transition-colors hover:border-monte/35 hover:bg-panel-alto"
            >
              Ir al inicio de sesión
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,27rem)_1fr]">
      <LaminaDeMarca empresa={invitacion?.empresa} />

      <main className="flex items-center justify-center px-6 py-12 lg:px-10">
        {/* El formulario entra cuando la verificacion termino bien: sale del
            mismo lugar que el cartel de link invalido, y conviene que los dos
            lleguen igual. */}
        <div className="entra w-full max-w-[27rem]">
          <div>
            <h1 className="text-[32px] leading-[1.1]">Activá tu acceso</h1>
            <p className="mt-2.5 text-[14.5px] leading-relaxed text-tinta-suave">
              <strong className="font-semibold text-tinta">{invitacion?.empresa}</strong> te
              dio una cuenta en Tero. Elegí una contraseña y ya entrás.
            </p>
          </div>

          <form
            className="mt-7 space-y-5 rounded-tarjeta border border-borde-suave bg-transparent px-6 py-6"
            onSubmit={(evento) => {
              evento.preventDefault();
              aceptar();
            }}
          >
            {/* La direccion llega del token y no se puede editar: va en el registro
                literal -monoespaciada y esquina dura- porque es un hecho, no una
                lectura de la plataforma. */}
            <div className="rounded-dato bg-panel-alto px-4 py-3">
              {/* Rotulo de un campo: texto normal de 12 px en tinta-tenue. El
                  unico antetitulo de la pantalla es el de la lamina de marca. */}
              <p className="text-[12px] text-tinta-tenue">Tu cuenta</p>
              <p className="dato mt-1 break-all text-[14px] text-tinta">
                {invitacion?.email}
              </p>
              {invitacion && (
                <p className="mt-1.5 text-[12px] text-tinta-tenue">
                  El link vence el {fechaLarga(invitacion.vence)}.
                </p>
              )}
            </div>

            <Campo
              etiqueta="Nombre y apellido"
              valor={nombre}
              onChange={setNombre}
              placeholder="Carla Bianchi"
              ayuda="Es el nombre con el que vas a figurar en el registro de auditoría."
            />
            <Campo
              etiqueta="Contraseña"
              valor={password}
              onChange={setPassword}
              tipo="password"
              requerido
              autoFocus
              ayuda={`Al menos ${MINIMO_DE_CONTRASENA} caracteres. Una frase larga es más segura y más fácil de recordar que una palabra con símbolos.`}
            />
            <Campo
              etiqueta="Repetí la contraseña"
              valor={repetida}
              onChange={setRepetida}
              tipo="password"
              requerido
              error={
                repetida.length > 0 && repetida !== password
                  ? "Las dos contraseñas no coinciden."
                  : undefined
              }
            />

            {/* Solo opacidad: el aviso usa el velo de Critico. Y un error de
                validacion que empuja el boton de abajo mientras alguien esta
                por apretarlo es, ademas, una forma de hacerle errar el clic. */}
            {error && (
              <div className="aparece">
                <Aviso texto={error} tono="error" />
              </div>
            )}

            <Boton
              type="submit"
              variante="primario"
              className="w-full"
              disabled={
                aceptando || password.length < MINIMO_DE_CONTRASENA || password !== repetida
              }
            >
              {aceptando ? "Activando..." : "Activar y entrar"}
            </Boton>
          </form>
        </div>
      </main>
    </div>
  );
}
