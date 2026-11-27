"use client";

// Ajustes: sensibilidad, umbrales finos, conectores y auditoria.
//
// La pantalla tiene dos niveles de control sobre la misma cosa, y eso es
// deliberado. Arriba estan los **perfiles de sensibilidad**, que es la decision
// que puede tomar Martin -el socio gerente de la Seccion 3.5, que delega lo
// tecnico-: preferir que le avisen de mas o de menos. Abajo estan los **tres
// umbrales numericos**, que es la misma decision expresada en la escala del
// motor, para quien sabe leerla.
//
// Mover los umbrales a mano deja el perfil en "personalizado" en lugar de mentir
// diciendo que sigue siendo el equilibrado. Y guardar reevalua la bandeja en el
// acto: es lo que hace util la pantalla en la exposicion, porque se ve el
// compromiso entre deteccion y falsos positivos de la Seccion 2.1.4 en vivo, en
// lugar de explicarlo con palabras.

import type { CSSProperties } from "react";
import { useCallback, useEffect, useRef, useState } from "react";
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
  Opciones,
  SecretoDeUnaVez,
  Tabla,
  Tarjeta,
} from "@/components/ui";
import { api } from "@/lib/api";
import { NIVELES, NOMBRES_DE_CAPA, cifra, fechaCorta } from "@/lib/riesgo";
import type {
  AuditEntry,
  MarcadoLegitimo,
  Connector,
  ProveedorDeCorreo,
  Sensibilidad,
  TenantProfile,
  Thresholds,
  TokenDeExtension,
} from "@/lib/types";

// Los mismos valores que aplica la API al elegir un perfil. Se repiten aca solo
// para poder mostrar si los umbrales actuales coinciden con alguno.
const UMBRALES_POR_PERFIL: Record<string, [number, number, number]> = {
  conservador: [45, 70, 88],
  equilibrado: [35, 60, 80],
  estricto: [25, 48, 70],
};

/** Lo que cambia entre los conectores reales: nombres y lo que hace la baja. */
const PROVEEDORES_DE_CORREO: Record<
  ProveedorDeCorreo,
  { nombre: string; empresa: string; baja: string }
> = {
  gmail: {
    nombre: "Gmail",
    empresa: "Google",
    baja: "Le sacamos el permiso a Google y borramos la autorización guardada.",
  },
  outlook: {
    nombre: "Outlook",
    empresa: "Microsoft",
    baja:
      "Borramos la autorización guardada. El permiso se retira desde tu cuenta de Microsoft (Seguridad → Aplicaciones con acceso).",
  },
};

function esProveedorDeCorreo(provider: string): provider is ProveedorDeCorreo {
  return provider in PROVEEDORES_DE_CORREO;
}

// Nombre de cada capa dicho por lo que mira, no por su numero. "Capa 3" no
// informa ni siquiera a quien abre el desplegable tecnico: con el nombre
// descriptivo al lado, las barras de peso pasan a significar algo. El orden y
// las claves son los que devuelve la API; si apareciera una capa nueva, el
// cuadro cae al nombre numerico de antes.
/** El nombre de una capa a partir de su clave de peso (`capa_3`).
 *
 * Esta pantalla tenia su propia tabla de nombres, distinta de la de
 * `lib/riesgo.ts` y de la de la extension: tres juegos para las mismas cinco
 * capas. Ahora sale de la unica fuente, y si la clave no es `capa_N` cae al
 * texto crudo en lugar de romper. */
function nombreDeCapa(clave: string): string {
  const numero = Number(clave.replace("capa_", ""));
  return NOMBRES_DE_CAPA[numero] ?? clave.replace("capa_", "Capa ");
}

// Como se lee cada estado del conector en pantalla. Solo cambia la palabra que
// se muestra: el estado que llega de la API es el que decide el tono y las
// acciones, y sigue intacto. "error" a secas, al lado del nombre de un
// proveedor, se lee como si Gmail estuviera roto; y "pendiente" no dice que lo
// que falta es conectarlo.
const ESTADO_LEGIBLE: Record<string, string> = {
  error: "con error",
  sincronizando: "actualizando",
  pendiente: "sin conectar",
};

/** Botones de un conector real (Gmail u Outlook), segun en que estado esta.
 *
 * Es un componente aparte porque la tarjeta de conectores itera proveedores y
 * solo los reales tienen acciones: los correos de ejemplo se siembran por linea de
 * comandos y no hay nada que autorizar.
 */
