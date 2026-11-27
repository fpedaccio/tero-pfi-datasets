// Texto unico de privacidad.
//
// Vive en un solo lugar porque se muestra dos veces -en el banner de
// consentimiento del primer uso y en la pagina de opciones- y las dos copias
// tienen que decir exactamente lo mismo: una promesa de privacidad que varia
// segun donde se lea deja de ser una promesa.
//
// Por la misma razon el texto nombra el marcado de la lista aunque incomode:
// cuando esta encendido -y viene encendido- lo que sale de la maquina no es solo
// el correo que el usuario decidio abrir, sino el remitente, el asunto y el
// fragmento de cada correo que se le cruza por la pantalla. Sigue siendo
// efimero, pero es mas, y decirlo es la unica forma de que "activar el análisis"
// sea una decision informada.
//
// El "token de acceso" paso a llamarse "clave de la extension", que es como lo
// nombra el panel: un mismo objeto con dos nombres obliga a la persona a
// deducir que son el mismo.

// Dos palabras cambiaron para que este texto diga lo mismo que el panel:
//
// - "marcado de la bandeja" y no "del buzon". La lista de correos recibidos se
//   llama "bandeja" en el panel -es el nombre de la primera pantalla- y
//   "casilla" es la direccion. "Buzon" era un tercer nombre para algo que el
//   usuario ya conoce por dos.
// - "etiquetas" y no "marcas". Es la palabra que usan la pantalla Privacidad y
//   el paso 6 del alta para exactamente esto; "marcador" se dejo de decir
//   porque ninguno de los tres perfiles de usuario la reconocia, y "marca" se
//   confunde ademas con el marcado de la lista que este mismo parrafo explica.
export const TEXTO_DE_PRIVACIDAD =
  "Cuando abrís un correo, Tero manda el remitente, el asunto y el texto al " +
  "servidor de tu empresa, sólo para calcular el riesgo. Si está activado el " +
  "marcado de la bandeja, también manda el remitente, el asunto y el fragmento " +
  "visible de los correos de la lista, sin abrirlos. El servidor no guarda ni " +
  "el correo ni el resultado, y antes de que ningún modelo lea nada, los datos " +
  "personales (nombres, CUIT, CBU, teléfonos) se reemplazan por etiquetas. Podés " +
  "apagar el marcado de la bandeja acá abajo, y el análisis entero quitando la " +
  "extensión o borrando la clave.";

/** Ayuda del interruptor de las opciones. Mas corta que el texto largo y
 * centrada en la unica pregunta que el usuario se hace ahi: que gano y que
 * entrego. */
export const AYUDA_DEL_MARCADO_EN_LISTA =
  "Pinta el nivel de riesgo en cada fila, antes de que abras el correo. Para " +
  "eso manda el remitente, el asunto y el fragmento visible de los correos que " +
  "ves en pantalla, no sólo del que abrís. Si preferís que Tero mire únicamente " +
  "los que abrís, apagalo. Lo que marca la lista es preliminar: el veredicto " +
  "bueno es el del correo abierto.";
