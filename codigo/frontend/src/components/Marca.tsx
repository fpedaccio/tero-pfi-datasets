"use client";

// Identidad de Tero.
//
// El nombre viene del pajaro: el tero vigila el campo y grita apenas alguien se
// acerca, antes de que pase nada. Es la misma promesa del producto -avisar antes
// del clic, no despues del fraude-.
//
// Los trazados de este archivo **son los del manual de marca**, no una version
// dibujada a mano para la interfaz: se transcriben tal cual de isotypetero.svg y
// Logotero.svg. El glifo anterior era una cabeza de pajaro propia del panel, y
// tener dos teros distintos -uno en la presentacion y otro en el producto- es
// tener dos marcas.
//
// Vive en un solo componente porque aparece en cuatro lugares -barra lateral,
// alta guiada, login y pantalla de bienvenida- y una marca que se dibuja cuatro
// veces termina siendo cuatro marcas.

/**
 * Isotipo: la cabeza del tero de perfil, con el ojo calado.
 *
 * El ojo es un **hueco** y no un punto de color, igual que en el original: asi
 * el mismo trazado funciona sobre el Verde Monte, sobre hueso y sobre una foto,
 * sin tener que saber de antemano que hay detras. Con `ojo="grito"` el hueco se
 * rellena con el Rojo Tero, que es el unico caso en que la marca se pinta: la
 * senal de alerta critica.
 */
// El isotipo es apaisado -2,27:1-, no cuadrado: hay que medirlo por el ancho y
// dejar que la altura salga sola. Encerrarlo en una caja cuadrada lo deja
// flotando chiquito en el medio, que es como se veia antes de esta nota.
export function Isotipo({
  className = "w-6",
  ojo,
}: {
  className?: string;
  /** "grito" pinta el ojo de Rojo Tero. Reservado para la alerta critica. */
  ojo?: "hueco" | "grito";
}) {
  return (
    <svg
      className={className}
      viewBox="0 0 252 111"
      fill="none"
      aria-hidden
      focusable="false"
    >
      {/* Arranque del copete, sobre el lomo. */}
      <path
        d="M72.0713 45.31C75.2467 27.5813 86.8446 12.7933 102.545 5.2983C103.182 4.99034 103.827 4.69837 104.476 4.42041L72.0713 45.31Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      {/* La cabeza. El subtrazado interior es el ojo: con evenodd queda calado
          en lugar de relleno, que es lo que lo hace servir sobre cualquier
          fondo. */}
      <path
        d="M126.016 0C149.391 0 169.349 14.722 177.233 35.4603C179.553 41.5805 180.829 48.2196 180.829 55.1617C180.829 58.5212 180.529 61.8178 179.956 65.0123C175.34 90.7779 152.944 110.326 126.016 110.326C95.7436 110.326 71.2021 85.6286 71.2021 55.1617C71.2021 51.8001 71.4991 48.5065 72.071 45.31L104.476 4.42041C111.091 1.57379 118.37 0 126.016 0ZM133.084 19.7054C123.777 20.1853 116.372 27.9303 116.372 37.415C116.372 47.2077 124.263 55.1467 133.992 55.1467C143.723 55.1467 151.609 47.2077 151.609 37.415C151.609 27.9273 144.207 20.1823 134.897 19.7054L133.992 19.6824L133.084 19.7054Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      {/* El copete tendido hacia atras, el rasgo que distingue al tero de
          cualquier otro pajaro. */}
      <path
        d="M72.0714 45.31C75.2468 27.5814 86.8447 12.7933 102.545 5.29834L3.23518 51.3012C0.54568 52.5251 -1.38196 57.0804 1.25955 58.4083C12.0066 63.8186 26.3899 63.6006 37.5448 59.1022L72.0714 45.31Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      {/* El pico. */}
      <path
        d="M177.233 35.4605C179.554 41.5807 180.83 48.2198 180.83 55.1619C180.83 58.5214 180.53 61.818 179.957 65.0126L223.081 41.4297C226.71 39.448 225.211 33.8967 221.083 34.0297L177.233 35.4605Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      {ojo === "grito" && (
        <circle cx="133.99" cy="37.42" r="17.62" fill="var(--color-critico)" />
      )}
    </svg>
  );
}

/**
 * Logotipo completo: isotipo mas la palabra "tero", en un solo trazado.
 *
 * Se usa donde la marca se presenta -login, bienvenida, cabecera de la barra-.
 * Para espacios chicos -pestana, avatar, insignia- va el isotipo solo.
 */
