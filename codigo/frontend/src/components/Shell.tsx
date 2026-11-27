"use client";

// Chrome de la aplicacion: barra lateral, sesion y navegacion.
//
// La navegacion esta partida en dos grupos porque son dos trabajos distintos y
// muchas veces de dos personas distintas: **Operacion** es el dia a dia -mirar
// la bandeja, revisar una alerta- y la hace quien recibe los correos;
// **Organizacion** es la configuracion del cliente -quien esta protegido, con
// quien opera, quien administra- y la hace el responsable o el tecnico del MSP.
// Mezclarlas en una lista plana obliga a leer nueve items para encontrar uno.
//
// Cada item declara el rol que necesita y los que no alcanzan no se dibujan. No
// es una medida de seguridad -la API verifica cada llamada, y para eso esta- es
// una de honestidad: un menu que ofrece cinco pantallas que van a responder 403
// hace parecer roto lo que en realidad esta funcionando como corresponde.
//
// El **guardia de sesion** vive aca y no en un middleware porque el panel es una
// aplicacion de cliente: sin sesion se manda al login, salvo en las tres rutas
// que existen justamente para no tenerla -el login, aceptar una invitacion y el
// alta de una empresa nueva-.

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Insignia, Logotipo } from "./Marca";
import { JERARQUIA_DE_ROLES, useSesion } from "./SesionProvider";
import { Cargando } from "./ui";
import type { RolDeCuenta } from "@/lib/types";

/** Rutas que se ven sin sesion, y sin el chrome de la aplicacion. */
const RUTAS_SIN_SESION = ["/login", "/invitacion", "/onboarding"];

interface ItemDeNavegacion {
  href: string;
  label: string;
  icono: string;
  /** Rol minimo que puede usar la pantalla. Coincide con el que exige la API. */
  rol: RolDeCuenta;
}

const OPERACION: ItemDeNavegacion[] = [
  { href: "/", label: "Bandeja", icono: "inbox", rol: "lector" },
  { href: "/panel", label: "Panel", icono: "chart", rol: "lector" },
  { href: "/analizar", label: "Analizar", icono: "beaker", rol: "lector" },
  // La vista de privacidad muestra el texto original lado a lado con el
  // anonimizado: es contenido de correos ajenos, asi que es de administrador.
  { href: "/privacidad", label: "Privacidad", icono: "shield", rol: "administrador" },
];

const ORGANIZACION: ItemDeNavegacion[] = [
  { href: "/empresa", label: "Empresa", icono: "building", rol: "administrador" },
  { href: "/equipo", label: "Equipo", icono: "users", rol: "administrador" },
  { href: "/cuentas", label: "Cuentas", icono: "key", rol: "administrador" },
  { href: "/contexto", label: "Contexto", icono: "network", rol: "administrador" },
  { href: "/ajustes", label: "Ajustes", icono: "sliders", rol: "administrador" },
];

