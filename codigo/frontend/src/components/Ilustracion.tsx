// Ilustracion de marca.
//
// Son los render 3D de la coleccion Thiings, los mismos que usa la presentacion
// del PFI. Entran al producto **solo donde no hay datos**: los seis pasos del
// alta guiada y los estados vacios. La razon es la misma por la que funcionan
// en una lamina y no en una tabla: necesitan aire. En la bandeja, el panel o el
// detalle de un correo ya compiten cinco cosas por la atencion, y un dibujo de
// 90 px le robaria protagonismo justamente al color de la escala de riesgo, que
// es el unico elemento de la pantalla que tiene que mirarse si o si.
//
// Sobre el candado de "Datos personales": el manual dice que Tero no usa
// candados ni escudos, y es cierto **como identidad** -ahi esta el tero, y
// alcanza-. Ilustrar un paso que literalmente trata de la Ley 25.326 es otra
// cosa, y la propia presentacion usa ese candado para la lamina de aislamiento.
//
// Los archivos estan recortados al contenido, centrados y reducidos a 256 px
// WebP: los originales son PNG de 1024 px y pesaban 11 MB entre los ocho, para
// dibujos que nunca se ven a mas de 96 px.
//
// Licencia: la gratuita de Thiings es de uso **no comercial y con atribucion**.
// Ver public/ilustraciones/CREDITOS.md.

/** Las ocho ilustraciones disponibles, por lo que significan. */
export type NombreDeIlustracion =
  | "empresa"
  | "equipo"
  | "contrapartes"
  | "conector"
  | "sensibilidad"
  | "datos-personales"
  | "cuentas"
  | "sin-resultados";

export function Ilustracion({
  nombre,
  tamano = "normal",
  className = "",
}: {
  nombre: NombreDeIlustracion;
  tamano?: "chica" | "normal" | "grande";
  className?: string;
}) {
  const lado = { chica: 56, normal: 76, grande: 96 }[tamano];
  return (
    <img
      src={`/ilustraciones/${nombre}.webp`}
      width={lado}
      height={lado}
      // Decorativa a proposito: el titulo y la descripcion que van al lado ya
      // dicen todo lo que la pantalla tiene que comunicar. Un alt que repita
      // "un candado" solo le agrega ruido a quien usa lector de pantalla.
      alt=""
      aria-hidden
      draggable={false}
      className={`select-none ${className}`}
      style={{ width: lado, height: lado }}
    />
  );
}