function AccionesDeConector({
  proveedor,
  conector,
  ocupado,
  onConectar,
  onSincronizar,
  onDesconectar,
}: {
  proveedor: ProveedorDeCorreo;
  conector: Connector;
  ocupado: string | null;
  onConectar: (casilla: string) => void;
  onSincronizar: () => void;
  onDesconectar: () => void;
}) {
  const [pidiendoCasilla, setPidiendoCasilla] = useState(false);
  const [confirmando, setConfirmando] = useState(false);
  const [casilla, setCasilla] = useState(conector.account || "");
  const { nombre, empresa, baja } = PROVEEDORES_DE_CORREO[proveedor];

  const conectado = conector.status === "conectado";
  const sincronizando = conector.status === "sincronizando";

  if (sincronizando || ocupado === "sincronizando") {
    return <Boton tamano="chico" disabled>Actualizando...</Boton>;
  }

  return (
    <>
      {conectado ? (
        <>
          {/* Va a buscar correos nuevos a Gmail: es la misma operacion que
              el boton de la bandeja y lleva el mismo icono, para que se
              reconozca entre pantallas. «Desconectar», al lado, va sin: es la
              salida y no se la invita con un dibujo. */}
          <Boton
            tamano="chico"
            onClick={onSincronizar}
            disabled={Boolean(ocupado)}
            icono="recargar"
          >
            Actualizar ahora
          </Boton>
          <Boton
            tamano="chico"
            variante="sutil"
            onClick={() => setConfirmando(true)}
            disabled={Boolean(ocupado)}
          >
            Desconectar
          </Boton>
        </>
      ) : (
        /* El sobre: lo que se conecta es una casilla de correo. Es el icono
           del repertorio que ya existia para esto. */
        <Boton
          tamano="chico"
          variante="primario"
          onClick={() => setPidiendoCasilla(true)}
          disabled={Boolean(ocupado)}
          icono="correo"
        >
          {conector.status === "error" ? "Reconectar" : `Conectar ${nombre}`}
        </Boton>
      )}

      <Dialogo
        abierto={pidiendoCasilla}
        onCerrar={() => setPidiendoCasilla(false)}
        titulo={`Conectar una casilla de ${nombre}`}
        descripcion={`Te vamos a llevar a una pantalla de ${empresa}. El permiso que pedimos es de sólo lectura.`}
        pie={
          <>
            <Boton variante="sutil" onClick={() => setPidiendoCasilla(false)}>
              Cancelar
            </Boton>
            <Boton
              variante="primario"
              onClick={() => {
                setPidiendoCasilla(false);
                onConectar(casilla.trim().toLowerCase());
              }}
            >
              Ir a {empresa}
            </Boton>
          </>
        }
      >
        {/* La ayuda dice el beneficio para quien la lee y no el mecanismo: que
            el valor viaje como sugerencia a la pantalla de Google es como
            funciona, no lo que el usuario gana. Es el mismo texto que usa el
            paso 4 del alta, para que el campo se reconozca entre pantallas. */}
        <Campo
          etiqueta="Casilla a conectar"
          valor={casilla}
          onChange={setCasilla}
          placeholder="nombre@empresa.com.ar"
          tipo="email"
          mono
          autoFocus
          ayuda={`Si tenés varias sesiones de ${empresa} abiertas, esto evita que autorices la cuenta equivocada.`}
        />
      </Dialogo>

      <Dialogo
        abierto={confirmando}
        onCerrar={() => setConfirmando(false)}
        titulo={`Desconectar ${nombre}`}
        descripcion={baja}
        pie={
          <>
            <Boton variante="sutil" onClick={() => setConfirmando(false)}>
              Cancelar
            </Boton>
            <Boton
              variante="peligro"
              onClick={() => {
                setConfirmando(false);
                onDesconectar();
              }}
            >
              Desconectar
            </Boton>
          </>
        }
      >
        <p className="text-[13.5px] leading-relaxed text-tinta-tenue">
          Los correos que ya entraron <strong>se quedan</strong>. Lo que se corta es la
          entrada de correo nuevo, hasta que lo vuelvas a conectar.
        </p>
      </Dialogo>
    </>
  );
}

/**
 * La escala de 0 a 100 dibujada como las cuatro bandas que producen los
 * umbrales.
 *
 * Tres deslizadores sueltos no dejan ver lo unico que importa de un umbral: que
 * tan ancha queda cada banda. Subir "critico" a 95 no se siente distinto de
 * subirlo a 85 mirando un numero, y se ve enseguida mirando cuanto se achica el
 * rojo.
 *
 * Cada banda lleva **su etiqueta escrita debajo, junto al rango**: el color por
 * si solo no comunica a quien no lo distingue, y ademas nadie nace sabiendo que
 * el naranja de esta pantalla significa "verificar por otro canal". La franja de
 * color es la ayuda; el texto es el dato.
 */
