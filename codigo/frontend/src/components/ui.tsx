"use client";

// Piezas reutilizadas por todas las pantallas.
//
// El vocabulario visual sigue las dos referencias: aire y pildoras de Loybox
// para lo interpretado, esquina dura y monoespaciada de Natural para lo literal.
// Concentrar las piezas aca es lo que hace que once pantallas se vean como un
// solo producto y no como once trabajos distintos.

import { Ilustracion, type NombreDeIlustracion } from "./Ilustracion";
import { NOMBRES_DE_CAPA, cifra as formatearCifra, colorPorPuntaje, nivelStyle } from "@/lib/riesgo";
import type { Layer, RiskLevel } from "@/lib/types";
import { useEffect, useId, useRef, useState } from "react";

/* -------------------------------------------------------------------------- */
/* Estructura                                                                  */
/* -------------------------------------------------------------------------- */

export function Encabezado({
  titulo,
  descripcion,
  acciones,
}: {
  titulo: string;
  descripcion?: React.ReactNode;
  acciones?: React.ReactNode;
}) {
  return (
    <header className="sticky top-0 z-20 border-b border-borde-suave bg-lienzo/85 px-8 py-5 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1180px] flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          {/* El titulo de pantalla va en la tipografia de marca: es el unico
              lugar de la pagina donde Tero habla en voz alta. */}
          <h1 className="text-[28px] leading-[1.1]">{titulo}</h1>
          {descripcion && (
            <p className="mt-1 text-balance text-[15px] leading-relaxed text-tinta-suave">{descripcion}</p>
          )}
        </div>
        {acciones && <div className="flex flex-wrap items-center gap-2">{acciones}</div>}
      </div>
    </header>
  );
}

/** Contenedor de ancho maximo, para que el contenido no se estire en pantalla ancha. */
export function Contenido({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`mx-auto max-w-[1180px] px-8 py-7 ${className}`}>{children}</div>
  );
}

/** Los tonos de una tarjeta.
 *
 * Una tarjeta se separa del fondo por su **superficie**, no por un contorno.
 * Antes todas llevaban el mismo borde fino y el mismo papel, asi que una
 * pantalla con seis tarjetas eran seis rectangulos identicos y nada decia cual
 * importaba: el borde marcaba los limites y no la jerarquia. Ahora el color
 * hace las dos cosas, y el contorno se reserva para las dos superficies que
 * casi no contrastan con el lienzo.
 *
 * Los tonos salen de la paleta y significan, no decoran:
 *
 * - `papel` — lo normal. **Contorno y nada mas**: el lienzo se ve a traves.
 * - `arena` — lo que explica o acompania: una ayuda, un por-que, una nota al
 *   margen. Es la superficie calida de la marca.
 * - `pampa` — el dato neutro: un volumen, un recuento, algo que clasifica sin
 *   opinar.
 * - `monte` — el bloque de marca, con texto en hueso. Uno por pantalla como
 *   mucho, o deja de destacar.
 *
 * El ambar, el naranja y el Rojo Tero no estan y no van a estar: son la escala
 * de riesgo. Ver `docs/marca-interfaz.md`.
 *
 * **Contorno o superficie, nunca los dos.** Es la regla que ordena la tabla de
 * arriba y vale para cualquier caja de la interfaz, no solo para `Tarjeta`:
 *
 * - Una tarjeta que **contiene** -una seccion con cosas adentro- se dibuja con
 *   el contorno y deja ver el lienzo. Es el tono `papel`.
 * - Una tarjeta que **dice** algo -una cifra, una ayuda, una garantia- se
 *   dibuja con la superficie y no lleva contorno. Son los otros tres tonos.
 * - Lo que se puede **tocar** -un campo, una pildora, un boton secundario, una
 *   fila de la bandeja- se dibuja con el contorno y se pinta recien al pasar
 *   por encima o al recibir el foco.
 *
 * Las dos cosas juntas hacen que todo parezca una cajita, que es como se veia
 * esto antes. */
const TONOS_DE_TARJETA = {
  papel: {
    caja: "bg-transparent border border-borde-suave",
    division: "border-borde-suave",
    // Sin superficie propia. El pie iba en `panel-alto`, que es la superficie
    // hundida, y en una tarjeta transparente quedaba como una franja beige
    // pegada abajo, mas oscura que todo lo que tenia encima. La linea de
    // arriba ya lo separa del cuerpo: es lo unico que el pie necesita.
    pie: "",
  },
  arena: {
    caja: "bg-arena-claro/60",
    division: "border-arena/30",
    // En las tarjetas con tono el pie tampoco se pinta aparte: se queda en la
    // superficie de la tarjeta y lo separa la linea. Un pie mas oscuro que su
    // propia tarjeta se lee como otro bloque.
    pie: "",
  },
  pampa: {
    caja: "bg-pampa-velo",
    division: "border-pampa-borde/60",
    pie: "",
  },
  monte: {
    caja: "bg-monte text-hueso sobre-monte",
    division: "border-hueso/12",
    pie: "",
  },
} as const;

