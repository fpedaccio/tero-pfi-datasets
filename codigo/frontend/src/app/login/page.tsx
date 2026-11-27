"use client";

// Inicio de sesion.
//
// Dos cosas de esta pantalla no son obvias.
//
// **El error es siempre el mismo.** La API no distingue "ese correo no existe"
// de "la contrasena no coincide", y la interfaz no lo intenta arreglar: un
// formulario que dice "esa cuenta no existe" es un formulario que sirve para
// averiguar quien tiene cuenta en la plataforma.
//
// **Puede hacer falta elegir empresa.** El correo es unico por empresa y no
// globalmente, porque la misma persona -el tecnico del MSP de la Seccion 3.5-
// administra varias PyMEs. Si la contrasena valida en mas de una, el login no
// elige por su cuenta: devuelve las candidatas y se reintenta con la elegida.
//
// **Es el primer contacto con la marca.** La pantalla se parte en dos: una
// lamina de Verde Monte -la misma que abre la presentacion- con el logotipo, y
// el formulario sobre papel. Antes era una tarjeta suelta en el medio de la
// nada con el isotipo metido en una caja cuadrada, donde quedaba flotando
// chiquito: el isotipo es apaisado y se mide por el ancho.

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Logotipo } from "@/components/Marca";
import { useSesion } from "@/components/SesionProvider";
import { Aviso, Boton, Campo, Selector } from "@/components/ui";
import { api } from "@/lib/api";
import type { TenantResumen } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const { entrar } = useSesion();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [empresas, setEmpresas] = useState<TenantResumen[]>([]);
  const [empresa, setEmpresa] = useState("");
  const [entrando, setEntrando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const enviar = async (tenantId?: string) => {
    setError(null);
    setEntrando(true);
    try {
      const resultado = await api.login(email.trim(), password, tenantId);

      if (resultado.requiere_empresa) {
        setEmpresas(resultado.empresas);
        setEmpresa(resultado.empresas[0]?.id ?? "");
        return;
      }
      if (!resultado.token) {
        setError("No pudimos abrir la sesión. Volvé a intentar.");
        return;
      }

      await entrar(resultado);
      router.replace("/");
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setEntrando(false);
    }
  };

  const eligiendoEmpresa = empresas.length > 0;

  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,27rem)_1fr]">
      {/* La lamina de marca. Sobre Monte el texto va en hueso con opacidades y el
          contenedor lleva `sobre-monte` para que el foco de teclado se vea. El
          tono es sereno a proposito: la marca se presenta, no vende. */}
      <aside className="sobre-monte flex flex-col justify-between gap-12 bg-monte px-8 py-10 text-hueso lg:px-12 lg:py-14">
        <Logotipo className="w-[128px] text-hueso" />
        <div>
          <p className="rotulo text-hueso/55">Antiphishing para PyMEs</p>
          <p className="display mt-4 max-w-[22rem] text-[24px] leading-[1.25] text-hueso">
            El tero grita antes de que pase algo. Acá hace lo mismo con el correo de
            tu empresa.
          </p>
        </div>
        {/* Aca decia "Cuatro capas leen cada correo y dejan escrito por que
            llegaron a ese veredicto". Era la arquitectura explicada al pie de
            una lamina de marca, donde no la lee nadie: quien esta en esta
            pantalla quiere entrar, no entender el motor, y "cuatro capas" no
            significa nada para alguien que todavia no vio una alerta.

            Lo que si le sirve saber antes de escribir su contrasena es que
            Tero no se lleva su correo a ningun lado. Es ademas lo que mejor
            distingue al producto, y la unica promesa que conviene hacer donde
            la persona todavia no vio nada. */}
        {/* El candado va aca y no es una contradiccion con la marca.
            `docs/marca-interfaz.md` prohibe candados y escudos **como icono de
            marca**: son el uniforme de la categoria enterprise y Tero avisa, no
            encierra. Esto es otra cosa: un icono funcional al lado de una
            afirmacion concreta sobre donde viven los datos. El isotipo de la
            pantalla sigue siendo el tero, arriba. */}
        <p className="flex max-w-[22rem] items-center gap-2.5 text-[13.5px] leading-relaxed text-hueso/70">
          <svg
            viewBox="0 0 16 16"
            aria-hidden
            className="h-3.5 w-3.5 shrink-0 text-hueso/55"
          >
            <path
              d="M4.75 7V5.25a3.25 3.25 0 0 1 6.5 0V7"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.4"
              strokeLinecap="round"
            />
            <rect
              x="3.25"
              y="7"
              width="9.5"
              height="6.75"
              rx="1.6"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.4"
            />
          </svg>
          <span className="text-balance">
            El contenido de tus correos no sale de tus servidores.
          </span>
        </p>
      </aside>

      <main className="flex items-center justify-center px-6 py-12 lg:px-10">
        <div className="w-full max-w-[26rem]">
          <div>
            <h1 className="text-[32px] leading-[1.1]">Entrar a Tero</h1>
            <p className="mt-2.5 text-[14.5px] leading-relaxed text-tinta-suave">
              Lo que ves y lo que podés configurar dependen del rol de tu cuenta.
            </p>
          </div>

          <form
            /* Sin fondo propio, solo el contorno. Es la unica caja de la
               pantalla: sobre el lienzo vacio no necesita superficie para
               distinguirse, y sin ella los dos campos -que suben al enfocarlos-
               pasan a ser lo unico que resalta, que es donde tiene que ir la
               mirada.
               Decia que los campos suben a hueso: dejaron de hacerlo cuando se
               saco el blanco de las superficies, y el contorno es `borde-suave`
               como el de la tarjeta de papel y el del formulario de invitacion,
               que es la misma caja en la otra pantalla sin sesion. */
            className="mt-7 space-y-5 rounded-tarjeta border border-borde-suave px-6 py-6"
            onSubmit={(evento) => {
              evento.preventDefault();
              enviar(eligiendoEmpresa ? empresa : undefined);
            }}
          >
            <Campo
              etiqueta="Correo"
              valor={email}
              onChange={setEmail}
              placeholder="direccion@andina.com.ar"
              tipo="email"
              requerido
              mono
              disabled={eligiendoEmpresa}
              autoFocus
            />
            <Campo
              etiqueta="Contraseña"
              valor={password}
              onChange={setPassword}
              tipo="password"
              requerido
              disabled={eligiendoEmpresa}
            />

            {eligiendoEmpresa && (
              <div className="space-y-3 border-t border-borde-suave pt-5">
                <Selector
                  etiqueta="Empresa"
                  valor={empresa}
                  onChange={setEmpresa}
                  opciones={empresas.map((item) => ({
                    valor: item.id,
                    etiqueta: `${item.name} (${item.domains.join(", ")})`,
                  }))}
                  ayuda="Tu correo tiene cuenta en más de una empresa. Elegí con cuál querés entrar: cada una es un cliente separado, con sus propios correos y su propia configuración."
                />
                <button
                  type="button"
                  onClick={() => {
                    setEmpresas([]);
                    setEmpresa("");
                  }}
                  className="text-[12.5px] font-medium text-tinta-suave underline underline-offset-2 hover:text-tinta"
                >
                  Usar otra cuenta
                </button>
              </div>
            )}

            {error && <Aviso texto={error} tono="error" />}

            <Boton
              type="submit"
              variante="primario"
              className="w-full"
              disabled={entrando || !email.trim() || !password}
            >
              {entrando ? "Entrando..." : eligiendoEmpresa ? "Entrar a esta empresa" : "Entrar"}
            </Boton>
          </form>

          {/* Aca iba un bloque "Cuentas de ejemplo" con `make seed` y un correo
              de demostracion. Se saco entero, no se condiciono.

              Dos razones. La de producto: una pantalla de inicio de sesion que
              muestra credenciales le ensenia a cualquiera que esa pantalla es un
              lugar donde se leen credenciales, que es justo el habito que un
              producto antiphishing no puede fomentar. La de la defensa del PFI:
              la demo se presenta en vivo y el cartel no suma nada que el que
              presenta no sepa.

              Donde quedan las cuentas: `make seed` las imprime por rol al
              sembrar, y la contrasena esta en
              `backend/antiphishing/seed/generator.py` (CONTRASENA_DEMO). */}

          <p className="mt-5 text-[13px] leading-relaxed text-tinta-tenue">
            ¿Todavía no tenés empresa dada de alta?{" "}
            <Link
              href="/onboarding"
              className="font-medium text-acento underline underline-offset-2 hover:text-monte"
            >
              Empezar la puesta en marcha
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
