"use client";

// Contexto de la sesion: quien entro, a que empresa y con que rol.
//
// Reemplaza al viejo TenantProvider, que guardaba la empresa elegida en el
// navegador porque el prototipo no tenia autenticacion. Ahora la empresa no se
// elige: sale del token de la sesion, y el cliente no tiene forma de pedir los
// datos de otra.
//
// El **conmutador de empresas** sobrevive, pero solo en modo demo. Es el control
// con el que se muestra en vivo el aislamiento logico de la Seccion 3.4, y la
// API lo habilita nada mas con `AP_DEMO_MODE`: fuera de ese modo, la lista de
// clientes de la plataforma no es algo que nadie tenga por que ver, y el
// endpoint que la sirve responde 404. Por eso el conmutador se dibuja
// unicamente si `esDemo`, que se lee de GET /api/health.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  ApiError,
  api,
  borrarSesion,
  empresaDemoGuardada,
  guardarEmpresaDemo,
  guardarSesion,
  sesionGuardada,
} from "@/lib/api";
import type {
  LoginOut,
  NivelDeVisibilidad,
  RolDeCuenta,
  Sesion,
  Tenant,
  TenantResumen,
  Usuario,
} from "@/lib/types";

/**
 * Jerarquia de los roles, la misma que aplica la API.
 *
 * Se repite en el cliente para poder esconder lo que no se va a poder usar, no
 * para autorizar: quien quiera puede editarla en el navegador y no gana nada,
 * porque cada endpoint la vuelve a verificar. Ocultar un boton es cortesia;
 * negar el acceso es del servidor.
 */
export const JERARQUIA_DE_ROLES: Record<RolDeCuenta, number> = {
  lector: 0,
  analista: 1,
  administrador: 2,
  propietario: 3,
};

interface SesionContextValue {
  sesion: Sesion | null;
  usuario: Usuario | null;
  tenant: TenantResumen | null;
  tenantId: string | null;
  rol: RolDeCuenta | null;
  visibilidad: NivelDeVisibilidad;
  /** Casilla propia del usuario, si tiene una: sobre sus correos ve todo. */
  casillaVinculada: string | null;
  /** Hay sesion cargada, real o la implicita del modo demo. */
  autenticado: boolean;
  /** La API corre con AP_DEMO_MODE: se muestra el conmutador de empresas. */
  esDemo: boolean;
  /** `true` si el rol de la sesion alcanza el minimo pedido. */
  puede: (minimo: RolDeCuenta) => boolean;
  /** Guarda el resultado de un login (o de un alta) y carga la sesion. */
  entrar: (resultado: LoginOut) => Promise<void>;
  salir: () => Promise<void>;
  /** Vuelve a leer salud y sesion. Con `seleccionar`, cambia de empresa en la demo. */
  recargar: (seleccionar?: string) => Promise<void>;
  /** Empresas del conmutador. Vacio salvo en modo demo. */
  empresas: Tenant[];
  setTenantId: (id: string) => void;
  loading: boolean;
  error: string | null;
  /** La API respondio bien, esta en modo demo y no hay ninguna empresa cargada. */
  sinEmpresas: boolean;
  backend: string;
}

const SesionContext = createContext<SesionContextValue | null>(null);

export function SesionProvider({ children }: { children: React.ReactNode }) {
  const [sesion, setSesion] = useState<Sesion | null>(null);
  const [empresas, setEmpresas] = useState<Tenant[]>([]);
  const [esDemo, setEsDemo] = useState(false);
  const [backend, setBackend] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cargado, setCargado] = useState(false);

  const cargar = useCallback(async (seleccionar?: string) => {
    setLoading(true);
    try {
      const salud = await api.health();
      setBackend(salud.semantic_backend);
      setEsDemo(salud.demo_mode);

      let hayEmpresas = true;
      if (salud.demo_mode) {
        const lista = await api.tenants().catch(() => [] as Tenant[]);
        setEmpresas(lista);
        hayEmpresas = lista.length > 0;

        // Sin sesion real, la empresa del conmutador se pide por header. Se
        // respeta la eleccion previa solo si esa empresa sigue existiendo: si se
        // volvio a sembrar con otros clientes, un id guardado dejaria la
        // interfaz pidiendo datos de una empresa que ya no esta.
        if (sesionGuardada() === null) {
          const guardado = seleccionar ?? empresaDemoGuardada();
          const valido =
            guardado && lista.some((t) => t.id === guardado) ? guardado : lista[0]?.id;
          if (valido) guardarEmpresaDemo(valido);
        }
      } else {
        setEmpresas([]);
      }

      if (!hayEmpresas && sesionGuardada() === null) {
        // Nada que pedir todavia: la pantalla de bienvenida invita al alta.
        setSesion(null);
        setError(null);
        return;
      }

      setSesion(await api.sesion());
      setError(null);
    } catch (excepcion) {
      if (excepcion instanceof ApiError && excepcion.status === 401) {
        // Falta iniciar sesion. No es un error que haya que mostrar: la
        // redireccion al login ya salio del cliente de la API.
        setSesion(null);
        setError(null);
      } else {
        setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
      }
    } finally {
      setLoading(false);
      setCargado(true);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const entrar = useCallback(
    async (resultado: LoginOut) => {
      if (!resultado.token) return;
      guardarSesion({
        token: resultado.token,
        email: resultado.usuario?.email ?? "",
        tenant_id: resultado.tenant?.id ?? "",
      });
      await cargar();
    },
    [cargar],
  );

  const salir = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // Si el token ya estaba vencido o revocado, la sesion local se tira igual:
      // el objetivo de cerrar sesion es dejar de estar adentro, no que el
      // servidor confirme algo que ya es cierto.
    }
    borrarSesion();
    setSesion(null);
    if (typeof window !== "undefined") window.location.assign("/login");
  }, []);

  const setTenantId = useCallback(
    (id: string) => {
      guardarEmpresaDemo(id);
      cargar(id);
    },
    [cargar],
  );

  const rol = sesion?.rol ?? null;

  const value = useMemo<SesionContextValue>(
    () => ({
      sesion,
      usuario: sesion?.usuario ?? null,
      tenant: sesion?.tenant ?? null,
      tenantId: sesion?.tenant.id ?? null,
      rol,
      visibilidad: sesion?.visibilidad ?? "intermedio",
      casillaVinculada: sesion?.casilla_vinculada ?? null,
      autenticado: sesion !== null,
      esDemo,
      puede: (minimo: RolDeCuenta) =>
        rol !== null && JERARQUIA_DE_ROLES[rol] >= JERARQUIA_DE_ROLES[minimo],
      entrar,
      salir,
      recargar: cargar,
      empresas,
      setTenantId,
      loading,
      error,
      sinEmpresas: cargado && error === null && esDemo && empresas.length === 0,
      backend,
    }),
    [
      sesion,
      rol,
      esDemo,
      entrar,
      salir,
      cargar,
      empresas,
      setTenantId,
      loading,
      error,
      cargado,
      backend,
    ],
  );

  return <SesionContext.Provider value={value}>{children}</SesionContext.Provider>;
}

export function useSesion(): SesionContextValue {
  const context = useContext(SesionContext);
  if (context === null) {
    throw new Error("useSesion debe usarse dentro de SesionProvider");
  }
  return context;
}