export type TonoDeTarjeta = keyof typeof TONOS_DE_TARJETA;

export function Tarjeta({
  titulo,
  descripcion,
  acciones,
  children,
  pie,
  tono = "papel",
  className = "",
}: {
  titulo?: string;
  descripcion?: React.ReactNode;
  acciones?: React.ReactNode;
  children: React.ReactNode;
  pie?: React.ReactNode;
  tono?: TonoDeTarjeta;
  className?: string;
}) {
  const estilo = TONOS_DE_TARJETA[tono];
  // La superficie propia se omite si quien llama trae la suya. Antes se
  // escribia siempre y la pantalla tenia que ganarle con `!`, porque entre dos
  // clases de fondo gana la que el CSS generado pone ultima, no la del
  // atributo.
  const caja = /(^|\s)bg-/.test(className) ? "" : estilo.caja;

  return (
    <section
      className={`overflow-hidden rounded-tarjeta ${caja} ${className}`}
    >
      {(titulo || acciones) && (
        <div
          className={`flex flex-wrap items-start justify-between gap-3 border-b ${estilo.division} px-6 py-4`}
        >
          {/* h3 y no h2: las pantallas agrupan sus tarjetas bajo un h2 de
              seccion, y dos niveles de h2 anidados desordenan el esquema para
              quien navega por encabezados. */}
          <div className="min-w-0">
            {titulo && (
              <h3
                className={`text-[15px] font-semibold ${tono === "monte" ? "text-hueso" : ""}`}
              >
                {titulo}
              </h3>
            )}
            {descripcion && (
              <p
                className={`mt-1 max-w-2xl text-balance text-[13px] leading-relaxed ${
                  tono === "monte" ? "text-hueso/70" : "text-tinta-tenue"
                }`}
              >
                {descripcion}
              </p>
            )}
          </div>
          {acciones && <div className="flex items-center gap-2">{acciones}</div>}
        </div>
      )}
      {/* El tono monte repinta titulo, bajada, cuerpo y pie. Antes solo el pie
          lo contemplaba, asi que una tarjeta verde con `descripcion` quedaba
          con tinta-tenue sobre Verde Monte -contraste 3.0:1, por debajo del
          minimo- y era la razon por la que el tono no se podia usar en ninguna
          tarjeta que tuviera bajada, que son casi todas. */}
      <div className={`px-6 py-5 ${tono === "monte" ? "text-hueso/85" : ""}`}>
        {children}
      </div>
      {pie && (
        <div
          className={`border-t ${estilo.division} ${estilo.pie} px-6 py-3.5 text-[12.5px] leading-relaxed ${
            tono === "monte" ? "text-hueso/65" : "text-tinta-tenue"
          }`}
        >
          {pie}
        </div>
      )}
    </section>
  );
}

/** El pliegue: la traza del motor, a un clic y sin cambiar de pantalla.
 *
 * Es la pieza que sostiene la regla «lo tecnico no se borra, se repliega». La
 * prueba con usuarios dio el motivo: de cinco participantes, **cuatro
 * saltearon la evidencia por capa explicitamente por jerga**, y el tecnico de
 * MSP -el unico perfil que si la queria- dijo que lo que esta despues de la
 * segunda pantalla, para el, no existe. O sea que el bloque no le servia a
 * nadie donde estaba: al que no lo entiende lo expulsaba, y al que lo entiende
 * no le llegaba.
 *
 * Replegarlo no es esconderlo. El administrador lo abre y encuentra todo lo
 * que habia antes, entero y en el mismo lugar de la pagina; la administrativa
 * que decide un pago ya no arranca leyendolo.
 *
 * Es `details`/`summary` del navegador y no un estado de React a proposito:
 * asi funciona el buscar-en-pagina del navegador, anda sin JavaScript, el
 * teclado lo abre solo y el lector de pantalla anuncia que esta plegado sin
 * que haya que escribir un `aria-expanded` que despues se desincroniza. */
export function Pliegue({
  titulo,
  children,
  className = "",
}: {
  titulo: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <details
      className={`group overflow-hidden rounded-tarjeta bg-panel-alto/70 ${className}`}
    >
      <summary className="flex cursor-pointer list-none items-center gap-2.5 px-6 py-4 text-[14px] font-medium text-tinta-suave transition-colors hover:text-tinta [&::-webkit-details-marker]:hidden">
        {/* El triangulo se dibuja aca y no se hereda del navegador: el de
            Chrome y el de Safari no son el mismo dibujo ni el mismo tamanio. */}
        <svg
          viewBox="0 0 12 12"
          aria-hidden
          className="h-2.5 w-2.5 shrink-0 text-tinta-tenue transition-transform group-open:rotate-90"
        >
          <path d="M3.5 1.5 L8.5 6 L3.5 10.5 Z" fill="currentColor" />
        </svg>
        {titulo}
      </summary>
      <div className="border-t border-borde-suave/70 px-6 py-5">{children}</div>
    </details>
  );
}