function Icono({ nombre }: { nombre: string }) {
  const comun = "h-4 w-4 shrink-0";
  const trazo = {
    fill: "none" as const,
    stroke: "currentColor",
    strokeWidth: 1.6,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };
  switch (nombre) {
    case "inbox":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <path d="M2 11h4l1.5 2.5h5L14 11h4M2 11l2.5-6.5h11L18 11v5.5H2z" />
        </svg>
      );
    case "chart":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <path d="M3 17V9m5 8V4m5 13v-6m5 6V7" />
        </svg>
      );
    case "beaker":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <path d="M7 3h6M8 3v5l-4 7a2 2 0 0 0 1.8 3h8.4A2 2 0 0 0 16 15l-4-7V3" />
        </svg>
      );
    case "shield":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <path d="M10 2.5 4 4.5v5c0 4 2.6 6.9 6 8 3.4-1.1 6-4 6-8v-5z" />
        </svg>
      );
    case "building":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <path d="M3 17h14M4.5 17V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v13M12.5 8H16a1 1 0 0 1 1 1v8M7 6h3M7 9.5h3M7 13h3" />
        </svg>
      );
    case "users":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <circle cx="7.5" cy="6.5" r="2.6" />
          <path d="M2.5 16.5c0-2.6 2.2-4.5 5-4.5s5 1.9 5 4.5M13.4 4.4a2.6 2.6 0 0 1 0 5M14.5 12.4c1.8.5 3 1.9 3 4.1" />
        </svg>
      );
    case "key":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <circle cx="6.5" cy="10" r="3.2" />
          <path d="M9.7 10H17M14.5 10v2.6M17 10v2" />
        </svg>
      );
    case "network":
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <circle cx="10" cy="4" r="2" />
          <circle cx="4.5" cy="15.5" r="2" />
          <circle cx="15.5" cy="15.5" r="2" />
          <path d="M10 6v3.5M10 9.5 5.6 14M10 9.5l4.4 4.5" />
        </svg>
      );
    default:
      return (
        <svg className={comun} viewBox="0 0 20 20" {...trazo} aria-hidden>
          <path d="M3 6h14M3 10h14M3 14h14" />
          <circle cx="7" cy="6" r="1.5" fill="currentColor" stroke="none" />
          <circle cx="13" cy="10" r="1.5" fill="currentColor" stroke="none" />
          <circle cx="9" cy="14" r="1.5" fill="currentColor" stroke="none" />
        </svg>
      );
  }
}

