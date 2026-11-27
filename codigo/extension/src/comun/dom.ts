// Utilidades de lectura del DOM compartidas por los parsers de Gmail y de
// Outlook en la Web. Puras y sin chrome.*: se testean con jsdom.

/** Reconoce una direccion de correo, **incluidas las que no son ASCII**.
 *
 * Esta es la linea que apagaba a Tero justo en el ataque que Tero existe para
 * detectar. La version anterior era `[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+...`:
 * solo letras latinas. Un dominio homografico -«andina.com.ar» escrito con
 * una «а» cirilica, que es el caso que la demo usa- no coincidia, el parser
 * devolvia null, y `content.ts` omitia la tarjeta **sin avisar**. El correo
 * mas peligroso de la bandeja era el unico que se abria sin banner, y en la
 * prueba de usabilidad una participante lo vivio asi: cerro y volvio a abrir
 * el correo dos veces creyendo que no cargaba.
 *
 * Ahora las clases son Unicode (`\p{L}` y `\p{N}` con la bandera `u`), asi
 * que entra cualquier alfabeto. Eso es lo correcto por dos razones: los
 * dominios internacionalizados existen y son legitimos, y -sobre todo- un
 * homografo tiene que **llegar al motor** para que el motor lo marque. El
 * parser no decide si un dominio es sospechoso; su trabajo es leerlo.
 *
 * El limite de 24 caracteres en el TLD es el del estandar y evita que la
 * expresion se coma media linea si el texto que recibe no es una direccion.
 *
 * Vive aca y no en un parser porque la comparten Gmail y Outlook: quien arme
 * otra expresion con su `source` tiene que pasarle tambien la bandera `u`. */
export const REGEX_DE_CORREO = /[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+\.[\p{L}]{2,24}/u;

export function esElemento(nodo: unknown): nodo is Element {
  return !!nodo && typeof (nodo as Element).querySelector === "function";
}

/** Texto visible de un nodo. jsdom no implementa innerText: se cae a textContent. */
export function textoVisible(nodo: Element): string {
  const conInnerText = nodo as HTMLElement;
  const texto =
    typeof conInnerText.innerText === "string" ? conInnerText.innerText : nodo.textContent;
  return (texto ?? "").trim();
}

/** Huella determinista de 32 bits (FNV-1a) en hexadecimal.
 *
 * Determinista es el requisito, no criptografica: la misma fila tiene que dar la
 * misma clave al volver a la bandeja, o el cache de sesion no sirve para nada.
 * Por eso nada de contadores ni de Math.random. Una colision entre las ~50 filas
 * de una pantalla es improbable, y su peor consecuencia es una marca preliminar
 * equivocada que el analisis completo corrige al abrir el correo. */
export function huella(texto: string): string {
  let acumulado = 0x811c9dc5;
  for (let i = 0; i < texto.length; i += 1) {
    acumulado ^= texto.charCodeAt(i);
    acumulado = Math.imul(acumulado, 0x01000193);
  }
  return (acumulado >>> 0).toString(16).padStart(8, "0");
}

/** Primera direccion de correo que aparezca en una lista de candidatos. */
export function primeraDireccion(candidatos: Array<string | null | undefined>): string | null {
  for (const candidato of candidatos) {
    if (!candidato) continue;
    const coincidencia = candidato.match(REGEX_DE_CORREO);
    if (coincidencia) return coincidencia[0];
  }
  return null;
}