export function Cifra({
  valor,
  etiqueta,
  detalle,
}: {
  valor: string | number;
  etiqueta: string;
  detalle?: string;
}) {
  // Celeste Pampa y sin contorno. Una cifra es un dato: no contiene nada y no
  // se toca, asi que por la regla de la casa se dibuja con la superficie. Iba
  // con contorno sobre el lienzo y las cuatro en fila se leian como cuatro
  // cajas vacias; con el velo celeste se leen como lo que son, cuatro numeros
  // de la empresa.
  return (
    <div className="rounded-tarjeta bg-pampa-velo px-5 py-4">
      <p className="text-[11.5px] font-medium text-tinta-tenue">{etiqueta}</p>
      {/* Las cifras grandes son el gesto mas reconocible de la marca en la
          presentacion: van en Bricolage y pesadas, no en el texto de la UI. El
          rotulo, en cambio, va en minuscula: cuatro antetitulos en fila arriba
          de cuatro cifras es la pantalla que el contrato de marca prohibe. */}
      {/* Todas las cifras del mismo color. Habia una prop `acento` y tres
          pantallas la usaban para pintar de celeste la primera de la fila y
          dejar las otras en Monte: la misma clase de dato, dos colores, uno al
          lado del otro. Si hace falta distinguir una, lo que cambia es el tono
          de su tarjeta, no la tinta del numero. */}
      {/* El numero se formatea aca y no en cada pantalla. Empresa pasaba el
          suyo ya escrito con `toLocaleString` y Equipo, Contexto y el alta
          pasaban el crudo: la misma pieza mostraba 12.480 en una pantalla y
          12480 en la de al lado. */}
      <p className="cifra mt-2 text-[32px] leading-none text-monte">
        {typeof valor === "number" ? formatearCifra(valor) : valor}
      </p>
      {detalle && <p className="mt-1.5 text-[12.5px] text-tinta-tenue">{detalle}</p>}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Controles                                                                   */
/* -------------------------------------------------------------------------- */

/**
 * Boton.
 *
 * El primario es la pildora de Verde Monte: en una pantalla de hueso y tinta,
 * el unico bloque solido es la accion que se espera que ocurra. Era negra
 * cuando el sistema no tenia color propio; ahora el solido es el de la marca.
 */
/** Los iconos de accion.
 *
 * Trazo y no relleno: a 14 px un icono macizo se empasta, y el trazo hereda el
 * color del boton con `currentColor` sin declararlo dos veces. Son pocos a
 * proposito: un icono solo ayuda si la persona lo reconoce, y un repertorio
 * grande de dibujos inventados es ruido con forma de ayuda. */
const ICONOS = {
  buscar: "M7.2 2.6a4.6 4.6 0 1 0 0 9.2 4.6 4.6 0 0 0 0-9.2ZM10.6 10.6 14 14",
  correo: "M2.5 4.5h11v7h-11zM2.5 5l5.5 4 5.5-4",
  mas: "M8 3.5v9M3.5 8h9",
  recargar: "M13 8a5 5 0 1 1-1.6-3.7M13 2.6V5h-2.4",
  descargar: "M8 2.8v7M5.2 7.2 8 10l2.8-2.8M3 12.6h10",
  guardar: "M3.2 3.2h7.3l2.3 2.3v7.3H3.2zM5.5 3.2v3.4h5V3.2M5.5 12.8V9.4h5v3.4",
  // El contrario exacto de `descargar`: la misma base y la flecha para el otro
  // lado. Que sean el mismo dibujo espejado es lo que hace que no haya que
  // mirarlo dos veces para saber si la lista entra o sale.
  importar: "M8 10.2v-7.4M5.2 5.6 8 2.8l2.8 2.8M3 12.6h10",
  // Dos hojas corridas. Es el dibujo que todo el mundo ya aprendio en otros
  // productos: inventar otro para copiar seria pedirle a la persona que
  // aprenda de nuevo algo que ya sabe.
  copiar: "M5.8 5.8h6.4v6.4H5.8zM3.8 10.2V3.8h6.4",
  // El triangulo de advertencia, para denunciar un correo como fraude. Es el
  // unico icono de la lista que nombra un riesgo, y por eso va en un solo
  // boton de todo el producto: si se repartiera, dejaria de avisar.
  alerta: "M8 2.6 14.2 13H1.8zM8 6.4v3M8 11.3v.01",
} as const;

export type NombreDeIcono = keyof typeof ICONOS;

export function IconoDeAccion({ nombre }: { nombre: NombreDeIcono }) {
  return (
    <svg
      viewBox="0 0 16 16"
      aria-hidden
      className="h-[15px] w-[15px] shrink-0"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={ICONOS[nombre]} />
    </svg>
  );
}

export function Boton({
  children,
  onClick,
  variante = "normal",
  disabled,
  type = "button",
  tamano = "normal",
  icono,
  className = "",
  title,
}: {
  children: React.ReactNode;
  onClick?: () => void;
  variante?: "normal" | "primario" | "sutil" | "peligro";
  disabled?: boolean;
  type?: "button" | "submit";
  tamano?: "normal" | "chico";
  /** Icono a la izquierda del texto. El texto nunca se saca: el icono
   *  acompania, no reemplaza. Un boton que es solo un dibujo obliga a
   *  adivinar, y en una herramienta de trabajo eso se paga todos los dias. */
  icono?: NombreDeIcono;
  className?: string;
  title?: string;
}) {
  const base =
    "inline-flex items-center justify-center gap-1.5 rounded-full font-medium transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-45";
  const medida =
    tamano === "chico" ? "px-3 py-1.5 text-[13px]" : "px-4 py-2 text-[14px]";
  const estilos = {
    // La accion principal es la pildora de Verde Monte: en una pantalla de
    // hueso y tinta, el unico bloque solido es lo que se espera que ocurra.
    primario:
      "bg-monte text-hueso hover:bg-monte-alto active:scale-[0.985] shadow-[0_1px_2px_rgba(10,38,22,0.18)]",
    normal:
      "border border-borde bg-transparent text-tinta hover:border-monte/35 hover:bg-panel-alto active:scale-[0.985]",
    sutil: "text-tinta-suave hover:bg-velo hover:text-tinta",
    // Contorno y nada mas, como las otras dos variantes que se tocan. Llevaba
    // ademas el velo de Critico pintado desde el principio: contorno y
    // superficie a la vez sobre algo que es un boton, que es el caso exacto
    // que la regla de la casa prohibe. El color se pinta al pasar por encima,
    // igual que en `normal`.
    peligro:
      "border border-critico-borde bg-transparent text-critico-texto hover:bg-critico/20",
  }[variante];

  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      title={title}
      className={`${base} ${medida} ${estilos} ${className}`}
    >
      {icono && <IconoDeAccion nombre={icono} />}
      {children}
    </button>
  );
}

/** Enlace con la misma forma que un boton, para navegaciones que son acciones. */
export function EnlaceBoton({
  href,
  children,
  variante = "normal",
}: {
  href: string;
  children: React.ReactNode;
  variante?: "normal" | "primario";
}) {
  const estilos =
    variante === "primario"
      ? "bg-monte text-hueso hover:bg-monte-alto"
      : "border border-borde bg-transparent text-tinta hover:border-monte/35 hover:bg-panel-alto";
  return (
    <a
      href={href}
      className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[14px] font-medium transition-colors ${estilos}`}
    >
      {children}
    </a>
  );
}

/** El campo: contorno siempre, superficie solo cuando se lo toca.
 *
 * Antes el fondo estaba pintado desde el principio -primero blanco, despues
 * hueso- y el formulario se veia como una pila de cajitas de color sobre el
 * papel. La regla ahora es la de la bandeja: lo que se puede tocar se dibuja
 * con el contorno y se pinta recien al pasar por encima o al recibir el foco.
 * El estado deshabilitado si mantiene superficie, porque ahi lo que hay que
 * comunicar es justamente que no responde. */
const CLASES_CAMPO =
  "w-full rounded-campo border border-borde bg-transparent px-3 py-2 text-[14px] text-tinta placeholder:text-tinta-tenue outline-none transition-colors hover:border-monte/35 focus:border-acento focus:bg-lienzo focus:ring-2 focus:ring-acento-velo disabled:border-borde-suave disabled:bg-panel-alto disabled:text-tinta-tenue";

export function Campo({
  etiqueta,
  valor,
  onChange,
  placeholder,
  ayuda,
  error,
  tipo = "text",
  requerido,
  disabled,
  mono,
  autoFocus,
}: {
  etiqueta: string;
  valor: string;
  onChange: (valor: string) => void;
  placeholder?: string;
  ayuda?: React.ReactNode;
  error?: string;
  tipo?: string;
  requerido?: boolean;
  disabled?: boolean;
  /** Los datos literales -dominios, direcciones- se escriben en monoespaciada. */
  mono?: boolean;
  autoFocus?: boolean;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium text-tinta">
        {etiqueta}
        {requerido && <span className="ml-1 text-critico-texto">*</span>}
      </label>
      <input
        id={id}
        type={tipo}
        value={valor}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        disabled={disabled}
        autoFocus={autoFocus}
        aria-invalid={error ? true : undefined}
        aria-describedby={ayuda || error ? `${id}-ayuda` : undefined}
        className={`mt-1.5 ${CLASES_CAMPO} ${mono ? "font-mono text-[13px]" : ""} ${
          error ? "border-critico-borde" : ""
        }`}
      />
      {(ayuda || error) && (
        <p
          id={`${id}-ayuda`}
          className={`mt-1.5 text-[12.5px] leading-relaxed ${
            error ? "text-critico-texto" : "text-tinta-tenue"
          }`}
        >
          {error ?? ayuda}
        </p>
      )}
    </div>
  );
}

export function Area({
  etiqueta,
  valor,
  onChange,
  placeholder,
  ayuda,
  filas = 6,
  mono,
}: {
  etiqueta: string;
  valor: string;
  onChange: (valor: string) => void;
  placeholder?: string;
  ayuda?: React.ReactNode;
  filas?: number;
  mono?: boolean;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium text-tinta">
        {etiqueta}
      </label>
      <textarea
        id={id}
        value={valor}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        rows={filas}
        className={`mt-1.5 ${CLASES_CAMPO} resize-y leading-relaxed ${
          mono ? "font-mono text-[13px]" : ""
        }`}
      />
      {ayuda && (
        <p className="mt-1.5 text-balance text-[12.5px] leading-relaxed text-tinta-tenue">{ayuda}</p>
      )}
    </div>
  );
}

export function Selector<T extends string>({
  etiqueta,
  valor,
  onChange,
  opciones,
  ayuda,
}: {
  etiqueta: string;
  valor: T;
  onChange: (valor: T) => void;
  opciones: { valor: T; etiqueta: string }[];
  ayuda?: React.ReactNode;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium text-tinta">
        {etiqueta}
      </label>
      <select
        id={id}
        value={valor}
        onChange={(event) => onChange(event.target.value as T)}
        className={`selector mt-1.5 ${CLASES_CAMPO} cursor-pointer`}
      >
        {opciones.map((opcion) => (
          <option key={opcion.valor} value={opcion.valor}>
            {opcion.etiqueta}
          </option>
        ))}
      </select>
      {ayuda && (
        <p className="mt-1.5 text-balance text-[12.5px] leading-relaxed text-tinta-tenue">{ayuda}</p>
      )}
    </div>
  );
}

/** Conmutador de dos estados, con la etiqueta clicable entera. */
export function Interruptor({
  etiqueta,
  descripcion,
  activo,
  onChange,
}: {
  etiqueta: string;
  descripcion?: string;
  activo: boolean;
  onChange: (activo: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-start justify-between gap-4 py-1">
      <span className="min-w-0">
        <span className="block text-[14px] font-medium">{etiqueta}</span>
        {descripcion && (
          <span className="mt-0.5 block text-[12.5px] leading-relaxed text-tinta-tenue">
            {descripcion}
          </span>
        )}
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={activo}
        aria-label={etiqueta}
        onClick={() => onChange(!activo)}
        className={`relative mt-0.5 h-[22px] w-[38px] shrink-0 rounded-full transition-colors ${
          activo ? "bg-monte" : "bg-borde"
        }`}
      >
        <span
          className={`absolute top-[3px] h-4 w-4 rounded-full bg-hueso transition-all ${
            activo ? "left-[19px]" : "left-[3px]"
          }`}
        />
      </button>
    </label>
  );
}

/** Grupo de opciones excluyentes presentadas como tarjetas. Para decisiones. */
export function Opciones<T extends string>({
  valor,
  onChange,
  opciones,
  columnas = 3,
}: {
  valor: T;
  onChange: (valor: T) => void;
  opciones: { valor: T; titulo: string; descripcion: string; detalle?: string }[];
  columnas?: number;
}) {
  return (
    <div
      className="grid gap-3"
      style={{ gridTemplateColumns: `repeat(${columnas}, minmax(0, 1fr))` }}
      role="radiogroup"
    >
      {opciones.map((opcion) => {
        const elegida = opcion.valor === valor;
        return (
          <button
            key={opcion.valor}
            type="button"
            role="radio"
            aria-checked={elegida}
            onClick={() => onChange(opcion.valor)}
            className={`rounded-tarjeta border p-4 text-left transition-all ${
              elegida
                ? "border-monte bg-lienzo shadow-[0_0_0_1px_var(--color-monte)]"
                : "border-borde-suave bg-transparent hover:border-borde hover:bg-velo"
            }`}
          >
            <span className="flex items-center gap-2">
              <span
                className={`grid h-4 w-4 shrink-0 place-items-center rounded-full border ${
                  elegida ? "border-monte" : "border-borde"
                }`}
              >
                {elegida && <span className="h-2 w-2 rounded-full bg-monte" />}
              </span>
              <span className="text-[14px] font-semibold">{opcion.titulo}</span>
            </span>
            <span className="mt-2 block text-[13px] leading-relaxed text-tinta-suave">
              {opcion.descripcion}
            </span>
            {opcion.detalle && (
              <span className="dato mt-2 block text-tinta-tenue">{opcion.detalle}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Indicadores                                                                 */
/* -------------------------------------------------------------------------- */

export function InsigniaRiesgo({
  nivel,
  riesgo,
  compacta = false,
}: {
  nivel: RiskLevel | null;
  riesgo?: number | null;
  compacta?: boolean;
}) {
  const estilo = nivelStyle(nivel);
  if (nivel === null) {
    return (
      <span className="inline-flex items-center rounded-full border border-borde px-2.5 py-0.5 text-[12px] text-tinta-tenue">
        sin evaluar
      </span>
    );
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[12px] font-medium ${estilo.borde} ${estilo.fondo} ${estilo.texto}`}
      title={estilo.descripcion}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${estilo.punto}`} aria-hidden />
      {estilo.etiqueta}
      {!compacta && riesgo !== null && riesgo !== undefined && (
        <span className="cifra opacity-65">{riesgo.toFixed(0)}</span>
      )}
    </span>
  );
}

/** Etiqueta neutra: roles, tipos, estados que no son riesgo. */
export function Etiqueta({
  children,
  tono = "neutro",
}: {
  children: React.ReactNode;
  tono?: "neutro" | "acento" | "dato" | "alerta" | "exito";
}) {
  // Superficie sola, sin contorno. Una etiqueta **dice** algo -un rol, un
  // estado, un tipo- y no se toca: por la regla de la casa, lo que dice se
  // dibuja con la superficie y lo que se toca con el contorno. Con las dos
  // cosas quedaba una pastilla con marco adentro de una tarjeta con marco, y
  // a 11,5 px el contorno es casi todo lo que se ve.
  //
  // Los velos suben un punto al perder el borde: era el contorno el que les
  // daba el recorte, y sin el a algunos no se los distinguia del papel.
  const estilos = {
    neutro: "bg-panel-alto text-tinta-suave",
    acento: "bg-monte-velo text-monte",
    // Celeste Pampa: clasifica sin opinar. Para lo que es un atributo del dato
    // -un rol, un tipo de contraparte- y no un estado que haya que atender. El
    // ambar y el rojo son para eso otro, y gastarlos aca los desgasta.
    dato: "bg-pampa/30 text-pampa-texto",
    alerta: "bg-sospechoso/20 text-sospechoso-texto",
    exito: "bg-limpio/18 text-limpio-texto",
  }[tono];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11.5px] font-medium ${estilos}`}
    >
      {children}
    </span>
  );
}

