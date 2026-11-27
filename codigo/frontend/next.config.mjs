/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // La API corre en otro puerto durante el desarrollo. Se expone su URL al
  // cliente por variable de entorno para que el despliegue pueda apuntar a otro
  // host sin recompilar la logica.
  env: {
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
  },
};

export default nextConfig;
