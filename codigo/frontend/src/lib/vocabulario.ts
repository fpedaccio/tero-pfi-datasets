// Como se dicen en pantalla los valores que viajan a la API.
//
// Es el equivalente de NOMBRES_DE_CAPA en lib/riesgo.ts, para los dos catalogos
// que no son de riesgo pero igual se muestran en mas de una pantalla: el area
// de una casilla y el tipo de contraparte. Vivian copiados en Equipo, en
// Contexto y en el alta guiada, y las copias ya habian empezado a separarse:
// el alta dibujaba el valor crudo -"administracion", "organismo"- donde Equipo
// y Contexto dibujaban la etiqueta con acentos, y el tipo "servicio" se
// llamaba distinto en cada una. En un producto antiphishing la diferencia no
// es cosmetica: a los empleados se les ensenia que las palabras mal escritas
// son senial de fraude.
//
// **El valor no se toca nunca.** Es lo que esta guardado y lo que viaja en el
// cuerpo de la peticion; lo unico que vive aca es la etiqueta que se dibuja.

import type { TipoDeContraparte } from "./types";

/** El area de una casilla.
 *
 * Se llama "area" y no "rol" a proposito: en la pantalla Cuentas "rol" es el
 * nivel de permisos de una persona, y eran dos cosas distintas con la misma
 * palabra en dos pantallas vecinas. */
export const AREAS: { valor: string; etiqueta: string }[] = [
  { valor: "direccion", etiqueta: "Dirección" },
  { valor: "administracion", etiqueta: "Administración" },
  { valor: "compras", etiqueta: "Compras" },
  { valor: "ventas", etiqueta: "Ventas" },
  { valor: "contable", etiqueta: "Contable" },
  { valor: "tecnica", etiqueta: "Técnica" },
  { valor: "empleado", etiqueta: "Empleado" },
];

/** Etiqueta visible de un area; si llega una desconocida, se muestra tal cual. */
export function etiquetaDeArea(valor: string): string {
  return AREAS.find((area) => area.valor === valor)?.etiqueta ?? valor;
}

/** Que es una contraparte, dicho en pantalla.
 *
 * `ejemplo` existe porque "Servicio" a secas no se distingue de "Proveedor"
 * cuando hay que elegir: en un selector conviene la forma larga y en una
 * pastilla de tabla no entra. Antes eso se resolvia escribiendo dos listas
 * distintas, una por pantalla; ahora la lista es una y lo que cambia es con
 * cual de las dos funciones se la pide. */
export const TIPOS_DE_CONTRAPARTE: {
  valor: TipoDeContraparte;
  etiqueta: string;
  ejemplo?: string;
}[] = [
  { valor: "proveedor", etiqueta: "Proveedor" },
  { valor: "cliente", etiqueta: "Cliente" },
  { valor: "banco", etiqueta: "Banco" },
  { valor: "organismo", etiqueta: "Organismo público" },
  { valor: "logistica", etiqueta: "Logística" },
  { valor: "servicio", etiqueta: "Servicio", ejemplo: "luz, internet, seguros" },
];

/** Las opciones de un selector: la forma larga, para poder elegir. */
export const OPCIONES_DE_TIPO: { valor: TipoDeContraparte; etiqueta: string }[] =
  TIPOS_DE_CONTRAPARTE.map((tipo) => ({
    valor: tipo.valor,
    etiqueta: tipo.ejemplo ? `${tipo.etiqueta} (${tipo.ejemplo})` : tipo.etiqueta,
  }));

/** La forma corta, para una pastilla de tabla o de lista. */
export function etiquetaDeTipo(valor: string): string {
  return TIPOS_DE_CONTRAPARTE.find((tipo) => tipo.valor === valor)?.etiqueta ?? valor;
}