/**
 * Barra de una capa del motor.
 *
 * El ancho representa el puntaje y la **opacidad la confianza**. No es
 * decoracion: la fusion pondera por confianza, asi que una capa que puntua alto
 * pero sabe poco influye poco en el resultado, y la barra tiene que verse tenue
 * para que la pantalla no prometa mas certeza de la que hay. Una capa sin datos
 * se dibuja vacia con su motivo escrito, no en cero: "no tengo con que juzgarlo"
 * y "no hay riesgo" son cosas distintas.
 */
export function BarraCapa({ capa }: { capa: Layer }) {
  const sinDatos = capa.confidence <= 0;
  const opacidad = sinDatos ? 0.22 : 0.4 + 0.6 * capa.confidence;

  return (
    <div className="py-3">
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-[14px] font-medium">
          <span className="text-tinta-tenue">Capa {capa.layer}</span>
          <span className="mx-1.5 text-tinta-tenue">·</span>
          {NOMBRES_DE_CAPA[capa.layer] ?? capa.name}
        </p>
        <p className="cifra shrink-0 text-[12.5px] text-tinta-suave">
          {sinDatos ? (
            <span className="text-tinta-tenue">sin datos</span>
          ) : (
            <>
              {capa.score.toFixed(2)}
              <span className="text-tinta-tenue"> · conf {capa.confidence.toFixed(2)}</span>
            </>
          )}
        </p>
      </div>

      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-velo">
        <div
          className={`barra-capa h-full rounded-full ${colorPorPuntaje(capa.score)}`}
          style={{ width: `${Math.max(1, capa.score * 100)}%`, opacity: opacidad }}
          role="meter"
          aria-valuenow={Math.round(capa.score * 100)}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`${capa.name}: puntaje ${capa.score.toFixed(2)}, confianza ${capa.confidence.toFixed(2)}`}
        />
      </div>

      {sinDatos && capa.note && (
        <p className="mt-2 text-[12.5px] italic text-tinta-tenue">{capa.note}</p>
      )}

      {capa.signals.length > 0 && (
        <ul className="mt-2.5 space-y-1.5">
          {capa.signals.map((senal) => (
            <li key={senal.code} className="flex gap-2 text-[13px] leading-relaxed">
              <span
                className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-tinta-tenue"
                aria-hidden
              />
              <span className="text-tinta-suave">{senal.evidence}</span>
            </li>
          ))}
        </ul>
      )}

      {!sinDatos && capa.signals.length === 0 && (
        <p className="mt-2 text-[12.5px] text-tinta-tenue">
          Sin observaciones: esta dimension se ve normal.
        </p>
      )}
    </div>
  );
}

