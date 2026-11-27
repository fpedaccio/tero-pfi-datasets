"use client";

// Puerta por rol de una pantalla completa.
//
// La barra lateral ya esconde lo que el rol no puede usar, pero esconder un
// enlace no protege nada: la direccion se puede escribir a mano, y de hecho es
// lo que pasa cuando alguien comparte un link del panel por chat. Entonces cada
// pantalla de configuracion declara su rol minimo y, si no alcanza, explica por
// que no se ve en lugar de mostrar el error crudo de la API.
//
// La autorizacion real esta en el servidor: esto es cortesia con el usuario,
// para que sepa que le falta permiso y a quien pedirselo.

import { useSesion } from "./SesionProvider";
import { Cargando, Contenido, Encabezado, Vacio } from "./ui";
import type { RolDeCuenta } from "@/lib/types";

const NOMBRE_DE_ROL: Record<RolDeCuenta, string> = {
  lector: "lector",
  analista: "analista",
  administrador: "administrador",
  propietario: "propietario",
};

export function SoloRol({
  minimo,
  titulo,
  children,
}: {
  minimo: RolDeCuenta;
  /** Titulo de la pantalla, para que la negativa no aparezca en el vacio. */
  titulo: string;
  children: React.ReactNode;
}) {
  const { puede, rol, loading } = useSesion();

  if (loading) return <Cargando />;
  if (puede(minimo)) return <>{children}</>;

  return (
    <>
      <Encabezado titulo={titulo} />
      <Contenido>
        <Vacio
          titulo="Esta pantalla necesita otro rol"
          descripcion={
            rol
              ? // "Seccion" iba sin acento en las dos ramas. Es el unico texto
                // visible del archivo y se lee en cinco pantallas distintas.
                `Tu cuenta tiene rol ${NOMBRE_DE_ROL[rol]} y esta sección la administra un ${NOMBRE_DE_ROL[minimo]} o superior. Si necesitás entrar, pedile el cambio de rol a quien administra la empresa.`
              : `Esta sección la administra un ${NOMBRE_DE_ROL[minimo]} o superior.`
          }
        />
      </Contenido>
    </>
  );
}