function Grupo({
  titulo,
  items,
  pathname,
}: {
  titulo: string;
  items: ItemDeNavegacion[];
  pathname: string;
}) {
  // El grupo entero desaparece si el rol no puede usar ninguna de sus pantallas:
  // un titulo suelto sin items debajo se lee como una falla de carga.
  if (items.length === 0) return null;

  // El grupo **no** dibuja su titulo. Lo llevaba, en mayusculas espaciadas, y
  // era uno de seis rotulos iguales apilados en una barra de 248 px: a esa
  // altura el rotulo deja de ordenar y pasa a ser ruido. El corte entre
  // Operacion y Organizacion se lee igual por el espacio y la linea, y el
  // nombre del grupo sigue existiendo para quien navega con lector de
  // pantalla, que es donde de verdad hacia falta.
  return (
    <nav aria-label={titulo} className="mb-2 px-3">
      {items.map((item) => {
        const activo =
          item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={activo ? "page" : undefined}
            // Sobre el Monte, la pantalla activa se marca invirtiendo la
            // forma: hueso solido sobre verde.
            //
            // Esquina de control (11 px) y no pildora. Ocho pildoras apiladas
            // en una columna de 248 px no se leen como una lista: cada una se
            // cierra sobre si misma y el conjunto queda apretado. La esquina
            // mas recta deja que se lean como renglones de un mismo menu, que
            // es lo que son.
            className={`mb-0.5 flex items-center gap-2.5 rounded-campo px-3 py-2 text-[14px] transition-colors ${
              activo
                ? "bg-hueso font-medium text-monte"
                : "text-hueso/70 hover:bg-hueso/10 hover:text-hueso"
            }`}
          >
            <Icono nombre={item.icono} />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

/** Aviso de alta incompleta. Aparece solo si de verdad falta algo. */
function CintaDeAlta({ tenantId }: { tenantId: string }) {
  const [pendientes, setPendientes] = useState<number | null>(null);

  useEffect(() => {
    let cancelado = false;
    api
      .onboarding()
      .then((estado) => {
        if (cancelado) return;
        const faltan = estado.checklist.filter((c) => !c.done && !c.optional).length;
        setPendientes(estado.completed && faltan === 0 ? 0 : faltan);
      })
      .catch(() => setPendientes(null));
    return () => {
      cancelado = true;
    };
  }, [tenantId]);

  if (!pendientes) return null;

  return (
    /* La cinta va en el naranja de la marca, solida y a todo el ancho.
       Es la unica pieza fuera de la escala de riesgo que usa un color de la
       escala, y es una decision tomada a conciencia: la puesta en marcha a
       medias es lo que hace que Tero no proteja bien, asi que la cinta tiene
       que interrumpir. En arena no interrumpia nada.
       Lo que la separa de una alerta de correo es la forma, no el color: la
       escala se dibuja siempre como un punto, una barra o un velo sobre papel,
       del tamanio de una fila; esto es una banda solida que cruza la pantalla
       entera. Ninguna alerta de Tero se ve asi, y por eso no se confunden.
       El texto va en crema sobre el naranja, que es una decision tomada
       sabiendo el costo: da 3,45:1 y el minimo para texto chico es 4,5. Se
       compensa con lo que si se puede -14 px y semibold en toda la linea, no
       solo en la primera mitad- y queda igual por debajo. Lo que lo hace
       defendible es que la cinta no es la unica forma de enterarse: el mismo
       aviso esta en el panel y en la pantalla de Empresa, y lo que anuncia no
       es una alerta de fraude sino una configuracion a medias. Si alguna vez
       hay que elegir entre el color y la norma, la salida es oscurecer el
       naranja un 20 %, no achicar el texto. */
    <Link
      href="/onboarding"
      className="flex items-center justify-between gap-3 bg-riesgoso-banda px-8 py-2.5 text-[14px] font-semibold text-hueso transition-colors hover:brightness-[0.94]"
    >
      <span>
        Te falta terminar de configurar Tero.{" "}
        <span className="font-normal text-hueso/85">
          {pendientes === 1 ? "Queda 1 paso." : `Quedan ${pendientes} pasos.`}
        </span>
      </span>
      <span className="shrink-0 font-semibold underline underline-offset-2">
        Ver qué falta
      </span>
    </Link>
  );
}

function Bienvenida() {
  return (
    <div className="grid min-h-screen place-items-center px-6">
      <div className="w-full max-w-lg text-center">
        <div className="flex justify-center">
          <Insignia tamano="grande" />
        </div>
        <h1 className="mt-6 text-[36px] leading-[1.05]">
          Todavia no hay ninguna empresa
        </h1>
        <p className="mx-auto mt-3 max-w-md text-[15px] leading-relaxed text-tinta-suave">
          Tero revisa el correo de tu empresa y avisa cuando algo no cierra. Primero
          necesita conocerla. Son unos minutos.
        </p>
        <div className="mt-7 flex flex-wrap justify-center gap-2.5">
          <Link
            href="/onboarding"
            className="rounded-full bg-monte px-5 py-2.5 text-[14px] font-medium text-hueso transition-colors hover:bg-monte-alto"
          >
            Empezar la puesta en marcha
          </Link>
        </div>
        <details className="mt-8 text-[13px] leading-relaxed text-tinta-tenue">
          <summary className="cursor-pointer">Para el técnico</summary>
          <p className="mt-2">
            Para cargar los correos de ejemplo del informe (dos empresas y unos 3.200
            correos con escenarios de ataque etiquetados) alcanza con{" "}
            <code className="dato rounded-dato bg-panel-alto px-1.5 py-0.5">make seed</code>
            .
          </p>
        </details>
      </div>
    </div>
  );
}

/** Quien esta usando el panel, con que rol y como salir. */
function BloqueDeSesion() {
  const { usuario, rol, esDemo, salir } = useSesion();
  const [saliendo, setSaliendo] = useState(false);

  return (
    /* El pie de la barra, dentro de su propia caja.
       Antes eran cuatro piezas sueltas apiladas contra el borde inferior -el
       nombre, el correo en monoespaciada a todo el ancho, la pastilla del rol
       y un boton de contorno- separadas del resto solo por una linea. Sin nada
       que las agrupara se leian como el final de la lista de navegacion, y la
       direccion larga en mono empujaba el ancho hasta tocar los dos bordes.

       Ahora es un bloque: superficie propia sobre el Monte, el correo recortado
       y el boton reducido a un icono con su rotulo accesible, que es lo unico
       que hacia falta ahi. */
    <div className="p-3">
      <div className="rounded-tarjeta bg-hueso/8 px-3.5 py-3">
        <div className="flex items-center justify-between gap-2">
          <p className="min-w-0 truncate text-[13.5px] font-medium text-hueso">
            {usuario?.full_name || usuario?.email || "Sesión"}
          </p>
          <span className="shrink-0 rounded-full bg-hueso/14 px-2 py-0.5 text-[11px] font-medium text-hueso/75">
            {rol ?? "sin rol"}
          </span>
        </div>
        <p className="dato mt-0.5 truncate text-[11.5px] text-hueso/45">
          {usuario?.email}
        </p>

        {/* El modo demo entra sin credenciales: conviene que se vea, porque es
            la vulnerabilidad que el login vino a cerrar.

            Va en Celeste Pampa y no en Ambar Aviso. Que la instalacion este en
            modo demo es un estado del sistema, no el nivel de riesgo de un
            correo, y la pastilla esta fija en la barra de todas las pantallas:
            ambar permanente ahi le gasta el significado al ambar que si avisa. */}
        {esDemo && (
          <span className="mt-2.5 inline-flex items-center rounded-full bg-pampa/25 px-2 py-0.5 text-[11.5px] font-medium text-pampa">
            modo demo
          </span>
        )}

        <button
          type="button"
          disabled={saliendo}
          onClick={() => {
            setSaliendo(true);
            salir();
          }}
          className="mt-3 flex w-full items-center justify-center gap-2 rounded-campo border border-hueso/20 py-1.5 text-[12.5px] font-medium text-hueso/70 transition-colors hover:border-hueso/45 hover:bg-hueso/8 hover:text-hueso disabled:opacity-45"
        >
          {/* Puerta con flecha: el gesto de salir, dibujado. Sin el, el boton
              era el unico elemento de la barra sin icono. */}
          <svg viewBox="0 0 16 16" aria-hidden className="h-3.5 w-3.5">
            <path
              d="M6.25 13.25H3.5a1 1 0 0 1-1-1V3.75a1 1 0 0 1 1-1h2.75"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.4"
              strokeLinecap="round"
            />
            <path
              d="M10 10.75 13 8l-3-2.75M12.75 8H6"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.4"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          {saliendo ? "Cerrando..." : "Cerrar sesión"}
        </button>
      </div>
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const {
    empresas,
    tenantId,
    tenant,
    setTenantId,
    loading,
    error,
    sinEmpresas,
    autenticado,
    esDemo,
    rol,
  } = useSesion();

  const sinChrome = RUTAS_SIN_SESION.some((ruta) => pathname.startsWith(ruta));

  // Guardia de sesion. Va en un efecto y no en el cuerpo porque redirigir
  // durante el render es lo que hace que React avise por actualizar el router
  // mientras dibuja.
  useEffect(() => {
    if (sinChrome || loading || error !== null || sinEmpresas) return;
    if (!autenticado) router.replace("/login");
  }, [sinChrome, loading, error, sinEmpresas, autenticado, router]);

  // El login, la invitacion y el alta guiada se muestran sin el chrome: son
  // tareas de una sola cosa, y la barra lateral ofreceria diez salidas de un
  // recorrido que conviene terminar (y, en dos de los tres casos, todavia no hay
  // sesion con la que dibujarla).
  if (sinChrome) {
    return <>{children}</>;
  }

  if (error) {
    return (
      <div className="grid min-h-screen place-items-center p-6">
        {/* Superficie sola: el bloque dice que algo fallo, no contiene una
            seccion. El velo de Critico ya lo recorta contra el lienzo y el
            borde encima lo volvia una cajita con marco. */}
        <div className="max-w-lg rounded-tarjeta bg-critico-velo p-6">
          <h1 className="text-[17px] font-semibold text-critico-texto">
            No se pudo cargar la plataforma
          </h1>
          <p className="mt-2 text-[14px] leading-relaxed text-tinta-suave">{error}</p>
          <pre className="dato mt-4 overflow-x-auto rounded-dato border border-borde-suave bg-transparent p-3 text-tinta-suave">
            make seed{"\n"}make api
          </pre>
        </div>
      </div>
    );
  }

  if (sinEmpresas) return <Bienvenida />;

  if (loading) return <Cargando texto="Cargando la sesion..." />;
  // El efecto de arriba ya esta llevando al login: no se dibuja nada del panel.
  if (!autenticado) return null;

  const visibles = (items: ItemDeNavegacion[]) =>
    items.filter(
      (item) =>
        rol !== null && JERARQUIA_DE_ROLES[rol] >= JERARQUIA_DE_ROLES[item.rol],
    );

  return (
    <div className="flex min-h-screen">
      {/* La barra se queda quieta y es ella la que scrollea por dentro. Antes se
          estiraba con el contenido, asi que en una bandeja de 3.000 correos el
          bloque de sesion -y el boton de salir- quedaban a seis mil pixeles del
          unico lugar desde donde se los podia buscar. */}
      <aside className="sobre-monte sticky top-0 flex h-screen w-[248px] shrink-0 flex-col bg-monte text-hueso">
        {/* El logotipo, al margen izquierdo y sin bajada. Decia "antiphishing"
            debajo: en la barra de la propia aplicacion, a nadie que ya entro
            hay que explicarle a que vino. */}
        <div className="px-6 pb-7 pt-7">
          <Link href="/" aria-label="Tero, ir a la bandeja">
            <Logotipo className="h-[26px] w-auto text-hueso" />
          </Link>
        </div>

        {/* La empresa se presenta por su nombre, sin rotulo que diga "Empresa":
            es el unico nombre propio de la barra y no se confunde con nada. */}
        <div className="border-b border-hueso/12 px-6 pb-5">

          {/* El conmutador de empresas existe solo en modo demo: es el control con
              el que se demuestra en vivo el aislamiento logico entre clientes.
              Con autenticacion real la empresa sale de la sesion y no se elige. */}
          {esDemo ? (
            <select
              aria-label="Empresa"
              value={tenantId ?? ""}
              onChange={(event) => setTenantId(event.target.value)}
              disabled={loading || empresas.length === 0}
              // Contorno siempre, superficie recien al tocarlo: es un control,
              // y es la misma receta que el boton de cerrar sesion que esta
              // doce lineas mas abajo en la misma barra. Tenia el velo pintado
              // de entrada, asi que los dos unicos controles de la barra se
              // dibujaban distinto.
              className="selector selector-claro mt-1.5 w-full cursor-pointer rounded-campo border border-hueso/20 bg-transparent px-2.5 py-2 text-[13.5px] text-hueso outline-none transition-colors hover:border-hueso/40 hover:bg-hueso/8"
            >
              {empresas.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          ) : (
            <p className="text-[15px] font-medium leading-snug text-hueso">
              {tenant?.name}
            </p>
          )}

          {tenant && (
            <p className="dato mt-1.5 truncate text-[11.5px] text-hueso/45">
              {tenant.domains.join(", ")}
            </p>
          )}
        </div>

        {/* Los dos grupos se separan por el espacio y una linea, no por dos
            rotulos en mayusculas. */}
        <div className="flex-1 overflow-y-auto px-2.5 py-4">
          <Grupo titulo="Operación" items={visibles(OPERACION)} pathname={pathname} />
          {visibles(ORGANIZACION).length > 0 && (
            <hr className="mx-3 my-3 border-0 border-t border-hueso/12" />
          )}
          <Grupo
            titulo="Organización"
            items={visibles(ORGANIZACION)}
            pathname={pathname}
          />
        </div>

        <BloqueDeSesion />
      </aside>

      <main className="min-w-0 flex-1 overflow-x-hidden">
        {tenantId && <CintaDeAlta key={tenantId} tenantId={tenantId} />}
        {/* El `key` es la ruta, y ese es todo el truco de la transicion:
            cuando cambia, React desmonta el contenido viejo y monta el nuevo,
            y la animacion de `.entra-pantalla` vuelve a correr. Sin el `key`,
            React reusa el mismo nodo entre dos rutas y la animacion no se
            dispara nunca.

            No hay animacion de salida, y es a proposito: para que la pantalla
            vieja se despida habria que retenerla mientras entra la nueva, lo
            que significa dos arboles montados a la vez y la navegacion
            esperando a que termine una animacion. En una herramienta que se usa
            todo el dia, eso es mas caro que lindo. Entra la nueva y listo. */}
        <div key={pathname} className="entra-pantalla">
          {children}
        </div>
      </main>
    </div>
  );
}