export function Cargando({ texto = "Cargando..." }: { texto?: string }) {
  return (
    <div className="flex items-center gap-2.5 px-8 py-12 text-[14px] text-tinta-tenue">
      <span
        className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-borde border-t-monte"
        aria-hidden
      />
      {texto}
    </div>
  );
}

export function Aviso({
  texto,
  tono = "info",
  accion,
}: {
  texto: React.ReactNode;
  tono?: "info" | "error" | "exito";
  accion?: React.ReactNode;
}) {
  // Superficie sola, sin contorno. El velo ya separa el aviso del papel, y el
  // borde encima lo volvia una cajita: dos recursos para el mismo trabajo.
  const clases = {
    error: "bg-critico-velo text-critico-texto",
    exito: "bg-limpio-velo text-limpio-texto",
    // Celeste y no arena. El arena es la superficie de lo que explica, y en
    // la bandeja el motivo de cada correo ya va en arena: el aviso de arriba
    // quedaba del mismo color que diecisiete bloques de abajo y se leia como
    // uno mas de la lista. El celeste lo separa sin usar un color de riesgo.
    info: "bg-pampa-velo text-tinta-suave",
  }[tono];
  return (
    <div
      role={tono === "error" ? "alert" : "status"}
      className={`flex flex-wrap items-center justify-between gap-3 rounded-campo px-4 py-3 text-[13.5px] leading-relaxed ${clases}`}
    >
      <span className="min-w-0">{texto}</span>
      {accion}
    </div>
  );
}