export function Logotipo({ className = "h-7" }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 567 157"
      fill="none"
      role="img"
      aria-label="Tero"
    >
      <path
        d="M72.0713 68.3466C75.2467 50.618 86.8446 35.8299 102.545 28.3349C103.182 28.027 103.827 27.735 104.476 27.457L72.0713 68.3466Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      <path
        d="M126.016 23.0366C149.391 23.0366 169.349 37.7587 177.233 58.4969C179.553 64.6171 180.829 71.2562 180.829 78.1983C180.829 81.5578 180.529 84.8544 179.956 88.049C175.34 113.815 152.944 133.363 126.016 133.363C95.7436 133.363 71.2021 108.665 71.2021 78.1983C71.2021 74.8367 71.4991 71.5432 72.071 68.3466L104.476 27.457C111.091 24.6104 118.37 23.0366 126.016 23.0366ZM133.084 42.742C123.777 43.2219 116.372 50.9669 116.372 60.4516C116.372 70.2443 124.263 78.1833 133.992 78.1833C143.723 78.1833 151.609 70.2443 151.609 60.4516C151.609 50.9639 144.207 43.2189 134.897 42.742L133.992 42.719L133.084 42.742Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      <path
        d="M72.0714 68.3466C75.2468 50.618 86.8447 35.83 102.545 28.335L3.23518 74.3378C0.54568 75.5617 -1.38196 80.1171 1.25955 81.4449C12.0066 86.8552 26.3899 86.6372 37.5448 82.1388L72.0714 68.3466Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      <path
        d="M177.233 58.4971C179.554 64.6173 180.83 71.2564 180.83 78.1985C180.83 81.5581 180.53 84.8546 179.957 88.0492L223.081 64.4663C226.71 62.4846 225.211 56.9333 221.083 57.0663L177.233 58.4971Z"
        fillRule="evenodd"
        clipRule="evenodd"
        fill="currentColor"
      />
      {/* La palabra. Es el dibujo del logotipo, no texto compuesto: asi no
          depende de que la tipografia de marca haya cargado. */}
      <path
        d="M297.31 141.208C285.902 141.208 277.377 138.325 271.734 132.56C266.214 126.672 263.454 117.595 263.454 105.328V65.032H252.782V46.264H253.334C260.94 45.2827 266.337 42.768 269.526 38.72C272.716 34.5493 274.678 28.2933 275.414 19.952V19.584H292.894V41.848H315.158V65.768H292.894V102.568C292.894 107.229 293.998 110.541 296.206 112.504C298.537 114.467 301.358 115.448 304.67 115.448C306.388 115.448 308.166 115.203 310.006 114.712C311.846 114.221 313.564 113.547 315.158 112.688V138.632C311.356 139.736 307.982 140.411 305.038 140.656C302.094 141.024 299.518 141.208 297.31 141.208ZM361.078 141.576C351.878 141.576 344.15 140.288 337.894 137.712C331.761 135.013 326.793 131.395 322.99 126.856C319.187 122.195 316.427 116.92 314.71 111.032C313.115 105.144 312.318 98.9493 312.318 92.448C312.318 85.456 313.177 78.7707 314.894 72.392C316.734 66.0133 319.494 60.3707 323.174 55.464C326.977 50.4347 331.822 46.5093 337.71 43.688C343.721 40.744 350.897 39.272 359.238 39.272C367.579 39.272 374.694 40.744 380.582 43.688C386.593 46.5093 391.377 50.496 394.934 55.648C398.491 60.8 400.761 66.7493 401.742 73.496C402.846 80.2427 402.723 87.5413 401.374 95.392L330.902 96.496V80.304L378.558 79.384L374.694 88.768C375.43 83.1253 375.307 78.4027 374.326 74.6C373.467 70.6747 371.811 67.7307 369.358 65.768C366.905 63.6827 363.531 62.64 359.238 62.64C354.699 62.64 351.081 63.8053 348.382 66.136C345.683 68.4667 343.782 71.7787 342.678 76.072C341.574 80.2427 341.022 85.2107 341.022 90.976C341.022 100.912 342.678 108.149 345.99 112.688C349.302 117.227 354.393 119.496 361.262 119.496C364.206 119.496 366.659 119.128 368.622 118.392C370.585 117.656 372.179 116.613 373.406 115.264C374.633 113.792 375.491 112.075 375.982 110.112C376.473 108.027 376.657 105.696 376.534 103.12L403.766 104.592C404.134 108.64 403.705 112.811 402.478 117.104C401.374 121.397 399.227 125.384 396.038 129.064C392.849 132.744 388.371 135.749 382.606 138.08C376.963 140.411 369.787 141.576 361.078 141.576ZM405.801 139V86.192V41.848H431.561V80.488H433.033C433.769 70.184 435.18 62.088 437.265 56.2C439.473 50.1893 442.172 45.9573 445.361 43.504C448.673 40.928 452.353 39.64 456.401 39.64C458.609 39.64 460.879 39.9467 463.209 40.56C465.663 41.1733 468.055 42.1547 470.385 43.504L468.913 76.624C466.215 75.0293 463.577 73.864 461.001 73.128C458.425 72.2693 455.972 71.84 453.641 71.84C449.716 71.84 446.404 72.944 443.705 75.152C441.007 77.36 438.921 80.6107 437.449 84.904C436.1 89.1973 435.425 94.4107 435.425 100.544V139H405.801ZM514.301 141.576C504.978 141.576 496.698 139.736 489.461 136.056C482.224 132.253 476.581 126.611 472.533 119.128C468.485 111.523 466.461 102.016 466.461 90.608C466.461 78.7093 468.546 69.0187 472.717 61.536C477.01 53.9307 482.776 48.3493 490.013 44.792C497.373 41.112 505.653 39.272 514.853 39.272C524.421 39.272 532.762 41.1733 539.877 44.976C547.114 48.656 552.696 54.2987 556.621 61.904C560.669 69.3867 562.693 78.8933 562.693 90.424C562.693 102.323 560.546 112.075 556.253 119.68C552.082 127.163 546.317 132.683 538.957 136.24C531.72 139.797 523.501 141.576 514.301 141.576ZM515.037 119.68C518.84 119.68 522.029 118.637 524.605 116.552C527.181 114.344 529.144 111.155 530.493 106.984C531.842 102.813 532.517 97.8453 532.517 92.08C532.517 85.7013 531.781 80.3653 530.309 76.072C528.837 71.656 526.69 68.2827 523.869 65.952C521.17 63.6213 517.858 62.456 513.933 62.456C510.253 62.456 507.125 63.56 504.549 65.768C501.973 67.8533 500.01 70.9813 498.661 75.152C497.312 79.3227 496.637 84.352 496.637 90.24C496.637 99.5627 498.232 106.8 501.421 111.952C504.733 117.104 509.272 119.68 515.037 119.68Z"
        fill="currentColor"
      />
    </svg>
  );
}

