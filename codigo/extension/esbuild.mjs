// Build de la extension con esbuild, sin plugins ni configuracion extra.
//
// Tres entradas, tres bundles IIFE autocontenidos: el service worker, el
// content script de Gmail y el script de la pagina de opciones. Se bundlea
// todo porque los content scripts de Chrome no cargan modulos ES.

import esbuild from "esbuild";

const observar = process.argv.includes("--watch");

const opciones = {
  entryPoints: ["src/background.ts", "src/content.ts", "src/opciones/opciones.ts"],
  outdir: "dist",
  bundle: true,
  format: "iife",
  target: "chrome110",
  sourcemap: false,
  logLevel: "info",
};

if (observar) {
  const contexto = await esbuild.context(opciones);
  await contexto.watch();
} else {
  await esbuild.build(opciones);
}