/**
 * Valor que se muestra una sola vez, con boton para copiarlo.
 *
 * Lo usan el link de invitacion y el token de la extension. Los dos comparten la
 * misma propiedad incomoda: la base guarda solo su hash, asi que si se cierra la
 * pantalla sin copiarlo, no se puede volver a mostrar -hay que generar otro-. Por
 * eso el valor se muestra completo y seleccionable en lugar de recortado con
 * puntos suspensivos, y el aviso de "una sola vez" va pegado al valor y no en la
 * ayuda de la tarjeta.
 */
export function SecretoDeUnaVez({
  valor,
  etiqueta,
  nota,
}: {
  valor: string;
  etiqueta: string;
  nota?: React.ReactNode;
}) {
  const [copiado, setCopiado] = useState(false);

  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(valor);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 2500);
    } catch {
      // El portapapeles puede estar denegado por permisos o por origen no
      // seguro. El valor esta a la vista y se puede seleccionar a mano, asi que
      // el fallo no deja a nadie sin salida.
      setCopiado(false);
    }
  };

  return (
    <div className="rounded-tarjeta bg-acento-velo p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[11.5px] font-medium text-acento">{etiqueta}</p>
        {/* Con icono: es la unica accion de este bloque y la que decide si el
            valor se pierde o no, porque despues de cerrar la pantalla el valor
            no se puede volver a mostrar. El icono no cambia al confirmar: lo
            que cambia es el texto, y un dibujo que se transforma arriba de una
            palabra que ya lo dice es ruido. */}
        <Boton tamano="chico" onClick={copiar} icono="copiar">
          {copiado ? "Copiado" : "Copiar"}
        </Boton>
      </div>
      <p className="dato mt-2 break-all rounded-dato border border-borde-suave bg-transparent px-3 py-2 text-tinta">
        {valor}
      </p>
      {nota && (
        <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-suave">{nota}</p>
      )}
    </div>
  );
}