/**
 * Insignia: el isotipo dentro de su cuadro de Verde Monte.
 *
 * Es la forma en que la marca aparece cuando tiene que competir con contenido
 * -un avatar en una lista, el vertice de la barra lateral-. Sobre superficie
 * Monte el cuadro sobra, y entonces se usa `Isotipo` suelto.
 */
export function Insignia({
  tamano = "normal",
  ojo,
}: {
  tamano?: "chico" | "normal" | "grande";
  ojo?: "hueco" | "grito";
}) {
  const caja = {
    chico: "h-8 w-8 rounded-[10px]",
    normal: "h-10 w-10 rounded-[13px]",
    grande: "h-14 w-14 rounded-[18px]",
  }[tamano];
  const glifo = {
    chico: "w-[19px]",
    normal: "w-[24px]",
    grande: "w-[34px]",
  }[tamano];
  return (
    <span className={`grid shrink-0 place-items-center bg-monte text-hueso ${caja}`}>
      <Isotipo className={glifo} ojo={ojo} />
    </span>
  );
}

/**
 * Lockup de marca para cabeceras.
 *
 * `tono="claro"` es la version para superficie Monte -la barra lateral-, donde
 * la marca se dibuja en hueso y sin cuadro. `tono="oscuro"` es la de papel.
 */
export function Marca({
  tamano = "normal",
  bajada,
  tono = "oscuro",
}: {
  tamano?: "normal" | "grande";
  bajada?: string;
  tono?: "claro" | "oscuro";
}) {
  const grande = tamano === "grande";
  return (
    <span className="flex flex-col gap-1.5">
      <Logotipo
        className={`${grande ? "h-9" : "h-[26px]"} w-auto ${
          tono === "claro" ? "text-hueso" : "text-monte"
        }`}
      />
      {bajada && (
        <span
          className={`rotulo ${
            tono === "claro" ? "text-hueso/55" : "text-tinta-tenue"
          }`}
        >
          {bajada}
        </span>
      )}
    </span>
  );
}

/**
 * Compatibilidad con el nombre anterior del glifo.
 *
 * Se mantiene porque lo importaban varias pantallas; apunta al isotipo del
 * manual, no al dibujo viejo.
 */
export const LogoTero = Isotipo;