function EscalaDeRiesgo({
  umbrales,
}: {
  umbrales: Pick<Thresholds, "suspicious" | "risky" | "critical">;
}) {
  const bandas = [
    { nivel: "limpio", desde: 0, hasta: umbrales.suspicious },
    { nivel: "sospechoso", desde: umbrales.suspicious, hasta: umbrales.risky },
    { nivel: "riesgoso", desde: umbrales.risky, hasta: umbrales.critical },
    { nivel: "critico", desde: umbrales.critical, hasta: 100 },
  ] as const;

  return (
    <div>
      {/* Rotulo de una cifra, no antetitulo: texto normal de 12 px en
          tinta-tenue. Apilados con los de las demas tarjetas, los antetitulos
          dejaban de ordenar y pasaban a competir entre si. */}
      <p className="text-[12px] text-tinta-tenue">Cómo queda la escala</p>
      <div
        className="mt-2.5 flex h-2.5 gap-0.5 overflow-hidden rounded-full"
        aria-hidden
      >
        {bandas.map((banda) => (
          <div
            key={banda.nivel}
            className={NIVELES[banda.nivel].barra}
            // El ancho es el rango real de la banda, no una proporcion fija: ahi
            // esta la informacion que el numero suelto no da.
            style={{ width: `${Math.max(0, banda.hasta - banda.desde)}%` }}
          />
        ))}
      </div>
      <dl className="mt-3 grid gap-x-4 gap-y-2 sm:grid-cols-4">
        {bandas.map((banda) => {
          const estilo = NIVELES[banda.nivel];
          return (
            <div key={banda.nivel} className="min-w-0">
              <dt className={`text-[13px] font-semibold ${estilo.texto}`}>
                {estilo.etiqueta}
              </dt>
              <dd className="cifra mt-0.5 text-[12.5px] text-tinta-suave">
                {banda.desde} a {banda.hasta}
              </dd>
              <dd className="mt-0.5 text-[12px] leading-snug text-tinta-tenue">
                {estilo.consigna}
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

/** Nombre del archivo o del parametro que el tecnico necesita para destrabar un
 *  error de OAuth, escondido detras de un desplegable.
 *
 *  Quien ve este aviso es la administradora de la PyME, y para ella el nombre de
 *  un archivo del servidor no es accionable: lo unico accionable es saber si
 *  puede resolverlo ella o no. El dato exacto no se tira -sin el, el tecnico que
 *  instalo Tero no sabe donde mirar-, baja un clic.
 */
function DetalleTecnico({ children }: { children: React.ReactNode }) {
  return (
    // El `summary` se puede enfocar con el teclado, pero no entra en la lista
    // de controles que globals.css pinta con el anillo de foco -ahi estan a,
    // button, input, select y textarea-, asi que quien navega con Tab lo
    // atravesaba sin ver donde estaba parado. El anillo se pide aca con las
    // mismas dos medidas y el mismo verde de acento que usa el resto, y se le
    // suma la respuesta al pasar por encima: todo lo que se toca contesta.
    <details className="mt-1.5">
      <summary className="cursor-pointer text-[12.5px] opacity-80 transition-opacity hover:opacity-100 rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">Para el técnico</summary>
      <p className="mt-1 text-[12.5px] leading-relaxed opacity-80">{children}</p>
    </details>
  );
}

/** Traduce el motivo tecnico del callback a algo que se pueda leer y accionar. */
function motivoDeOAuth(motivo: string | null, proveedor: ProveedorDeCorreo): React.ReactNode {
  const { nombre, empresa } = PROVEEDORES_DE_CORREO[proveedor];
  switch (motivo) {
    case "acceso_denegado":
      return `No se autorizó el acceso: se cerró la pantalla de ${empresa} o se rechazó el permiso. Probá de nuevo.`;
    case "estado_invalido":
      return `El pedido venció o ya se había usado. Empezá otra vez desde «Conectar ${nombre}».`;
    case "configuracion_incompleta":
      return (
        <>
          Falta una credencial de {empresa} del lado del servidor. Esto lo tiene que resolver
          quien instaló Tero.
          <DetalleTecnico>
            {proveedor === "outlook" ? (
              <>
                <span className="dato">AP_MS_CLIENT_ID</span> y{" "}
                <span className="dato">AP_MS_CLIENT_SECRET</span>: la aplicación registrada en
                Microsoft Entra ID.
              </>
            ) : (
              <>
                <span className="dato">credentials_web.json</span>. Está explicado en el README.
              </>
            )}
          </DetalleTecnico>
        </>
      );
    case "canje_fallido":
      return (
        <>
          {empresa} rechazó la autorización. Probá otra vez; si sigue, es un problema de
          configuración del servidor.
          <DetalleTecnico>Revisar la URI de redirección.</DetalleTecnico>
        </>
      );
    default:
      return `No pudimos conectar con ${nombre}.`;
  }
}

function perfilQueCoincide(u: Thresholds): Sensibilidad {
  for (const [nombre, valores] of Object.entries(UMBRALES_POR_PERFIL)) {
    if (u.suspicious === valores[0] && u.risky === valores[1] && u.critical === valores[2]) {
      return nombre as Sensibilidad;
    }
  }
  return "personalizado";
}

export default function AjustesPage() {
  // La pantalla configura el motor de toda la empresa y muestra su auditoria:
  // es de administrador. El envoltorio evita que llegar por una direccion
  // escrita a mano termine en cuatro errores 403 seguidos.
  return (
    <SoloRol minimo="administrador" titulo="Ajustes">
      <Ajustes />
    </SoloRol>
  );
}

function Ajustes() {
  const { tenantId, tenant } = useSesion();
  const [perfil, setPerfil] = useState<TenantProfile | null>(null);
  const [umbrales, setUmbrales] = useState<Thresholds | null>(null);
  const [borrador, setBorrador] = useState({ suspicious: 35, risky: 60, critical: 80 });
  const [conectores, setConectores] = useState<Connector[]>([]);
  const [auditoria, setAuditoria] = useState<AuditEntry[]>([]);
  const [legitimos, setLegitimos] = useState<MarcadoLegitimo[]>([]);
  const [dandoDeBaja, setDandoDeBaja] = useState<number | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tokenDeExtension, setTokenDeExtension] = useState<TokenDeExtension | null>(null);
  const [generandoToken, setGenerandoToken] = useState(false);
  const [ocupadoConector, setOcupadoConector] = useState<string | null>(null);
  const [avisoDeOAuth, setAvisoDeOAuth] = useState<{
    tono: "exito" | "error";
    texto: React.ReactNode;
  } | null>(null);

  // Descarta respuestas tardias al cambiar de empresa.
  const peticionActual = useRef(0);

  /** Da de baja un remitente marcado como legitimo.
   *
   * Al darlo de baja, el servidor vuelve a puntuar los correos de ese
   * remitente: las senales de novedad que la marca apagaba se vuelven a
   * contar. Por eso el aviso dice que los correos se revisan de nuevo y no
   * solo que la marca se borro.
   */
  const darDeBaja = async (item: MarcadoLegitimo) => {
    setDandoDeBaja(item.id);
    try {
      await api.darDeBajaMarcado(item.id);
      setLegitimos((previos) => previos.filter((otro) => otro.id !== item.id));
      setMensaje(
        `Listo. ${item.sender_email} vuelve a mirarse como cualquier otro remitente, y revisamos de nuevo sus correos.`,
      );
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "No se pudo dar de baja.");
    } finally {
      setDandoDeBaja(null);
    }
  };

  const cargar = useCallback(async () => {
    if (!tenantId) return;
    const miPeticion = ++peticionActual.current;
    setUmbrales(null);
    try {
      const [p, u, c, a, l] = await Promise.all([
        api.empresa(),
        api.thresholds(),
        api.connectors(),
        api.audit().catch(() => []),
        api.marcadosLegitimos().catch(() => []),
      ]);
      if (miPeticion !== peticionActual.current) return;
      setPerfil(p);
      setUmbrales(u);
      setBorrador({ suspicious: u.suspicious, risky: u.risky, critical: u.critical });
      setConectores(c);
      setAuditoria(a);
      setLegitimos(l);
      setError(null);
    } catch (excepcion) {
      if (miPeticion !== peticionActual.current) return;
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  }, [tenantId]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  // Vuelta del consentimiento de Google o de Microsoft. El resultado llega
  // como query param (?gmail=... u ?outlook=...) porque el callback lo recibe
  // el backend -es el unico que puede canjear el codigo, tiene el
  // client_secret- y de ahi redirige aca.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const proveedor: ProveedorDeCorreo | null = params.has("gmail")
      ? "gmail"
      : params.has("outlook")
        ? "outlook"
        : null;
    if (!proveedor) return;
    const resultado = params.get(proveedor);

    if (resultado === "ok") {
      const cuenta = params.get("cuenta") || "";
      setAvisoDeOAuth({
        tono: "exito",
        texto: `Listo, ${PROVEEDORES_DE_CORREO[proveedor].nombre} quedó conectado${cuenta ? ` para ${cuenta}` : ""}. Ya podés traer el correo.`,
      });
    } else {
      setAvisoDeOAuth({ tono: "error", texto: motivoDeOAuth(params.get("motivo"), proveedor) });
    }
    // Se limpia la URL para que recargar no repita el aviso.
    window.history.replaceState({}, "", window.location.pathname);
    cargar();
  }, [cargar]);

  // Mientras el conector esta sincronizando, el estado se refresca solo: el
  // trabajo corre en segundo plano en el servidor y puede tardar minutos.
  const sincronizando = conectores.some((c) => c.status === "sincronizando");
  useEffect(() => {
    if (!sincronizando) return;
    const reloj = setInterval(cargar, 4000);
    return () => clearInterval(reloj);
  }, [sincronizando, cargar]);

  const generarTokenDeExtension = async () => {
    setGenerandoToken(true);
    setError(null);
    try {
      setTokenDeExtension(await api.tokenDeExtension());
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setGenerandoToken(false);
    }
  };

  // -- conectores de Gmail y Outlook --------------------------------------- //

  const conectar = async (proveedor: ProveedorDeCorreo, casilla: string) => {
    setOcupadoConector("conectando");
    setError(null);
    try {
      const { authorization_url } = await api.iniciarOAuth(proveedor, {
        account: casilla,
        return_to: "ajustes",
      });
      // Redireccion de pagina completa y no popup: sin bloqueadores de
      // ventanas ni postMessage, y el proveedor devuelve el navegador a esta
      // misma pantalla con ?gmail=ok|error (u ?outlook=...).
      window.location.href = authorization_url;
    } catch (excepcion) {
      setOcupadoConector(null);
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  const sincronizar = async (proveedor: ProveedorDeCorreo) => {
    setOcupadoConector("sincronizando");
    setError(null);
    try {
      await api.sincronizarConector(proveedor);
      // Se dice que tarda: sin eso el usuario aprieta "Actualizar ahora" tres
      // veces seguidas creyendo que no paso nada, porque el trabajo corre en
      // segundo plano y la fila no cambia en el acto.
      setMensaje("Estamos trayendo el correo. Puede tardar unos minutos.");
      await cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setOcupadoConector(null);
    }
  };

  const desconectar = async (proveedor: ProveedorDeCorreo) => {
    setOcupadoConector("desconectando");
    setError(null);
    try {
      await api.desconectarConector(proveedor);
      setMensaje(
        `${PROVEEDORES_DE_CORREO[proveedor].nombre} desconectado. Los correos que ya entraron se conservan.`,
      );
      await cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setOcupadoConector(null);
    }
  };

  const aplicarPerfil = async (nuevo: Sensibilidad) => {
    if (!tenantId || nuevo === "personalizado") return;
    setGuardando(true);
    setError(null);
    try {
      const actualizado = await api.actualizarEmpresa({ sensitivity: nuevo });
      setPerfil(actualizado);
      setUmbrales(actualizado.thresholds);
      setBorrador({
        suspicious: actualizado.thresholds.suspicious,
        risky: actualizado.thresholds.risky,
        critical: actualizado.thresholds.critical,
      });
      setMensaje(
        `Listo, quedó en ${nuevo}. Revisamos la bandeja de nuevo con ${UMBRALES_POR_PERFIL[nuevo].join(" / ")}.`,
      );
      await cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setGuardando(false);
    }
  };

  const guardarUmbrales = async () => {
    if (!tenantId) return;
    // Los umbrales tienen que estar ordenados o la escala pierde sentido. La API
    // lo valida tambien: esto es para dar el error antes de la ida y vuelta.
    if (!(borrador.suspicious < borrador.risky && borrador.risky < borrador.critical)) {
      // Los signos "<" no se leen en un mensaje de error: se enumeran los tres
      // nombres en el orden que tienen que llevar.
      setError(
        "Los tres números tienen que ir de menor a mayor: sospechoso, riesgoso, crítico.",
      );
      return;
    }
    setGuardando(true);
    setError(null);
    try {
      const resultado = await api.updateThresholds(borrador);
      setUmbrales(resultado);
      const coincide = perfilQueCoincide(resultado);
      // Si los valores dejaron de coincidir con un perfil, el perfil pasa a ser
      // "personalizado". Decir que sigue siendo el equilibrado con otros numeros
      // seria que la pantalla mienta sobre su propia configuracion.
      if (perfil && coincide !== perfil.sensitivity) {
        setPerfil(await api.actualizarEmpresa({ sensitivity: coincide }));
      }
      setMensaje(
        `Guardado. Revisamos ${cifra(resultado.rescored ?? 0)} correos con la configuración nueva.`,
      );
      await cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setGuardando(false);
    }
  };

  if (!umbrales) {
    return error ? (
      <Contenido>
        <Aviso texto={error} tono="error" />
      </Contenido>
    ) : (
      <Cargando />
    );
  }

  const perfilActual = perfilQueCoincide(umbrales);
  const hayCambios =
    borrador.suspicious !== umbrales.suspicious ||
    borrador.risky !== umbrales.risky ||
    borrador.critical !== umbrales.critical;

  return (
    <>
      <Encabezado
        titulo="Ajustes"
        descripcion={
          perfil ? `${perfil.name} · plan ${perfil.plan}` : (tenant?.name ?? undefined)
        }
        acciones={
          <Etiqueta tono={perfilActual === "personalizado" ? "neutro" : "acento"}>
            avisos: {perfilActual}
          </Etiqueta>
        }
      />

      <Contenido className="space-y-6">
        {mensaje && (
          <Aviso
            texto={mensaje}
            tono="exito"
            accion={
              <Boton tamano="chico" variante="sutil" onClick={() => setMensaje(null)}>
                Cerrar
              </Boton>
            }
          />
        )}
        {error && <Aviso texto={error} tono="error" />}

        <Tarjeta
          titulo="Cuánto avisar"
          // Misma bajada, palabra por palabra, que el paso 5 del alta: quien
          // vuelve meses despues reconoce la pantalla por el texto. Se saca
          // "toda deteccion tiene un compromiso", que enuncia la tesis, y queda
          // el planteo, que es lo que la prueba con usuarios elogio textualmente.
          descripcion="Avisar de más molesta; avisar de menos deja pasar un fraude. Elegí de qué lado preferís equivocarte."
        >
          <Opciones
            columnas={3}
            valor={perfilActual === "personalizado" ? "equilibrado" : perfilActual}
            onChange={aplicarPerfil}
            opciones={[
              {
                valor: "conservador",
                titulo: "Conservador",
                descripcion:
                  "Avisa sólo cuando está muy seguro. Casi no te interrumpe, pero algo se le puede escapar.",
                detalle: "45 / 70 / 88",
              },
              {
                valor: "equilibrado",
                titulo: "Equilibrado",
                descripcion:
                  "El punto que mejor funcionó en nuestras pruebas. Es el recomendado para empezar.",
                detalle: "35 / 60 / 80",
              },
              {
                valor: "estricto",
                titulo: "Estricto",
                descripcion:
                  "Ante la duda, te avisa. Conviene si manejás pagos grandes o si ya te pasó algo.",
                detalle: "25 / 48 / 70",
              },
            ]}
          />
          {perfilActual === "personalizado" && (
            <p className="mt-4 text-[12.5px] text-tinta-tenue">
              Los valores actuales ({umbrales.suspicious} / {umbrales.risky} /{" "}
              {umbrales.critical}) no coinciden con ninguna de las tres opciones. Si elegís
              una, los reemplaza.
            </p>
          )}
        </Tarjeta>

        <Tarjeta
          titulo="Ajuste fino"
          // "Umbral" se conserva dentro de la tarjeta, donde el texto lo
          // explica, pero sale del titulo: ahi es una barrera de entrada para
          // quien no sabe si la tarjeta le habla a el. La descripcion define el
          // umbral -"los cortes entre un nivel y el siguiente"- sin nombrarlo.
          descripcion="Lo mismo de arriba, con más precisión. Cada correo recibe un puntaje de 0 a 100 y estos tres números son los cortes entre niveles."
          pie="Al guardar revisamos toda la bandeja de nuevo. Bajarlos marca más correos, incluidos algunos que estaban bien; subirlos, al revés."
        >
          <div className="space-y-6">
            <EscalaDeRiesgo umbrales={borrador} />

            <div className="space-y-5 border-t border-borde-suave pt-5">
              {(
                [
                  ["suspicious", "sospechoso"],
                  ["risky", "riesgoso"],
                  ["critical", "critico"],
                ] as const
              ).map(([clave, nivel]) => {
                const estilo = NIVELES[nivel];
                return (
                  <div key={clave}>
                    <div className="flex items-baseline justify-between gap-3">
                      <label
                        htmlFor={clave}
                        className="flex items-baseline gap-2 text-[14px] font-medium"
                      >
                        <span
                          className={`relative top-[1px] h-2 w-2 rounded-full ${estilo.punto}`}
                          aria-hidden
                        />
                        {estilo.etiqueta}
                        <span className="font-normal text-[12px] text-tinta-tenue">
                          desde
                        </span>
                      </label>
                      <span className={`cifra text-[16px] ${estilo.texto}`}>
                        {borrador[clave]}
                      </span>
                    </div>
                    <input
                      id={clave}
                      type="range"
                      min={0}
                      max={100}
                      step={1}
                      value={borrador[clave]}
                      onChange={(event) =>
                        setBorrador({ ...borrador, [clave]: Number(event.target.value) })
                      }
                      className="mt-2.5 w-full"
                      /* Las dos variables que el deslizador necesita y que
                         solo se saben aca: el color del nivel y cuanto va
                         lleno. El CSS las lee en `globals.css`; sin ellas cae
                         al verde del acento, que es lo correcto para un
                         deslizador que no sea de la escala. */
                      style={
                        {
                          "--color-nivel": `var(--color-${nivel})`,
                          "--relleno": `${borrador[clave]}%`,
                        } as CSSProperties
                      }
                    />
                    <p className="mt-1 text-[12px] text-tinta-tenue">{estilo.consigna}</p>
                  </div>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-borde-suave pt-5">
              <Boton
                variante="primario"
                onClick={guardarUmbrales}
                disabled={guardando || !hayCambios}
                icono="guardar"
              >
                {guardando ? "Guardando..." : "Guardar y revisar de nuevo"}
              </Boton>
              <Boton
                variante="sutil"
                disabled={!hayCambios}
                onClick={() =>
                  setBorrador({
                    suspicious: umbrales.suspicious,
                    risky: umbrales.risky,
                    critical: umbrales.critical,
                  })
                }
              >
                Descartar
              </Boton>
              {hayCambios && (
                <span className="text-[12.5px] text-tinta-tenue">
                  Sin guardar: {borrador.suspicious} / {borrador.risky} /{" "}
                  {borrador.critical}
                </span>
              )}
            </div>
          </div>
        </Tarjeta>

        {/* La tarjeta entera baja a un desplegable. Es de solo lectura -no hay
            nada que tocar aca y el propio texto explica por que- y el publico
            que la puede leer es el tecnico del MSP, no la administrativa que
            entra a apretar "Actualizar ahora". No se pierde nada: queda a un
            clic, con sus barras y su texto completos. */}
        <details className="group">
          <summary className="cursor-pointer text-[13px] text-tinta-tenue transition-colors hover:text-tinta-suave rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
            Para el técnico · cómo se calcula el puntaje
          </summary>
          <div className="mt-3">
        {/* Celeste Pampa: son los pesos de fusion, el dato neutro por
            excelencia. No se editan, no son un estado y no hay nada que hacer
            con ellos; las barras ya estaban en Pampa y ahora la superficie dice
            lo mismo que las barras. Ademas separa este bloque de las dos
            tarjetas de umbrales, que si se operan y llevan la escala de
            riesgo. */}
        <Tarjeta
          tono="pampa"
          titulo="Cuánto pesa cada señal"
          pie="Cada capa pesa según la confianza que declara: una sin datos no vota, en lugar de aportar un cero al promedio."
        >
          <div className="space-y-3">
            {Object.entries(umbrales.weights).map(([clave, peso]) => (
              <div key={clave}>
                <div className="flex items-baseline justify-between gap-3 text-[14px]">
                  <span>{nombreDeCapa(clave)}</span>
                  <span className="cifra text-[13px] text-tinta-suave">
                    {peso.toFixed(2)}
                  </span>
                </div>
                {/* Celeste Pampa y no el verde de accion: un peso de fusion es un
                    dato neutro, no un estado ni algo sobre lo que se pueda
                    actuar -estas barras son de solo lectura-. */}
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-velo">
                  <div
                    className="h-full rounded-full bg-pampa"
                    style={{ width: `${peso * 100 * 3}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          <p className="mt-4 text-[12.5px] leading-relaxed text-tinta-tenue">
            Se configuran por variable de entorno (<span className="dato">AP_WEIGHT_*</span>
            ). No se editan desde acá a propósito: cambiarlos invalida la calibración de
            los umbrales.
          </p>
        </Tarjeta>
          </div>
        </details>

        <Tarjeta titulo="De dónde llega el correo">
          {avisoDeOAuth && (
            <div className="mb-3">
              <Aviso tono={avisoDeOAuth.tono} texto={avisoDeOAuth.texto} />
            </div>
          )}
          <div className="space-y-3">
            {conectores.map((conector) => (
              <div
                key={conector.provider}
                className="flex flex-wrap items-center justify-between gap-3 rounded-campo bg-panel-alto px-4 py-3"
              >
                <div className="min-w-0">
                  <p className="text-[14px] font-medium">
                    {/* "Correos de ejemplo", como en el paso 4 del alta, que
                        es donde se los elige. Decia "Buzon de ejemplo": otro
                        nombre para lo mismo y, encima, sin el acento. */}
                    {conector.provider === "synthetic"
                      ? "Correos de ejemplo"
                      : conector.provider === "outlook"
                        ? "Outlook / Microsoft 365"
                        : "Gmail"}
                  </p>
                  <p className="mt-0.5 text-[12.5px] text-tinta-tenue">
                    {conector.account ? (
                      <span className="dato">{conector.account}</span>
                    ) : (
                      "sin casilla"
                    )}
                    {conector.last_sync_at &&
                      ` · última actualización ${fechaCorta(conector.last_sync_at)}`}
                    {conector.messages_ingested > 0 &&
                      ` · ${cifra(conector.messages_ingested)} correos`}
                  </p>
                  {conector.last_error && (
                    <p className="mt-1 text-[12.5px] text-critico-texto">
                      {conector.last_error}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {/* La escritura de etiquetas modifica la casilla real del
                      usuario, asi que su estado se muestra siempre. */}
                  {esProveedorDeCorreo(conector.provider) && (
                    /* Celeste Pampa y no ambar. Que el conector escriba
                       etiquetas es un permiso declarado de la conexion, un
                       atributo que clasifica sin opinar, y no un nivel de
                       riesgo: en ambar quedaba pintado como una advertencia
                       permanente al lado de la pastilla de estado de la misma
                       fila, que usa el ambar para el error de verdad. Dos
                       ambares seguidos en una fila dejan de significar. */
                    <Etiqueta tono={conector.writes_labels ? "dato" : "exito"}>
                      {conector.writes_labels ? "lectura y escritura" : "sólo lectura"}
                    </Etiqueta>
                  )}
                  {/* Un conector detenido o a la espera es un estado
                      administrativo, no una advertencia: va en Celeste Pampa.
                      El ambar queda para el error de verdad, que es el unico
                      estado de esta fila que pide que alguien haga algo. */}
                  <Etiqueta
                    tono={
                      conector.status === "conectado" || conector.status === "activo"
                        ? "exito"
                        : conector.status === "error"
                          ? "alerta"
                          : "dato"
                    }
                  >
                    {ESTADO_LEGIBLE[conector.status] ?? conector.status}
                  </Etiqueta>
                  {esProveedorDeCorreo(conector.provider) && (
                    <AccionesDeConector
                      proveedor={conector.provider}
                      conector={conector}
                      ocupado={ocupadoConector}
                      onConectar={(casilla) => conectar(conector.provider as ProveedorDeCorreo, casilla)}
                      onSincronizar={() => sincronizar(conector.provider as ProveedorDeCorreo)}
                      onDesconectar={() => desconectar(conector.provider as ProveedorDeCorreo)}
                    />
                  )}
                </div>
              </div>
            ))}
          </div>
          {/* Arriba queda lo unico que necesita quien vuelve a esta pantalla a
              apretar un boton, mas el puntero a donde se borran correos, que
              antes estaba enterrado al final de un parrafo de noventa y cinco
              palabras con dos variables de entorno adentro. El parrafo original
              no se tira: baja entero al desplegable de abajo. */}
          <p className="mt-4 text-[12.5px] leading-relaxed text-tinta-tenue">
            Tero pide sólo permiso de lectura: puede leer tu correo, no modificarlo. Para
            borrar correos viejos, mirá la política de conservación en Empresa.
          </p>
          <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-tenue">
            Outlook sirve tanto para cuentas de trabajo de Microsoft 365 como para cuentas
            personales de Outlook.
          </p>
          <details className="mt-3">
            <summary className="cursor-pointer text-[12.5px] text-tinta-tenue transition-colors hover:text-tinta-suave rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
              Para el técnico
            </summary>
            <div className="space-y-2">
              <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-tenue">
                Conectar Gmail abre la pantalla de consentimiento de Google y vuelve acá.
                Por defecto pide sólo permiso de lectura; escribir etiquetas sobre la
                casilla real exige poner{" "}
                <span className="dato">AP_GMAIL_ENABLE_LABELS</span> en true y volver a
                autorizar. Desconectar revoca el permiso y borra el token, pero{" "}
                <strong>conserva</strong> los correos ya ingeridos.
              </p>
              <p className="text-[12.5px] leading-relaxed text-tinta-tenue">
                Conectar Outlook pide los permisos delegados{" "}
                <span className="dato">Mail.Read</span>, <span className="dato">User.Read</span>{" "}
                y <span className="dato">offline_access</span>, ninguno de escritura, y exige una
                aplicación registrada en Microsoft Entra ID (
                <span className="dato">AP_MS_CLIENT_ID</span> y{" "}
                <span className="dato">AP_MS_CLIENT_SECRET</span>). Gmail y Outlook comparten el
                candado de sincronización: nunca corren dos a la vez en la misma empresa.
              </p>
              <p className="text-[12.5px] leading-relaxed text-tinta-tenue">
                <span className="dato">make gmail-auth</span> corre el mismo flujo desde la
                terminal, sin navegador, y guarda el token en el mismo lugar.
              </p>
            </div>
          </details>
        </Tarjeta>

        {/* La unica tarjeta de la pantalla que no configura el motor sino que
            entrega algo para llevarse afuera. Va sobre Arena: se distingue de
            las demas sin un borde fuerte ni un color que signifique riesgo. El
            tono reemplaza al fondo escrito a mano: la superficie sale del
            sistema y no de esta pantalla, que es lo que hace que Arena quiera
            decir lo mismo en todas. */}
        <Tarjeta
          tono="arena"
          titulo="Extensión de Chrome"
          descripcion="Analiza el correo que tenés abierto en Gmail o en Outlook, mientras lo leés. Necesita una clave que se genera acá."
          pie="La clave vale 90 días. Si se filtra, cambiá la contraseña de tu cuenta: corta todos los accesos, incluido el de la extensión."
        >
          {tokenDeExtension === null ? (
            <>
              {/* Instalar una extension descomprimida desde chrome://extensions
                  es tarea de tecnico, no de la administrativa que entra a
                  generar la clave. El instructivo no se tira: queda a un clic,
                  en la misma tarjeta y con el mismo texto. */}
              <details>
                <summary className="cursor-pointer text-[13.5px] text-tinta-suave transition-colors hover:text-tinta rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
                  Cómo se instala
                </summary>
                <p className="mt-2 text-[13.5px] leading-relaxed text-tinta-suave">
                  Está en la carpeta <span className="dato">extension/</span> del
                  repositorio y se instala descomprimida desde{" "}
                  <span className="dato">chrome://extensions</span>, con el modo de
                  desarrollador activado. Después la clave se pega en sus opciones.
                </p>
              </details>
              <div className="mt-4">
                {/* Sin icono, a proposito. Se probo una llave y a 15 px es
                    un circulito con una cola: en pantalla se confunde con la
                    lupa de «Evaluar», y dos dibujos parecidos que significan
                    cosas distintas son peor que ningun dibujo. El texto dice
                    exactamente lo que sale de apretar. */}
                <Boton
                  variante="primario"
                  disabled={generandoToken}
                  onClick={generarTokenDeExtension}
                >
                  {generandoToken ? "Generando..." : "Generar la clave"}
                </Boton>
              </div>
            </>
          ) : (
            <div className="space-y-3">
              {/* "Clave" en toda la tarjeta y una sola vez: en la extension el
                  mismo objeto se llamaba "Token de acceso" y aca "campo de
                  credencial", dos nombres para la misma cosa. Se deja de decir
                  donde pegarla -el campo es el unico de esa pantalla- y se dice
                  lo que si es una advertencia: la anterior sigue viva. */}
              <SecretoDeUnaVez
                etiqueta="Clave de la extensión"
                valor={tokenDeExtension.token}
                nota={
                  <>
                    <strong className="font-semibold">
                      Copiala ahora: se muestra una sola vez.
                    </strong>{" "}
                    {/* Sale "no la guardamos": el "se muestra una sola vez" de
                        arriba ya lo dice para quien lee. */}
                    Si se pierde, generás otra. Vence el{" "}
                    {fechaCorta(tokenDeExtension.vence)}.
                  </>
                }
              />
              <p className="text-[12.5px] leading-relaxed text-tinta-tenue">
                Pegala en las opciones de la extensión. Si generás otra, la anterior sigue
                funcionando.
              </p>
              <Boton
                tamano="chico"
                variante="sutil"
                onClick={() => setTokenDeExtension(null)}
              >
                Listo, la guardé
              </Boton>
            </div>
          )}
        </Tarjeta>

        {/* Lo que alguien marco como legitimo, y como darlo de baja.
            Marcar un remitente como legitimo apaga senales: la empresa tiene
            que poder ver cuales siguen activas. Sin esta tarjeta, la baja
            existia en la API y no la podia usar nadie, que es como se acumula
            una lista blanca que no mira nadie. */}
        {legitimos.length > 0 && (
          <Tarjeta
            titulo="Remitentes marcados como legítimos"
            descripcion="Cuando alguien marca un correo como legítimo, Tero deja de avisar por los correos nuevos de ese remitente. Esto es lo que está marcado hoy."
            pie="Se dan de baja solas al año. Al darlas de baja a mano, volvemos a revisar los correos de ese remitente."
          >
            <div className="divide-y divide-borde-suave">
              {legitimos.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                >
                  <div className="min-w-0">
                    <p className="dato truncate text-[13.5px] text-tinta">
                      {item.sender_email}
                    </p>
                    <p className="mt-1 text-[12px] text-tinta-tenue">
                      {/* El alcance es lo que mas importa de la fila: dice si
                          esto afecta a una persona o a toda la empresa. */}
                      {item.scope === "empresa"
                        ? "Para toda la empresa"
                        : `Sólo para ${item.mailbox}`}
                      {" · lo marcó "}
                      {item.actor}
                      {item.expires_at && ` · vence el ${fechaCorta(item.expires_at)}`}
                    </p>
                  </div>
                  <Boton
                    tamano="chico"
                    onClick={() => darDeBaja(item)}
                    disabled={dandoDeBaja === item.id}
                  >
                    {dandoDeBaja === item.id ? "Dando de baja..." : "Dar de baja"}
                  </Boton>
                </div>
              ))}
            </div>
          </Tarjeta>
        )}

        {auditoria.length > 0 && (
          <Tarjeta
            titulo="Registro de actividad"
            descripcion="Cada cambio de configuración y cada respuesta a una alerta, con quién y cuándo."
          >
            {/* Los encabezados dejan de llamarse como los campos del modelo
                (actor, action, target): las celdas siguen mostrando el
                identificador literal que registro el sistema, pero la columna
                tiene que decir que se lee abajo. */}
            <Tabla columnas={["Fecha", "Quién", "Qué hizo", "Sobre qué"]}>
              {auditoria.map((entrada, indice) => (
                <tr key={`${entrada.at}-${indice}`}>
                  <td className="cifra py-3 pr-4 text-[12.5px] text-tinta-tenue">
                    {fechaCorta(entrada.at)}
                  </td>
                  <td className="py-3 pr-4 text-[13.5px]">{entrada.actor}</td>
                  {/* La accion y el objeto son identificadores que el sistema
                      registro, no una lectura suya: van en el registro literal. */}
                  <td className="dato py-3 pr-4">{entrada.action}</td>
                  <td className="dato max-w-xs truncate py-3 text-tinta-tenue">
                    {entrada.target}
                  </td>
                </tr>
              ))}
            </Tabla>
          </Tarjeta>
        )}
      </Contenido>
    </>
  );
}