/**
 * Estado vacio: dice que falta y ofrece la accion que lo resuelve.
 *
 * Es uno de los dos lugares del producto donde entra ilustracion -el otro es el
 * alta-. La razon es que son las unicas pantallas sin datos: no hay nada que
 * compita con el dibujo, y una caja vacia con una linea de texto gris se lee
 * como una falla de carga y no como "todavia no hay nada aca".
 */
export function Vacio({
  titulo,
  descripcion,
  accion,
  ilustracion,
}: {
  titulo: string;
  descripcion: string;
  accion?: React.ReactNode;
  ilustracion?: NombreDeIlustracion;
}) {
  return (
    // Contorno punteado y nada mas. Llevaba ademas la superficie de `panel`, y
    // contorno mas superficie en la misma caja es lo que la regla de la casa no
    // permite: el estado vacio es un hueco que contiene un mensaje y su accion,
    // asi que se dibuja con el contorno y deja ver el lienzo.
    <div className="rounded-tarjeta border border-dashed border-borde px-6 py-12 text-center">
      {ilustracion && (
        <div className="mb-4 flex justify-center">
          <Ilustracion nombre={ilustracion} />
        </div>
      )}
      <p className="text-[15px] font-semibold">{titulo}</p>
      <p className="mx-auto mt-1.5 max-w-md text-[13.5px] leading-relaxed text-tinta-tenue">
        {descripcion}
      </p>
      {accion && <div className="mt-5 flex justify-center gap-2">{accion}</div>}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tabla                                                                       */
/* -------------------------------------------------------------------------- */

export function Tabla({
  columnas,
  children,
}: {
  columnas: (string | { texto: string; alinear?: "izq" | "der" | "centro" })[];
  children: React.ReactNode;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[14px]">
        <thead>
          <tr className="border-b border-borde-suave text-left">
            {columnas.map((columna, indice) => {
              const dato = typeof columna === "string" ? { texto: columna } : columna;
              const alineacion =
                dato.alinear === "der"
                  ? "text-right"
                  : dato.alinear === "centro"
                    ? "text-center"
                    : "text-left";
              return (
                <th
                  key={`${dato.texto}-${indice}`}
                  scope="col"
                  // Encabezado de tabla en minuscula y tamano normal. Fue
                  // antetitulo una version y era el caso exacto que el contrato
                  // de marca desaconseja: cinco columnas en mayusculas
                  // espaciadas arriba de cada tabla, en cuatro pantallas.
                  className={`pb-2.5 text-[11.5px] font-medium text-tinta-tenue ${alineacion}`}
                >
                  {dato.texto}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-borde-suave">{children}</tbody>
      </table>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Dialogo                                                                     */
/* -------------------------------------------------------------------------- */

/**
 * Dialogo modal.
 *
 * Usa ``<dialog>`` nativo y no un div con posicion fija: el elemento nativo trae
 * el atrapado del foco, el cierre con Escape y la capa superior del navegador ya
 * resueltos. Reimplementar eso a mano es donde suelen quedar los dialogos que no
 * se pueden cerrar con teclado.
 */
export function Dialogo({
  abierto,
  onCerrar,
  titulo,
  descripcion,
  children,
  pie,
  ancho = "34rem",
}: {
  abierto: boolean;
  onCerrar: () => void;
  titulo: string;
  descripcion?: string;
  children: React.ReactNode;
  pie?: React.ReactNode;
  ancho?: string;
}) {
  const referencia = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialogo = referencia.current;
    if (!dialogo) return;
    if (abierto && !dialogo.open) dialogo.showModal();
    if (!abierto && dialogo.open) dialogo.close();
  }, [abierto]);

  return (
    <dialog
      ref={referencia}
      onCancel={(event) => {
        event.preventDefault();
        onCerrar();
      }}
      onClick={(event) => {
        // Clic sobre el fondo, fuera del panel: cierra.
        if (event.target === referencia.current) onCerrar();
      }}
            /* El dialogo es la excepcion a "contorno o superficie": lleva las dos.
         No se apoya en el lienzo sino que flota sobre un velo oscuro con la
         pagina difuminada atras, asi que sin superficie propia se transparenta
         lo que haya debajo y el formulario queda ilegible. La superficie es el
         lienzo, no blanco. */
      className="m-auto w-[calc(100vw-3rem)] rounded-bloque border border-borde-suave bg-lienzo p-0 text-tinta shadow-[0_24px_60px_-20px_rgba(10,38,22,0.35)] backdrop:bg-[rgba(10,38,22,0.38)] backdrop:backdrop-blur-[2px]"
      style={{ maxWidth: ancho }}
    >
      <div className="border-b border-borde-suave px-6 py-4">
        <h2 className="text-[16px] font-semibold">{titulo}</h2>
        {descripcion && (
          <p className="mt-1 text-[13px] leading-relaxed text-tinta-tenue">{descripcion}</p>
        )}
      </div>
      <div className="max-h-[62vh] overflow-y-auto px-6 py-5">{children}</div>
      {pie && (
        <div className="flex flex-wrap justify-end gap-2 border-t border-borde-suave bg-panel-alto px-6 py-4">
          {pie}
        </div>
      )}
    </dialog>
  );
}

/**
 * Confirmacion de una accion destructiva, que exige escribir el nombre exacto.
 *
 * La friccion es deliberada y proporcional: borrar una empresa elimina sus
 * correos, sus perfiles y su registro de auditoria, y no hay papelera. Un
 * "¿esta seguro?" con un boton se acepta por reflejo; escribir el nombre obliga
 * a mirar que se esta por borrar.
 */
export function ConfirmacionEscrita({
  abierto,
  onCerrar,
  onConfirmar,
  titulo,
  advertencia,
  nombreExacto,
  etiquetaBoton = "Eliminar definitivamente",
  trabajando,
}: {
  abierto: boolean;
  onCerrar: () => void;
  onConfirmar: () => void;
  titulo: string;
  advertencia: React.ReactNode;
  nombreExacto: string;
  etiquetaBoton?: string;
  trabajando?: boolean;
}) {
  const [escrito, setEscrito] = useState("");

  useEffect(() => {
    if (!abierto) setEscrito("");
  }, [abierto]);

  return (
    <Dialogo
      abierto={abierto}
      onCerrar={onCerrar}
      titulo={titulo}
      pie={
        <>
          <Boton variante="sutil" onClick={onCerrar}>
            Cancelar
          </Boton>
          <Boton
            variante="peligro"
            disabled={escrito.trim() !== nombreExacto || trabajando}
            onClick={onConfirmar}
          >
            {trabajando ? "Eliminando..." : etiquetaBoton}
          </Boton>
        </>
      }
    >
      <div className="space-y-4">
        {/* La advertencia **dice** algo: superficie sola, sin contorno. Con el
            borde de Critico encima del velo de Critico quedaban dos recursos
            para el mismo trabajo, y el velo ya la separa del papel. */}
        <div className="rounded-campo bg-critico-velo px-4 py-3 text-[13.5px] leading-relaxed text-critico-texto">
          {advertencia}
        </div>
        <Campo
          etiqueta={`Escribí «${nombreExacto}» para confirmar`}
          valor={escrito}
          onChange={setEscrito}
          placeholder={nombreExacto}
          mono
        />
      </div>
    </Dialogo>
  );
}
