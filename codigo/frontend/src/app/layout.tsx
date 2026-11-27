import type { Metadata } from "next";
import localFont from "next/font/local";
import { SesionProvider } from "@/components/SesionProvider";
import { Shell } from "@/components/Shell";
import "./globals.css";

// Las dos tipografias de la marca se sirven desde el propio build y no desde
// una CDN. Es la misma razon por la que el resto del sistema evita la red: la
// defensa se expone en un aula, y una fuente que no llega desplaza toda la
// maqueta en el peor momento posible. Los archivos son las variables de Google
// Fonts, subconjunto latino, que es el que cubre el castellano.

/** Bricolage Grotesque: titulos, cifras y el registro de voz alta de la marca. */
const display = localFont({
  src: "../fuentes/BricolageGrotesque-Variable.woff2",
  weight: "400 800",
  display: "swap",
  variable: "--fuente-display",
  // La caida tiene que ocupar parecido, o el titulo salta cuando la fuente
  // termina de cargar.
  fallback: ["ui-sans-serif", "system-ui", "sans-serif"],
});

/** Work Sans: la interfaz. Es la que acompana a Bricolage en la presentacion. */
const texto = localFont({
  src: "../fuentes/WorkSans-Variable.woff2",
  weight: "300 800",
  display: "swap",
  variable: "--fuente-texto",
  fallback: [
    "ui-sans-serif",
    "system-ui",
    "-apple-system",
    "Segoe UI",
    "Roboto",
    "sans-serif",
  ],
});

export const metadata: Metadata = {
  // El nombre viene del pajaro que vigila el campo y grita apenas alguien se
  // acerca: avisa antes de que pase algo, que es la promesa del producto.
  title: {
    default: "Tero · Antiphishing con IA multicapa",
    template: "%s · Tero",
  },
  description:
    "Tero protege el correo corporativo de las PyMEs contra phishing y Business " +
    "Email Compromise con un motor de cinco capas, anonimizacion de datos " +
    "personales previa a toda inferencia y aislamiento logico por cliente. " +
    "Proyecto Final de Ingenieria de Pedaccio y Prados (UADE).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es-AR" className={`${display.variable} ${texto.variable}`}>
      <body>
        <SesionProvider>
          <Shell>{children}</Shell>
        </SesionProvider>
      </body>
    </html>
  );
}
