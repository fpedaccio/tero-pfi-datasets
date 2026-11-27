"use client";

// Alta guiada de una PyME.
//
// Es la pantalla que faltaba para que esto sea una plataforma y no una demo: sin
// ella, dar de alta un cliente era editar `seed/specs.py` y volver a sembrar.
//
// Tres decisiones ordenan el recorrido.
//
// **La empresa se crea en el primer paso, no al final.** Un asistente que junta
// seis pantallas de datos y recien despues intenta guardarlos pierde todo si el
// sexto paso falla. Aca el paso 1 crea la empresa y cada paso siguiente la
// actualiza, asi que se puede abandonar en cualquier momento y retomar despues.
//
// **El avance se guarda en el servidor.** En una PyME es normal que el gerente
// empiece el alta y el tecnico del MSP la termine desde otra maquina; con el
// paso en el navegador, eso no funciona.
//
// **Cada paso explica que hace por la deteccion.** Declarar proveedores no es
// llenar una agenda: es darle a la capa 3 los dominios contra los cuales medir
// parecidos desde el primer correo, en lugar de esperar noventa dias de trafico.
// Un paso cuyo valor no se entiende es un paso que se saltea, y saltearlo aca
// deja al motor sin contexto.

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { Ilustracion, type NombreDeIlustracion } from "@/components/Ilustracion";
import { Marca } from "@/components/Marca";
import { useSesion } from "@/components/SesionProvider";
import {
  Area,
  Aviso,
  Boton,
  Campo,
  Cargando,
  Etiqueta,
  Interruptor,
  Opciones,
  Pliegue,
  Selector,
} from "@/components/ui";
import { api } from "@/lib/api";
import { OPCIONES_DE_TIPO, etiquetaDeArea, etiquetaDeTipo } from "@/lib/vocabulario";
import type {
  AltaDeEmpresa,
  Contraparte,
  MailboxInfo,
  ProveedorDeCorreo,
  Sensibilidad,
  SugerenciaDeContraparte,
  TenantProfile,
  TipoDeContraparte,
} from "@/lib/types";

/** Lo mismo que exige la API para cualquier contrasena. */
const MINIMO_DE_CONTRASENA = 10;

// Cada paso lleva su ilustracion. Es el unico lugar del producto, junto con los
// estados vacios, donde entra el dibujo: aca no compite con datos y es lo que
// hace que seis formularios seguidos no se sientan como la misma pantalla.
const PASOS: {
  numero: number;
  titulo: string;
  resumen: string;
  ilustracion: NombreDeIlustracion;
}[] = [
  {
    numero: 1,
    titulo: "Tu empresa",
    resumen: "Nombre, dominios y horarios",
    ilustracion: "empresa",
  },
  {
    numero: 2,
    titulo: "Las casillas",
    resumen: "Quiénes reciben correo",
    ilustracion: "equipo",
  },
  {
    numero: 3,
    titulo: "Con quién trabajás",
    resumen: "Proveedores, clientes, el banco",
    ilustracion: "contrapartes",
  },
  {
    numero: 4,
    titulo: "El correo",
    resumen: "De dónde lo traemos",
    ilustracion: "conector",
  },
  {
    numero: 5,
    titulo: "Cuánto avisar",
    resumen: "Cuándo te interrumpimos",
    ilustracion: "sensibilidad",
  },
  // La referencia a la Ley 25.326 sale del riel y se conserva completa adentro
  // del paso, que es donde se firma. En el riel, leida de costado y sin el
  // contexto de lo que se esta confirmando, lo unico que hace es asustar.
  {
    numero: 6,
    titulo: "Privacidad",
    resumen: "Qué se guarda y por cuánto",
    ilustracion: "datos-personales",
  },
];

const RUBROS = [
  { valor: "Comercio y distribucion", etiqueta: "Comercio y distribución" },
  { valor: "Industria y manufactura", etiqueta: "Industria y manufactura" },
  { valor: "Servicios profesionales", etiqueta: "Servicios profesionales" },
  { valor: "Construccion", etiqueta: "Construcción" },
  { valor: "Salud", etiqueta: "Salud" },
  { valor: "Tecnologia", etiqueta: "Tecnología" },
  { valor: "Agro", etiqueta: "Agro" },
  { valor: "Transporte y logistica", etiqueta: "Transporte y logística" },
  { valor: "Otro", etiqueta: "Otro" },
];

const TAMANOS = [
  { valor: "1-10", etiqueta: "1 a 10 empleados" },
  { valor: "11-50", etiqueta: "11 a 50 empleados" },
  { valor: "51-200", etiqueta: "51 a 200 empleados" },
  { valor: "200+", etiqueta: "Más de 200 empleados" },
];

const PROVINCIAS = [
  { valor: "Ciudad Autonoma de Buenos Aires", etiqueta: "Ciudad Autónoma de Buenos Aires" },
  { valor: "Buenos Aires", etiqueta: "Buenos Aires" },
  { valor: "Catamarca", etiqueta: "Catamarca" },
  { valor: "Chaco", etiqueta: "Chaco" },
  { valor: "Chubut", etiqueta: "Chubut" },
  { valor: "Cordoba", etiqueta: "Córdoba" },
  { valor: "Corrientes", etiqueta: "Corrientes" },
  { valor: "Entre Rios", etiqueta: "Entre Ríos" },
  { valor: "Formosa", etiqueta: "Formosa" },
  { valor: "Jujuy", etiqueta: "Jujuy" },
  { valor: "La Pampa", etiqueta: "La Pampa" },
  { valor: "La Rioja", etiqueta: "La Rioja" },
  { valor: "Mendoza", etiqueta: "Mendoza" },
  { valor: "Misiones", etiqueta: "Misiones" },
  { valor: "Neuquen", etiqueta: "Neuquén" },
  { valor: "Rio Negro", etiqueta: "Río Negro" },
  { valor: "Salta", etiqueta: "Salta" },
  { valor: "San Juan", etiqueta: "San Juan" },
  { valor: "San Luis", etiqueta: "San Luis" },
  { valor: "Santa Cruz", etiqueta: "Santa Cruz" },
  { valor: "Santa Fe", etiqueta: "Santa Fe" },
  { valor: "Santiago del Estero", etiqueta: "Santiago del Estero" },
  { valor: "Tierra del Fuego", etiqueta: "Tierra del Fuego" },
  { valor: "Tucuman", etiqueta: "Tucumán" },
];

// Los tipos de contraparte y las areas de una casilla salen de
// lib/vocabulario.ts: este paso tenia su copia de los tipos y Equipo tenia la
// suya de las areas, y en las listas de mas abajo el alta terminaba dibujando
// el valor crudo que viaja a la API -"organismo", "administracion"- donde
// Contexto y Equipo dibujan la etiqueta.

/* -------------------------------------------------------------------------- */
/* Cromo del asistente                                                         */
/* -------------------------------------------------------------------------- */

function Riel({ paso, onIr }: { paso: number; onIr: (numero: number) => void }) {
  return (
    <>
      {/* El riel no lleva rotulo escrito: el nombre del grupo va en aria-label
          para el lector de pantalla y la lista se explica sola. Un antetitulo
          aca competia con el de la cabecera, y la pantalla admite uno solo. */}
      {/* Escalera en el riel: los seis pasos entran de arriba hacia abajo, que
          es el orden en que se van a recorrer. Es lo primero que se ve del
          alta y lo que dice de entrada cuanto falta. El riel no se vuelve a
          montar al cambiar de paso -solo cambia que item esta marcado-, asi
          que esto corre una sola vez, al abrir el asistente, y despues la
          columna se queda quieta mientras se completa el formulario. */}
      <ol
        className="escalera space-y-1"
        aria-label="Los seis pasos de la puesta en marcha"
      >
        {PASOS.map((item) => {
          const hecho = item.numero < paso;
          const actual = item.numero === paso;
          return (
            <li key={item.numero}>
              <button
                type="button"
                onClick={() => hecho && onIr(item.numero)}
                disabled={!hecho && !actual}
                aria-current={actual ? "step" : undefined}
                className={`flex w-full items-start gap-3 rounded-campo px-3 py-2.5 text-left transition-colors ${
                  actual
                    ? "bg-panel"
                    : hecho
                      ? "cursor-pointer hover:bg-velo"
                      : "cursor-default opacity-55"
                }`}
              >
                {/* El paso en curso se marca en Verde Monte: lo solido y afirmativo
                    de la marca. Los hechos quedan en el verde de la posta. */}
                <span
                  className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] font-semibold ${
                    hecho
                      ? "bg-limpio-velo text-limpio-texto"
                      : actual
                        ? "bg-monte text-hueso"
                        : "border border-borde text-tinta-tenue"
                  }`}
                >
                  {hecho ? "✓" : item.numero}
                </span>
                <span className="min-w-0">
                  <span className="block text-[13.5px] font-medium leading-tight">
                    {item.titulo}
                  </span>
                  <span className="mt-0.5 block text-[12px] leading-tight text-tinta-tenue">
                    {item.resumen}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </>
  );
}

function Paso({
  titulo,
  bajada,
  ilustracion,
  porque,
  children,
}: {
  titulo: string;
  bajada: string;
  /** El dibujo del paso. Es lo que hace que seis formularios no sean uno solo. */
  ilustracion?: NombreDeIlustracion;
  /** Que gana la deteccion con este paso. Sin esto, el paso se saltea. */
  porque?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div>
      {/* La ilustracion va al lado del titulo y no encima: alineada a la primera
          linea arma una sola entrada de pantalla, y el titulo no pierde su
          lugar como lo primero que se lee. Se oculta en pantalla angosta, donde
          el ancho que ocupa se lo saca a la bajada. */}
      <div className="flex items-start gap-5">
        {ilustracion && (
          <Ilustracion
            nombre={ilustracion}
            className="-mt-1 hidden shrink-0 sm:block"
          />
        )}
        <div className="min-w-0">
          {/* El titulo toma solo la tipografia de marca desde globals: pedirle
              font-semibold lo bajaba del peso con que la presentacion dibuja los
              titulos. */}
          <h1 className="text-[34px] leading-[1.08]">{titulo}</h1>
          <p className="mt-3 max-w-2xl text-[15.5px] leading-relaxed text-tinta-suave">
            {bajada}
          </p>
        </div>
      </div>
      {/* El "por que" es lo que evita que el paso se saltee. Va sobre Arena: es
          un bloque de ayuda, una superficie calida que se distingue del papel
          sin gritar, y deja el verde para lo que hay que accionar. El rotulo ya
          no es antetitulo -la pantalla admite uno solo, y es el de la cabecera-. */}
      {porque && (
        <div className="mt-7 rounded-tarjeta bg-arena-claro/70 px-5 py-4">
          {/* "Para que sirve" invita a saltearlo; "por que te lo pedimos"
              contesta la objecion que el usuario de verdad tiene delante de un
              formulario que le pide datos. */}
          <p className="text-[12px] font-medium text-tinta-tenue">Por qué te lo pedimos</p>
          <div className="mt-1.5 text-[13.5px] leading-relaxed text-tinta-suave">
            {porque}
          </div>
        </div>
      )}
      <div className="mt-9">{children}</div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Paso 1 · La empresa                                                         */
/* -------------------------------------------------------------------------- */

function PasoEmpresa({
  perfil,
  onCreada,
  onGuardada,
}: {
  perfil: TenantProfile | null;
  /** Recibe el alta completa: el perfil creado mas la sesion del propietario. */
  onCreada: (alta: AltaDeEmpresa) => void;
  onGuardada: (perfil: TenantProfile) => void;
}) {
  const [nombre, setNombre] = useState(perfil?.name ?? "");
  const [dominios, setDominios] = useState((perfil?.domains ?? []).join(", "));
  const [cuit, setCuit] = useState(perfil?.cuit ?? "");
  const [rubro, setRubro] = useState(perfil?.industry ?? RUBROS[0].valor);
  const [tamano, setTamano] = useState(perfil?.size_range ?? TAMANOS[1].valor);
  const [provincia, setProvincia] = useState(perfil?.province ?? PROVINCIAS[0].valor);
  const [contacto, setContacto] = useState(perfil?.contact_name ?? "");
  const [correo, setCorreo] = useState(perfil?.contact_email ?? "");
  const [desde, setDesde] = useState(perfil?.business_hours?.[0] ?? 8);
  const [hasta, setHasta] = useState(perfil?.business_hours?.[1] ?? 20);
  const [password, setPassword] = useState("");
  const [repetida, setRepetida] = useState("");
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // La contrasena se pide una sola vez, al crear: despues de eso la cuenta ya
  // existe y se cambia desde la propia cuenta, no desde el perfil de la empresa.
  const creando = perfil === null;

  const listaDeDominios = dominios
    .split(/[\s,;]+/)
    .map((d) => d.trim())
    .filter(Boolean);

  const correoValido = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(correo.trim());

  const guardar = async () => {
    setError(null);
    if (nombre.trim().length < 2) {
      setError("Falta el nombre de la empresa.");
      return;
    }
    if (listaDeDominios.length === 0) {
      // Los errores son donde mas duele la jerga, porque el usuario ya esta
      // trabado: "dominio propio" y "cuenta propietaria" no aparecen mas.
      setError("Falta el dominio de tu correo: lo que va después de la @.");
      return;
    }
    if (creando) {
      if (!correoValido) {
        setError("Falta tu correo: es con el que vas a entrar a Tero.");
        return;
      }
      if (password.length < MINIMO_DE_CONTRASENA) {
        setError(
          `La contraseña tiene que tener al menos ${MINIMO_DE_CONTRASENA} caracteres.`,
        );
        return;
      }
      if (password !== repetida) {
        setError("Las dos contraseñas no coinciden.");
        return;
      }
    }
    setGuardando(true);
    try {
      if (creando) {
        onCreada(
          await api.crearEmpresa({
            name: nombre.trim(),
            domains: listaDeDominios,
            business_hours_start: desde,
            business_hours_end: hasta,
            cuit,
            industry: rubro,
            size_range: tamano,
            province: provincia,
            contact_name: contacto,
            contact_email: correo.trim(),
            password,
          }),
        );
      } else {
        onGuardada(
          await api.actualizarEmpresa({
            name: nombre.trim(),
            domains: listaDeDominios,
            business_hours_start: desde,
            business_hours_end: hasta,
            cuit,
            industry: rubro,
            size_range: tamano,
            province: provincia,
            contact_name: contacto,
            contact_email: correo.trim(),
          }),
        );
      }
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setGuardando(false);
    }
  };

  return (
    <Paso
      titulo="Empecemos por tu empresa"
      bajada="Con el nombre, los dominios y el horario ya podemos arrancar."
      ilustracion="empresa"
      // El ejemplo andina/andlna se queda: es la mejor pieza de texto de la
      // pantalla y es lo que hace entender para que sirve el dato. El parrafo
      // del horario baja a una linea, porque el mismo argumento ya esta dicho
      // en la ayuda del campo de horario, mas abajo.
      porque={
        <>
          <strong className="font-semibold text-tinta">Los dominios</strong> son con lo que
          Tero compara: si tu correo es <span className="dato">andina.com.ar</span> y llega
          uno desde <span className="dato">andlna.com.ar</span>, se nota. El horario le dice
          cuándo no hay nadie para verificar un pedido urgente.
        </>
      }
    >
      <div className="space-y-5">
        <Campo
          etiqueta="Nombre de la empresa"
          valor={nombre}
          onChange={setNombre}
          placeholder="Distribuidora Andina SA"
          requerido
          autoFocus
          ayuda="Como la conocen tus clientes."
        />

        <Campo
          etiqueta="Los dominios de tu correo"
          valor={dominios}
          onChange={setDominios}
          placeholder="andina.com.ar, andina.com"
          requerido
          mono
          ayuda={
            listaDeDominios.length > 0
              ? `Se van a registrar ${listaDeDominios.length}: ${listaDeDominios.join(" · ")}`
              : "Lo que va después de la @. Si hay más de uno, separalos con coma."
          }
        />

        <div className="grid gap-5 sm:grid-cols-2">
          <Campo
            etiqueta="Tu nombre"
            valor={contacto}
            onChange={setContacto}
            placeholder="Martín Bilbao"
            ayuda="Vas a ser el dueño de la cuenta."
          />
          <Campo
            etiqueta="Tu correo"
            valor={correo}
            onChange={setCorreo}
            placeholder="direccion@andina.com.ar"
            tipo="email"
            mono
            requerido={creando}
            disabled={!creando}
            ayuda={
              creando
                ? "Con esta entrás al panel."
                : "Para cambiarla, andá a Cuentas."
            }
          />
        </div>

        {/* CUIT, rubro, tamano y provincia bajan a un desplegable. No los lee
            ningun modulo del motor: son ficha administrativa, y ocupaban media
            pantalla del paso donde mas gente abandona -el CUIT, ademas, es el
            unico dato del paso que alguien puede tener que ir a buscar, y
            estaba arriba de todo-. No se pierde nada: siguen en el mismo paso,
            un clic mas abajo, y tambien estan en la pantalla Empresa. Admitir
            cuales campos no hacen falta es lo que vuelve creible que los otros
            si. */}
        {/* Esto era un `details` dibujado con contorno y esquina de tarjeta,
            y en medio de una columna de campos se leia como un boton grande:
            la unica pista de que se abria era el triangulito que pone el
            navegador, que no es el mismo en Chrome que en Safari y que ademas
            es lo primero que se pierde de vista al lado de un texto en
            negrita. Pasa a `Pliegue`, que es la pieza que el producto ya usa
            para esto -en el panel y en el detalle del correo- y que dibuja su
            propio galon, gira al abrirse y se ve hundido en lugar de
            recortado. La condicion de render, los campos y el texto son los
            mismos: lo unico que cambia es que ahora se nota que es un
            desplegable y no una accion. */}
        <Pliegue titulo="Datos de la empresa (opcional)">
          <p className="text-[12.5px] leading-relaxed text-tinta-tenue">
            No hacen falta para que Tero funcione: los podés completar después.
          </p>
          <div className="mt-4 space-y-5">
            <Campo
              etiqueta="CUIT"
              valor={cuit}
              onChange={setCuit}
              placeholder="30-71234567-4"
              mono
            />
            <div className="grid gap-5 sm:grid-cols-3">
              <Selector
                etiqueta="Rubro"
                valor={rubro}
                onChange={setRubro}
                opciones={RUBROS}
              />
              <Selector
                etiqueta="Tamaño"
                valor={tamano}
                onChange={setTamano}
                opciones={TAMANOS}
              />
              <Selector
                etiqueta="Provincia"
                valor={provincia}
                onChange={setProvincia}
                opciones={PROVINCIAS}
              />
            </div>
          </div>
        </Pliegue>

        {/* La contrasena del propietario se pide en el alta y no despues: con
            autenticacion activa, una empresa que nace sin ninguna cuenta que
            pueda entrar es una empresa inadministrable. */}
        {creando && (
          /* En Celeste Pampa y sin contorno. Es el unico bloque del paso
             que no describe a la empresa sino que crea el acceso de la
             persona, y si se pierde entre los demas la empresa nace sin
             ninguna cuenta que pueda entrar. El celeste lo despega del resto
             sin usar el ambar, que en Tero significa riesgo: no hay nada
             peligroso aca, solo algo distinto. */
          <div className="rounded-tarjeta bg-pampa-velo px-5 py-5">
            {/* Es un bloque con dos campos adentro, asi que su rotulo es un
                titulo de seccion de verdad y no un antetitulo mas. */}
            <h2 className="text-[14px]">Tu contraseña</h2>
            {/* Se borro el cuerpo "Con el correo de arriba y esta contrasena
                entras a Tero": el rotulo del bloque y la ayuda del campo "Tu
                correo" ya dicen lo mismo, y repetirlo alargaba una caja que ya
                tiene dos campos. El minimo de caracteres, que es el unico dato
                para decidir, sigue en la ayuda del campo. */}
            <div className="mt-4 grid gap-5 sm:grid-cols-2">
              <Campo
                etiqueta="Contraseña"
                valor={password}
                onChange={setPassword}
                tipo="password"
                requerido
                ayuda={`Al menos ${MINIMO_DE_CONTRASENA} caracteres.`}
              />
              <Campo
                etiqueta="Repetí la contraseña"
                valor={repetida}
                onChange={setRepetida}
                tipo="password"
                requerido
                error={
                  repetida.length > 0 && repetida !== password
                    ? "Las dos contraseñas no coinciden."
                    : undefined
                }
              />
            </div>
          </div>
        )}

        <div>
          {/* En pregunta, porque es el unico bloque del paso sin etiqueta de
              campo y se leia como un dato ya resuelto. La salida del final
              ("dejá 8 a 20") es para el que duda si alguien a veces manda a las
              7: sin ella se queda comparando y no avanza. */}
          <p className="text-[13px] font-medium">¿En qué horario trabajan?</p>
          <p className="mt-1 text-[12.5px] text-tinta-tenue">
            Un pedido urgente fuera de hora pesa distinto. Si no sabés, dejá 8 a 20.
          </p>
          {/* Los dos selectores de hora se pintan al enfocar y no al pasar el
              mouse: es lo que hacen los campos de `ui.tsx` que estan arriba en
              el mismo paso, y antes eran los dos unicos controles del alta que
              se llenaban de velo con solo pasarles por encima. */}
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <select
              value={desde}
              onChange={(event) => setDesde(Number(event.target.value))}
              aria-label="Hora de inicio"
              className="selector cifra cursor-pointer rounded-campo border border-borde bg-transparent px-3 py-2 text-[14px] outline-none hover:border-monte/35 focus:bg-lienzo transition-colors focus:border-acento focus:ring-2 focus:ring-acento-velo"
            >
              {Array.from({ length: 24 }, (_, hora) => (
                <option key={hora} value={hora}>
                  {String(hora).padStart(2, "0")}:00
                </option>
              ))}
            </select>
            <span className="text-[14px] text-tinta-tenue">a</span>
            <select
              value={hasta}
              onChange={(event) => setHasta(Number(event.target.value))}
              aria-label="Hora de fin"
              className="selector cifra cursor-pointer rounded-campo border border-borde bg-transparent px-3 py-2 text-[14px] outline-none hover:border-monte/35 focus:bg-lienzo transition-colors focus:border-acento focus:ring-2 focus:ring-acento-velo"
            >
              {Array.from({ length: 24 }, (_, hora) => hora + 1).map((hora) => (
                <option key={hora} value={hora}>
                  {String(hora).padStart(2, "0")}:00
                </option>
              ))}
            </select>
            {desde >= hasta && (
              <span className="text-[12.5px] text-critico-texto">
                La hora de inicio tiene que ser anterior a la de cierre.
              </span>
            )}
          </div>
        </div>

        {error && <Aviso texto={error} tono="error" />}

        <div className="flex items-center gap-3 border-t border-borde-suave pt-5">
          {/* El mismo disquete que el paso 5, que tambien guarda y avanza.
              Los dos pasos que escriben llevan el icono y los que solo pasan
              de pantalla -«Continuar», «Atras»- no: asi la persona sabe,
              antes de apretar, en cual de los seis queda algo escrito. */}
          <Boton
            variante="primario"
            icono="guardar"
            onClick={guardar}
            disabled={
              guardando ||
              desde >= hasta ||
              (creando &&
                (!correoValido ||
                  password.length < MINIMO_DE_CONTRASENA ||
                  password !== repetida))
            }
          >
            {guardando
              ? "Guardando..."
              : creando
                ? "Crear la empresa y seguir"
                : "Guardar y seguir"}
          </Boton>
          {/* Se saco el identificador de la empresa ("Empresa creada ·
              tenant-andina") que iba al lado del boton. Donde queda: en el
              encabezado de la pantalla Empresa, que es su ficha y donde si
              tiene sentido leerlo. Lo que se pierde es la confirmacion
              inmediata de que la empresa quedo creada, y lo compensa el propio
              asistente: al crear salta al paso 2 y la barra de arriba avanza,
              que confirma mas que un identificador que el usuario no sabe
              leer. */}
        </div>
      </div>
    </Paso>
  );
}

/* -------------------------------------------------------------------------- */
/* Paso 2 · Casillas                                                           */
/* -------------------------------------------------------------------------- */

function PasoCasillas({
  tenantId,
  onSiguiente,
  onVolver,
}: {
  tenantId: string;
  onSiguiente: () => void;
  onVolver: () => void;
}) {
  const [casillas, setCasillas] = useState<MailboxInfo[]>([]);
  const [texto, setTexto] = useState("");
  const [resultado, setResultado] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);

  const cargar = useCallback(async () => {
    try {
      setCasillas(await api.mailboxes());
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  }, [tenantId]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const importar = async () => {
    if (!texto.trim()) return;
    setTrabajando(true);
    setError(null);
    try {
      const salida = await api.importarCasillas(texto);
      setCasillas(salida.mailboxes);
      setTexto("");
      // Los "(s)" son del programador, y el caso de rechazo no decia que
      // hacer con las lineas que quedaron afuera.
      setResultado(
        `Se agregaron ${salida.created}.` +
          (salida.updated ? ` Se actualizó ${salida.updated}.` : "") +
          (salida.rejected.length
            ? ` No entendimos ${salida.rejected.length} líneas: ${salida.rejected.join(", ")}. Revisalas y volvé a pegarlas.`
            : ""),
      );
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setTrabajando(false);
    }
  };

  const marcarCritica = async (casilla: MailboxInfo) => {
    await api.actualizarCasilla(casilla.id, {
      email: casilla.email,
      display_name: casilla.display_name,
      role: casilla.role,
      is_high_value: !casilla.is_high_value,
    });
    cargar();
  };

  const eliminar = async (casilla: MailboxInfo) => {
    await api.eliminarCasilla(casilla.id);
    cargar();
  };

  return (
    <Paso
      titulo="¿Quiénes reciben el correo?"
      bajada="Las direcciones del equipo. Podés pegarlas todas juntas, una por línea."
      ilustracion="equipo"
      // El argumento arranca por el caso concreto -a compras, a pagos, a vos-
      // y la conclusion queda en media linea: la moraleja explicita repetia lo
      // que el ejemplo ya deja claro.
      porque={
        <>
          Un proveedor de verdad le escribe a{" "}
          <strong className="font-semibold text-tinta">varias personas</strong> de tu
          empresa: a compras, a pagos, a vos. Un impostor le escribe a una sola. Por eso
          conviene no cargar una sola casilla.
        </>
      }
    >
      <div className="space-y-6">
        <div className="rounded-tarjeta border border-borde-suave bg-transparent p-5">
          <Area
            etiqueta="Pegá las direcciones"
            valor={texto}
            onChange={setTexto}
            filas={5}
            mono
            placeholder={
              "Carla Bianchi <pagos@andina.com.ar>, administracion\ncompras@andina.com.ar\nMartin Bilbao <direccion@andina.com.ar>, direccion"
            }
            // "Formato libre" seguido de dos formatos con <> y comas es lo que
            // traba a alguien sin tecnico al lado: la ayuda dice primero el
            // camino minimo. El placeholder no se toca, que ensena el formato
            // mejor que cualquier explicacion.
            ayuda="Alcanza con la dirección sola; el nombre y el área son opcionales. Si una línea no se entiende, te avisamos y las demás entran igual."
          />
          <div className="mt-4 flex items-center gap-3">
            {/* El boton dice «Agregar» pero lo que hace es entrar una lista
                pegada entera, que es la misma operacion que «Importar lista»
                en la pantalla Equipo: lleva el mismo icono y no el mas, para
                que sea la misma cosa en los dos lugares. El texto no se toca,
                que es el que explica el paso. */}
            <Boton
              variante="primario"
              onClick={importar}
              disabled={trabajando || !texto.trim()}
              icono="importar"
            >
              {trabajando ? "Agregando..." : "Agregar"}
            </Boton>
            {/* El resultado de la importacion entra: es lo unico que dice
                cuantas direcciones entraron y cuales no se entendieron, y
                aparece al lado de un boton que el usuario acaba de apretar.
                Como es hijo de un contenedor flex, el navegador lo trata como
                bloque y la animacion de desplazamiento le corre igual. */}
            {resultado && (
              <span className="entra text-[12.5px] text-tinta-suave">{resultado}</span>
            )}
          </div>
        </div>

        {error && <Aviso texto={error} tono="error" />}

        {casillas.length > 0 && (
          <div className="rounded-tarjeta border border-borde-suave bg-transparent">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-borde-suave px-5 py-3.5">
              {/* "Bajo vigilancia" es justo el encuadre que el modelo de
                  privacidad del producto trabaja para evitar: los niveles de
                  visibilidad existen para que esto NO sea vigilancia, y la
                  propia pantalla se contradecia. */}
              <h2 className="text-[14.5px]">
                {casillas.length} casilla{casillas.length === 1 ? "" : "s"} cargada
                {casillas.length === 1 ? "" : "s"}
              </h2>
              <p className="text-[12px] text-tinta-tenue">
                Marcá cuáles manejan dinero o firman pagos
              </p>
            </div>
            {/* Escalera en las casillas cargadas. Cada fila se anima al
                montarse, asi que la lista entera se escalona la primera vez y
                despues entran unicamente las direcciones nuevas de cada
                importacion: es la unica confirmacion visual de que lo que se
                pego quedo cargado. La lista esta debajo del cuadro de texto y
                la importacion se dispara con un boton, nunca mientras se
                escribe, de modo que nada se mueve alrededor del cursor. */}
            <ul className="escalera divide-y divide-borde-suave">
              {casillas.map((casilla) => (
                <li
                  key={casilla.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"
                >
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2 text-[14px]">
                      <span className="font-medium">
                        {casilla.display_name || casilla.email}
                      </span>
                      {casilla.display_name && (
                        <span className="dato text-tinta-tenue">{casilla.email}</span>
                      )}
                      {/* "Maneja pagos" es un atributo permanente de la
                          casilla, no una alerta: va en Monte. El ambar queda
                          para lo que de verdad esta fuera de lugar.
                          Se dejo de llamar "critica" porque la palabra ya
                          nombra el nivel de riesgo mas alto en la bandeja, y
                          "Carla Gimenez critica" se podia leer como que la
                          casilla esta comprometida. La sigla BEC sale del
                          tooltip y queda su definicion. */}
                      {/* La pastilla dice "pagos", igual que en Equipo y que
                          en Contexto. Aca decia "maneja pagos": el mismo
                          atributo con dos nombres segun la pantalla. */}
                      {casilla.is_high_value && <Etiqueta tono="acento">pagos</Etiqueta>}
                      {/* En Celeste Pampa y no en ambar. Que una casilla este
                          fuera de los dominios declarados es un atributo de la
                          direccion, no un veredicto sobre un correo: clasifica
                          sin opinar, y es justo lo que el celeste nombra. El
                          ambar es el segundo escalon de la escala de riesgo, y
                          una pantalla de alta donde el usuario acaba de pegar
                          sus propias direcciones no es donde hay que gastarlo:
                          si suena aca, suena mas flojo en la bandeja. */}
                      {casilla.domain_outside_tenant && (
                        <Etiqueta tono="dato">fuera de tu dominio</Etiqueta>
                      )}
                    </p>
                    <p className="mt-0.5 text-[12.5px] text-tinta-tenue">{etiquetaDeArea(casilla.role)}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <Boton
                      tamano="chico"
                      onClick={() => marcarCritica(casilla)}
                      title="Son las casillas que un estafador apunta primero: las que pueden pagar o cambiar un CBU."
                    >
                      {casilla.is_high_value ? "Desmarcar" : "Marcar"}
                    </Boton>
                    <Boton tamano="chico" variante="sutil" onClick={() => eliminar(casilla)}>
                      Quitar
                    </Boton>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex items-center gap-2 border-t border-borde-suave pt-5">
          <Boton variante="sutil" onClick={onVolver}>
            Atrás
          </Boton>
          <Boton variante="primario" onClick={onSiguiente} disabled={casillas.length === 0}>
            Continuar
          </Boton>
          {casillas.length === 0 && (
            <span className="text-[12.5px] text-tinta-tenue">
              Cargá al menos una casilla para seguir.
            </span>
          )}
        </div>
      </div>
    </Paso>
  );
}

/* -------------------------------------------------------------------------- */
/* Paso 3 · Contexto                                                           */
/* -------------------------------------------------------------------------- */

function PasoContexto({
  tenantId,
  onSiguiente,
  onVolver,
}: {
  tenantId: string;
  onSiguiente: () => void;
  onVolver: () => void;
}) {
  const [contrapartes, setContrapartes] = useState<Contraparte[]>([]);
  const [sugerencias, setSugerencias] = useState<SugerenciaDeContraparte[]>([]);
  const [nombre, setNombre] = useState("");
  const [dominio, setDominio] = useState("");
  const [tipo, setTipo] = useState<TipoDeContraparte>("proveedor");
  const [pagos, setPagos] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(true);

  const cargar = useCallback(async () => {
    try {
      const [lista, sugeridas] = await Promise.all([
        api.contrapartes(),
        api.sugerenciasDeContraparte().catch(() => []),
      ]);
      setContrapartes(lista);
      setSugerencias(sugeridas);
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setCargando(false);
    }
  }, [tenantId]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const agregar = async (datos: {
    name: string;
    domain: string;
    email?: string;
    kind: TipoDeContraparte;
    handles_payments: boolean;
  }) => {
    setError(null);
    try {
      await api.crearContraparte(datos);
      setNombre("");
      setDominio("");
      cargar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  return (
    <Paso
      titulo="¿Con quién trabajás?"
      bajada="Tus proveedores, tus clientes de siempre, el banco, ARCA. Con los que te mandan facturas o cobran plata alcanza."
      ilustracion="contrapartes"
      // El ejemplo quimica/quimlca y los "tres meses" son los dos argumentos
      // que hacen cargar la lista, asi que se conservan; lo que sale es el
      // andamiaje que los unia en dos parrafos.
      porque={
        <>
          Si alguien se hace pasar por tu proveedor Química del Sur escribiendo desde{" "}
          <span className="dato">quimlcadelsur.com.ar</span>, Tero lo nota sólo si antes
          supo que el bueno es <span className="dato">quimicadelsur.com.ar</span>. Sin
          cargar nada tarda unos{" "}
          <strong className="font-semibold text-tinta">tres meses</strong> en aprenderlo
          solo.
        </>
      }
    >
      {cargando ? (
        <Cargando />
      ) : (
        <div className="space-y-6">
          {sugerencias.length > 0 && (
            /* Celeste Pampa: lo que trae este bloque son volumenes observados
               -cuantos correos mando cada dominio-, dato neutro que clasifica
               sin opinar. En verde se leia como una recomendacion del sistema. */
            <div className="rounded-tarjeta bg-pampa-velo p-5">
              <h2 className="text-[14.5px]">Estos ya te escriben</h2>
              <p className="mt-1 text-[13px] leading-relaxed text-tinta-suave">
                Salen del correo que ya entró. Marcá los que son proveedores o clientes
                tuyos de verdad.
              </p>
              <ul className="mt-4 space-y-2">
                {sugerencias.slice(0, 8).map((sugerencia) => (
                  <li
                    key={sugerencia.domain}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-campo border border-borde-suave bg-transparent px-3.5 py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="text-[14px] font-medium">{sugerencia.name}</p>
                      <p className="dato mt-0.5 text-tinta-tenue">
                        {sugerencia.domain} · {sugerencia.messages} correos
                      </p>
                    </div>
                    <Boton
                      tamano="chico"
                      onClick={() =>
                        agregar({
                          name: sugerencia.name,
                          domain: sugerencia.domain,
                          email: sugerencia.email,
                          kind: "proveedor",
                          handles_payments: true,
                        })
                      }
                    >
                      Sí, lo conozco
                    </Boton>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="rounded-tarjeta border border-borde-suave bg-transparent p-5">
            <h2 className="text-[14.5px]">Agregar uno a mano</h2>
            <div className="mt-4 grid gap-5 sm:grid-cols-2">
              <Campo
                etiqueta="Nombre de la empresa"
                valor={nombre}
                onChange={setNombre}
                placeholder="Química del Sur SA"
              />
              {/* La ayuda nueva resuelve el "no se la respuesta": nadie tiene a
                  mano la lista de dominios de sus proveedores, pero todos
                  tienen un correo de cada uno en la bandeja. El backend ya
                  acepta las dos formas -mas abajo se parte por la @-, asi que
                  decirlo convierte una tarea imposible en copiar y pegar. */}
              <Campo
                etiqueta="Su dominio o su correo"
                valor={dominio}
                onChange={setDominio}
                placeholder="quimicadelsur.com.ar"
                mono
                ayuda="Podés pegar la dirección de un contacto suyo: nos quedamos con lo que va después de la @."
              />
            </div>
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <Selector etiqueta="Qué es" valor={tipo} onChange={setTipo} opciones={OPCIONES_DE_TIPO} />
              <div className="flex items-end pb-1">
                <Interruptor
                  etiqueta="Le pagás o te paga"
                  descripcion="Un pedido de cambio de CBU en nombre de ellos se mira con más atención."
                  activo={pagos}
                  onChange={setPagos}
                />
              </div>
            </div>
            <div className="mt-4">
              <Boton
                onClick={() =>
                  agregar({
                    name: nombre || dominio,
                    domain: dominio.includes("@") ? "" : dominio,
                    email: dominio.includes("@") ? dominio : "",
                    kind: tipo,
                    handles_payments: pagos,
                  })
                }
                disabled={!dominio.trim()}
                icono="mas"
              >
                Agregar
              </Boton>
            </div>
          </div>

          {error && <Aviso texto={error} tono="error" />}

          {contrapartes.length > 0 && (
            <div className="rounded-tarjeta border border-borde-suave bg-transparent">
              <div className="border-b border-borde-suave px-5 py-3.5">
                {/* "Contraparte" sale de la interfaz del alta: el usuario no
                    sabe que es, y en el encabezado de la lista que el acaba de
                    armar no hace falta volver a nombrarlas. */}
                <h2 className="text-[14.5px]">
                  {contrapartes.length} cargada{contrapartes.length === 1 ? "" : "s"}
                </h2>
              </div>
              {/* Escalera en los cargados: lo mismo que en el paso anterior.
                  Entra la lista completa al llegar al paso, y despues cada
                  proveedor que se agrega -a mano o aceptando una sugerencia-
                  entra solo. El formulario de alta esta arriba de esta lista,
                  asi que la fila nueva aparece debajo y no empuja lo que la
                  persona estaba mirando. */}
              <ul className="escalera divide-y divide-borde-suave">
                {contrapartes.map((fila) => (
                  <li
                    key={fila.id}
                    className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"
                  >
                    <div className="min-w-0">
                      <p className="flex flex-wrap items-center gap-2 text-[14px]">
                        <span className="font-medium">{fila.name}</span>
                        {/* El tipo de contraparte clasifica sin opinar: Celeste
                            Pampa. "Pagos" es un dato declarado de la relacion,
                            no una alerta: Monte. */}
                        <Etiqueta tono="dato">{etiquetaDeTipo(fila.kind)}</Etiqueta>
                        {fila.handles_payments && <Etiqueta tono="acento">pagos</Etiqueta>}
                      </p>
                      <p className="dato mt-0.5 text-tinta-tenue">{fila.domain}</p>
                    </div>
                    <Boton
                      tamano="chico"
                      variante="sutil"
                      onClick={async () => {
                        await api.eliminarContraparte(fila.id);
                        cargar();
                      }}
                    >
                      Quitar
                    </Boton>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="flex items-center gap-2 border-t border-borde-suave pt-5">
            <Boton variante="sutil" onClick={onVolver}>
              Atrás
            </Boton>
            <Boton variante="primario" onClick={onSiguiente}>
              Continuar
            </Boton>
            {contrapartes.length === 0 && (
              <span className="text-[12.5px] text-tinta-tenue">
                Podés completarlo después, desde Contexto.
              </span>
            )}
          </div>
        </div>
      )}
    </Paso>
  );
}

/* -------------------------------------------------------------------------- */
/* Paso 4 · Conector                                                           */
/* -------------------------------------------------------------------------- */

function PasoConector({
  tenantId,
  onSiguiente,
  onVolver,
}: {
  tenantId: string;
  onSiguiente: () => void;
  onVolver: () => void;
}) {
  const [origen, setOrigen] = useState<ProveedorDeCorreo | "synthetic">("gmail");
  const real = origen === "synthetic" ? null : origen;
  const nombre = origen === "outlook" ? "Outlook" : "Gmail";
  const empresa = origen === "outlook" ? "Microsoft" : "Google";
  const [casilla, setCasilla] = useState("");
  const [guardado, setGuardado] = useState<string | null>(null);
  // ReactNode y no string: el error de credencial del servidor lleva adentro un
  // desplegable "Para el tecnico" con el nombre exacto del archivo.
  const [error, setError] = useState<React.ReactNode>(null);
  const [conectando, setConectando] = useState(false);

  const declarar = async () => {
    setError(null);
    try {
      await api.declararConector(origen, casilla);
      // El estado interno del conector no se muestra: no le dice nada a quien
      // acaba de guardar, y lo que si necesita saber es que puede seguir y
      // conectar despues.
      setGuardado(
        real
          ? `Guardado. Cuando quieras, conectás ${nombre} desde acá o desde Ajustes.`
          : "Guardado.",
      );
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  const conectar = async () => {
    if (!real) return;
    setConectando(true);
    setError(null);
    try {
      // Se anota primero: la pantalla de consentimiento es del proveedor y el
      // usuario puede cerrarla. Que la eleccion sobreviva a eso es lo que
      // permite retomar.
      await api.declararConector(real, casilla.trim().toLowerCase());
      const { authorization_url } = await api.iniciarOAuth(real, {
        account: casilla.trim().toLowerCase(),
        return_to: "onboarding",
      });
      window.location.href = authorization_url;
    } catch (excepcion) {
      setConectando(false);
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    }
  };

  // Vuelta del consentimiento, que redirige a /onboarding?gmail=... (Google)
  // o /onboarding?outlook=... (Microsoft).
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const proveedor: ProveedorDeCorreo | null = params.has("gmail")
      ? "gmail"
      : params.has("outlook")
        ? "outlook"
        : null;
    if (!proveedor) return;
    const resultado = params.get(proveedor);
    const etiqueta = proveedor === "outlook" ? "Outlook" : "Gmail";
    setOrigen(proveedor);
    if (resultado === "ok") {
      const cuenta = params.get("cuenta") || "";
      setGuardado(
        `Listo, ${etiqueta} quedó conectado${cuenta ? ` para ${cuenta}` : ""}. Ya empezó a entrar tu correo.`,
      );
    } else {
      // El error de la credencial del servidor es el peor de los dos: le pedia
      // al dueno de una PyME que leyera un README. Lo unico accionable para el
      // es saber que esto no lo arregla el; el nombre exacto del archivo sigue
      // estando, un clic mas abajo, para quien instalo Tero.
      setError(
        params.get("motivo") === "configuracion_incompleta" ? (
          <>
            Falta una credencial de {proveedor === "outlook" ? "Microsoft" : "Google"} del
            lado del servidor. Esto lo tiene que resolver quien instaló Tero.
            <details className="mt-1.5">
              <summary className="cursor-pointer opacity-80 transition-opacity hover:opacity-100 rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">Para el técnico</summary>
              <p className="mt-1 opacity-80">
                {proveedor === "outlook" ? (
                  <>
                    <span className="dato">AP_MS_CLIENT_ID</span> y{" "}
                    <span className="dato">AP_MS_CLIENT_SECRET</span>: la aplicación
                    registrada en Microsoft Entra ID.
                  </>
                ) : (
                  <>
                    <span className="dato">credentials_web.json</span>. Está explicado en
                    el README.
                  </>
                )}
              </p>
            </details>
          </>
        ) : (
          `No pudimos conectar con ${etiqueta}. Probá de nuevo, o seguí y conectalo después.`
        ),
      );
    }
    window.history.replaceState({}, "", window.location.pathname);
  }, []);

  return (
    <Paso
      titulo="Conectá tu correo"
      // "Sin tocar los registros MX" decia lo correcto -no hay que tocar nada
      // de lo que ya tenes, y no hace falta un tecnico- de una manera que solo
      // entiende quien ya lo sabia. El beneficio se conserva entero, dicho
      // como beneficio: es la frase que decide si el usuario cree que necesita
      // llamar a alguien para seguir.
      bajada="Tero lee el correo que ya te llega. No hay que instalar ni cambiar nada: se conecta a Gmail o a Outlook y listo."
      ilustracion="conector"
      porque={
        <>
          Tero pide{" "}
          <strong className="font-semibold text-tinta">permiso de sólo lectura</strong>: no
          puede responder, ni borrar, ni mover nada. Lo vas a ver escrito en la pantalla de{" "}
          {empresa} cuando autorices.
          {/* La justificacion de diseno de las dos acciones deliberadas no se
              pierde: baja integra aca, para el tecnico que la quiera leer.
              Arriba queda lo que el usuario necesita saber antes de hacer clic
              en la pantalla de consentimiento, mas el anclaje de que lo va a
              poder verificar el mismo. */}
          <details className="mt-3">
            <summary className="cursor-pointer text-[12.5px] text-tinta-tenue transition-colors hover:text-tinta-suave rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
              Para el técnico
            </summary>
            <p className="mt-1.5 text-[12.5px] leading-relaxed text-tinta-tenue">
              El alcance que se pide es <span className="dato">gmail.readonly</span> en
              Google y <span className="dato">Mail.Read</span> en Microsoft. En Gmail,
              escribir etiquetas sobre la casilla real exige dos acciones deliberadas
              (poner <span className="dato">AP_GMAIL_ENABLE_LABELS</span> en true y volver
              a autorizar), porque una escritura en la casilla de una persona no debe poder
              ocurrir por un valor de configuración olvidado.
            </p>
          </details>
        </>
      }
    >
      <div className="space-y-6">
        <Opciones
          columnas={3}
          valor={origen}
          onChange={setOrigen}
          opciones={[
            {
              valor: "gmail",
              titulo: "Gmail / Google Workspace",
              // La aclaracion "no puede modificar nada en tu casilla" se borro
              // de la descripcion: el detalle de la tarjeta y el bloque de
              // arriba ya dicen que es solo lectura.
              descripcion: "Tero trae los correos nuevos a medida que llegan.",
              // El alcance literal gmail.readonly se conserva en el
              // desplegable "Para el tecnico" del bloque de arriba.
              detalle: "sólo lectura",
            },
            {
              valor: "outlook",
              titulo: "Outlook / Microsoft 365",
              descripcion:
                "Cuentas de Microsoft 365 o de Outlook. Tero trae los correos nuevos a medida que llegan.",
              detalle: "sólo lectura",
            },
            {
              // Esta opcion esta dibujada como una de tres alternativas
              // simetricas, pero quien la elige no la puede completar solo:
              // los correos de ejemplo se generan corriendo "make seed" en una
              // terminal. Arreglarlo de verdad es producto, no texto; el
              // detalle es la advertencia minima honesta que se puede dar sin
              // tocar logica, para que nadie quede trabado sin saber por que.
              valor: "synthetic",
              titulo: "Probar con correos de ejemplo",
              descripcion:
                "Correos inventados con ataques de ejemplo, para probar antes de conectar el tuyo.",
              detalle: "necesita un técnico",
            },
          ]}
        />

        {real ? (
          <div className="space-y-5 rounded-tarjeta border border-borde-suave bg-transparent p-5">
            <Campo
              etiqueta="¿Qué casilla conectamos?"
              valor={casilla}
              onChange={setCasilla}
              placeholder="pagos@andina.com.ar"
              mono
              ayuda={`Evita que autorices la cuenta equivocada si tenés varias sesiones de ${empresa} abiertas.`}
            />
            {/* Decir de antemano que va a pasar al salir del producto es lo que
                evita el abandono por susto. El texto anterior ya lo hacia: lo
                que cambia es el registro ("consentimiento", "se aprueba", "el
                alta se puede retomar"). */}
            <div className="border-t border-borde-suave pt-5">
              <p className="text-[13px] font-medium">Qué va a pasar</p>
              <p className="mt-1.5 text-[13px] leading-relaxed text-tinta-suave">
                Vas a una pantalla de {empresa}, aprobás el acceso de lectura y volvés solo a
                este paso. Si cerrás la ventana no pasa nada: tu empresa ya está guardada.
              </p>
              {real === "gmail" && (
                <details className="mt-3">
                  <summary className="cursor-pointer text-[12.5px] text-tinta-tenue transition-colors hover:text-tinta-suave rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
                    Para el técnico
                  </summary>
                  <pre className="dato mt-2 overflow-x-auto rounded-dato bg-panel-alto p-3.5 leading-relaxed text-tinta-suave">
                    make setup-gmail{"\n"}make gmail-auth{"  "}# una vez por casilla{"\n"}make
                    gmail-sync{"  "}# ingesta incremental
                  </pre>
                </details>
              )}
            </div>
            {/* El aviso de guardado entra: es la respuesta a "Guardar y
                conectar despues" y, sobre todo, es como vuelve el usuario de
                la pantalla de Google -la pagina se recarga entera y el aviso
                de que Gmail quedo conectado tiene que encontrarse solo-. El
                error de al lado no se anima: es Rojo Tero. */}
            {guardado && (
              <div className="entra">
                <Aviso texto={guardado} tono="exito" />
              </div>
            )}
            {error && <Aviso texto={error} tono="error" />}
            <div className="flex flex-wrap gap-2">
              {/* El sobre, igual que en Ajustes: es el mismo boton del mismo
                  conector, en el paso del alta en lugar de la pantalla de
                  configuracion. */}
              <Boton
                variante="primario"
                onClick={conectar}
                disabled={!casilla.trim() || conectando}
                icono="correo"
              >
                {conectando ? `Abriendo ${empresa}...` : `Conectar ${nombre}`}
              </Boton>
              <Boton variante="sutil" onClick={declarar} disabled={!casilla.trim()}>
                Guardar y conectar después
              </Boton>
            </div>
          </div>
        ) : (
          <div className="rounded-tarjeta border border-borde-suave bg-transparent p-5">
            {/* Arriba queda la advertencia honesta de que esto lo hace un
                tecnico. "Verdad de referencia" y "las metricas del informe" no
                se pierden: bajan al desplegable, donde el lector tecnico las
                encuentra igual. */}
            <p className="text-[13.5px] leading-relaxed text-tinta-suave">
              Los genera un técnico desde la terminal: noventa días de correo de una
              empresa inventada, con veinticuatro ataques mezclados.
            </p>
            <details className="mt-3">
              <summary className="cursor-pointer text-[12.5px] text-tinta-tenue transition-colors hover:text-tinta-suave rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
                Para el técnico
              </summary>
              <pre className="dato mt-2 overflow-x-auto rounded-dato bg-panel-alto p-3.5 leading-relaxed text-tinta-suave">
                make seed
              </pre>
              <p className="mt-2 text-[12.5px] leading-relaxed text-tinta-tenue">
                Es el mismo conjunto sobre el que se midieron las métricas del informe:
                veinticuatro escenarios con verdad de referencia y correos legítimos de
                control.
              </p>
            </details>
            {/* Misma razon que en la rama de Gmail: confirma una eleccion que
                se acaba de guardar y no existia un segundo antes. */}
            {guardado && (
              <div className="entra mt-4">
                <Aviso texto={guardado} tono="exito" />
              </div>
            )}
            <div className="mt-4">
              <Boton onClick={declarar} icono="guardar">
                Guardar esta elección
              </Boton>
            </div>
          </div>
        )}

        <div className="flex items-center gap-2 border-t border-borde-suave pt-5">
          <Boton variante="sutil" onClick={onVolver}>
            Atrás
          </Boton>
          <Boton variante="primario" onClick={onSiguiente}>
            Continuar
          </Boton>
        </div>
      </div>
    </Paso>
  );
}

/* -------------------------------------------------------------------------- */
/* Paso 5 · Sensibilidad                                                       */
/* -------------------------------------------------------------------------- */

function PasoSensibilidad({
  perfil,
  onGuardada,
  onVolver,
}: {
  perfil: TenantProfile;
  onGuardada: (perfil: TenantProfile) => void;
  onVolver: () => void;
}) {
  const [sensibilidad, setSensibilidad] = useState<Sensibilidad>(
    perfil.sensitivity === "personalizado" ? "equilibrado" : perfil.sensitivity,
  );
  const [politica, setPolitica] = useState(perfil.bank_changes_by_email);
  const [nota, setNota] = useState(perfil.payment_verification_note);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const guardar = async () => {
    setGuardando(true);
    setError(null);
    try {
      onGuardada(
        await api.actualizarEmpresa({
          sensitivity: sensibilidad,
          bank_changes_by_email: politica,
          payment_verification_note: nota,
        }),
      );
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
    } finally {
      setGuardando(false);
    }
  };

  return (
    <Paso
      titulo="¿Cuánto querés que te avisemos?"
      // Este es el paso mejor escrito del alta y dos de los cinco
      // participantes de la prueba lo elogiaron textualmente, asi que los
      // cambios son minimos. "Elegi de que lado preferis equivocarte" no se
      // toca. Lo unico que sale de la bajada es "toda deteccion tiene un
      // compromiso", que enuncia la tesis antes del planteo.
      bajada="Avisar de más molesta; avisar de menos deja pasar un fraude. Elegí de qué lado preferís equivocarte."
      ilustracion="sensibilidad"
      // Lo que se pierde aca son los "tres umbrales sobre el puntaje de 0 a
      // 100": el texto explicaba el mecanismo que el mismo decia que no hacia
      // falta entender. Esta escrito completo y mejor en Ajustes -> "Ajuste
      // fino", que es donde se usa y donde ademas esta la escala dibujada.
      porque={
        <>
          Para la mayoría alcanza con elegir una de estas tres. Se afina después desde
          Ajustes.
        </>
      }
    >
      <div className="space-y-6">
        <Opciones
          columnas={3}
          valor={sensibilidad}
          onChange={setSensibilidad}
          // Los umbrales numericos salen de las tarjetas del alta: no
          // significan nada para quien recien se da de alta y competian con la
          // descripcion, que es lo que hay que leer. Donde quedan: en Ajustes,
          // en estas mismas tres tarjetas, al lado de la escala dibujada y de
          // los deslizadores, que es donde hay contexto para leerlos. En
          // "Equilibrado" el numero se reemplaza por la senal que el usuario
          // esta buscando.
          opciones={[
            {
              valor: "conservador",
              titulo: "Conservador",
              descripcion:
                "Avisa sólo cuando está muy seguro. Casi no te interrumpe, pero algo se le puede escapar.",
            },
            {
              valor: "equilibrado",
              titulo: "Equilibrado",
              // "Es el recomendado para empezar" salio: lo dice el detalle.
              descripcion: "El punto que mejor funcionó en nuestras pruebas.",
              detalle: "recomendado",
            },
            {
              valor: "estricto",
              titulo: "Estricto",
              descripcion:
                "Ante la duda, te avisa. Conviene si manejás pagos grandes o si ya te pasó algo.",
            },
          ]}
        />

        <div className="rounded-tarjeta border border-borde-suave bg-transparent p-5">
          {/* "Politica interna" suena a que hay que tener un documento
              escrito, y la mayoria de estas PyMEs no lo tiene: se traban
              pensando que no califican para contestar. Y el cuerpo ahora
              muestra la frase que la respuesta produce, que es lo que hace que
              se conteste bien. */}
          <h2 className="text-[14.5px]">Cómo se verifican los pagos en tu empresa</h2>
          <p className="mt-1.5 text-[13px] leading-relaxed text-tinta-suave">
            Lo que pongas acá se usa para escribir la alerta: cuando llegue un pedido que
            va contra esto, la alerta lo va a decir con todas las letras.
          </p>
          <div className="mt-4 space-y-4">
            <Interruptor
              etiqueta="¿Aceptan cambios de CBU por correo?"
              descripcion="Si decís que no, todo pedido de cambio de CBU por correo queda marcado."
              activo={politica}
              onChange={setPolitica}
            />
            <Area
              etiqueta="¿Cómo verifican un cambio de CBU?"
              valor={nota}
              onChange={setNota}
              filas={3}
              placeholder="Llamar al telefono que figura en el legajo del proveedor, nunca al que viene en el correo. Confirmar con el responsable de compras."
              ayuda="Tu gente lo va a leer dentro de la alerta, en el momento de la duda. Poné una instrucción concreta, no «verificar por otro canal»."
            />
          </div>
        </div>

        {error && <Aviso texto={error} tono="error" />}

        <div className="flex items-center gap-2 border-t border-borde-suave pt-5">
          <Boton variante="sutil" onClick={onVolver}>
            Atrás
          </Boton>
          {/* Guarda y ademas avanza. El disquete esta por lo primero: es lo
              que la persona quiere confirmar antes de irse del paso. «Atras»,
              al lado, va sin icono: es navegacion. */}
          <Boton
            variante="primario"
            onClick={guardar}
            disabled={guardando}
            icono="guardar"
          >
            {guardando ? "Guardando..." : "Guardar y seguir"}
          </Boton>
        </div>
      </div>
    </Paso>
  );
}

/* -------------------------------------------------------------------------- */
/* Paso 6 · Privacidad y cierre                                                */
/* -------------------------------------------------------------------------- */

function PasoPrivacidad({
  perfil,
  onTerminar,
  onVolver,
}: {
  perfil: TenantProfile;
  onTerminar: () => void;
  onVolver: () => void;
}) {
  const [responsable, setResponsable] = useState(
    perfil.data_owner_email || perfil.contact_email,
  );
  const [conservacion, setConservacion] = useState(String(perfil.retention_days));
  const [aviso, setAviso] = useState(perfil.notify_email || perfil.contact_email);
  const [aceptado, setAceptado] = useState(perfil.accepted_terms_at !== null);
  const [trabajando, setTrabajando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const terminar = async () => {
    setTrabajando(true);
    setError(null);
    try {
      await api.actualizarEmpresa({
        data_owner_email: responsable,
        retention_days: Number(conservacion) || 180,
        notify_email: aviso,
        accept_terms: aceptado,
      });
      onTerminar();
    } catch (excepcion) {
      setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
      setTrabajando(false);
    }
  };

  const pendientes = perfil.onboarding.checklist.filter((c) => !c.done);

  return (
    <Paso
      titulo="Lo último: privacidad"
      bajada="En el correo que analizamos hay datos de otras personas. Esto es lo que hacemos con ellos."
      ilustracion="datos-personales"
    >
      {/* Orden invertido respecto de antes: primero que se pide y que se
          firma, y recien despues como funciona la anonimizacion. El usuario
          esta a un clic de terminar; lo que necesita saber es que firma, no
          como esta implementado. Las cuatro vinetas no se pierden: bajan al
          desplegable del final, completas. */}
      <div className="space-y-6">
        <div className="grid gap-5 sm:grid-cols-2">
          {/* "La figura que la Ley 25.326 espera" podia hacer creer que hay que
              designar formalmente a alguien antes de poder seguir. La ayuda da
              la salida real y la referencia a la ley se conserva. */}
          <Campo
            etiqueta="¿A quién le reclaman si alguien pregunta por sus datos?"
            valor={responsable}
            onChange={setResponsable}
            placeholder="legales@andina.com.ar"
            tipo="email"
            mono
            ayuda="La Ley 25.326 pide que haya alguien a quien dirigirse. Si no tenés legales, poné tu correo."
          />
          {/* El campo viene precargado en 180 y no habia ninguna pista de que
              ese fuera un numero razonable: decirlo saca de encima una
              decision que el usuario no esta en condiciones de tomar. */}
          <Campo
            etiqueta="¿Cuántos días guardamos los correos?"
            valor={conservacion}
            onChange={setConservacion}
            tipo="number"
            ayuda="Después de ese plazo los borramos. 180 días es lo habitual."
          />
        </div>

        <Campo
          etiqueta="¿Adónde te mandamos los avisos?"
          valor={aviso}
          onChange={setAviso}
          placeholder="seguridad@andina.com.ar"
          tipo="email"
          mono
          ayuda="Ahí te llegan las alertas graves y el resumen semanal."
        />

        <label className="flex cursor-pointer items-start gap-3 rounded-tarjeta border border-borde-suave bg-transparent p-5">
          <input
            type="checkbox"
            checked={aceptado}
            onChange={(event) => setAceptado(event.target.checked)}
            className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-monte)]"
          />
          {/* Es una declaracion legal: no se simplifica el fondo. Solo "tiene
              facultad para" -> "puede" y "conforme a" -> "como pide". */}
          <span className="text-[13.5px] leading-relaxed text-tinta-suave">
            Confirmo que la empresa puede someter su correo a este análisis y que va a
            informarle a su personal, como pide la Ley 25.326 de Protección de los Datos
            Personales.
          </span>
        </label>

        {/* Arena: este bloque no se completa, se lee. Que tenga superficie
            calida en lugar de la del papel lo separa de los campos de arriba
            sin necesidad de un borde mas fuerte. */}
        <div className="rounded-tarjeta bg-arena-claro/70 p-5">
          <details>
            <summary className="cursor-pointer text-[14.5px] transition-colors hover:text-tinta-suave rounded-[6px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento">
              Cómo cuidamos los datos
            </summary>
            <ul className="mt-3.5 space-y-2.5 text-[13.5px] leading-relaxed text-tinta-suave">
              {[
                "Antes de analizar nada, buscamos los datos personales (CBU, CUIT, tarjetas, teléfonos, nombres) y los tapamos.",
                "En lugar de borrarlos, los reemplazamos por una etiqueta: un CBU se convierte en [CBU_1]. Así Tero sigue sabiendo que el correo pedía un CBU, sin saber cuál era.",
                "La tabla que relaciona cada etiqueta con su valor real se guarda cifrada con una clave que es sólo de tu empresa. No existe una llave maestra que abra los correos de todos los clientes.",
                "El texto original nunca sale de acá. Si alguna vez hace falta una segunda opinión de una IA externa, lo que viaja es el texto ya tapado, nada más.",
              ].map((linea) => (
                <li key={linea} className="flex gap-2.5">
                  <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-tinta-tenue" />
                  <span>{linea}</span>
                </li>
              ))}
            </ul>
          </details>
          {/* Esta linea queda a la vista y fuera del desplegable: es una
              invitacion a verificar, y la verificabilidad es lo que hace
              creible todo lo anterior. */}
          <p className="mt-4 text-[12.5px] leading-relaxed text-tinta-tenue">
            En la pantalla Privacidad podés ver cualquier correo con el original y la
            versión tapada, uno al lado del otro.
          </p>
        </div>

        {pendientes.length > 0 && (
          /* Celeste Pampa y sin contorno. Es el recuento de lo que quedo sin
             completar, y es el bloque de todo el alta donde mas tienta el
             ambar: no va, porque nada de esto esta mal ni hay que atenderlo
             -el paso siguiente dice que se puede terminar igual- y el ambar
             tiene que seguir significando una sola cosa. El celeste lo separa
             del papel de los campos de arriba y del arena de la ayuda, que es
             el contraste que hace falta. Antes iba en panel-alto, que es la
             superficie hundida de los pies de tarjeta y de las celdas, no la
             de un bloque que se lee solo. */
          <div className="rounded-tarjeta bg-pampa-velo p-5">
            {/* Las etiquetas y los detalles de cada pendiente vienen del
                backend (routes_org.py): son texto, pero viven fuera de esta
                pantalla y los comparte otra vista, asi que no se tocan desde
                aca. Queda marcado para coordinar. */}
            <h2 className="text-[14.5px]">Te quedaron cosas pendientes</h2>
            <p className="mt-1.5 text-[13px] text-tinta-tenue">
              Podés terminar igual y completarlas después.
            </p>
            <ul className="mt-3 space-y-1.5">
              {pendientes.map((item) => (
                <li key={item.key} className="flex gap-2.5 text-[13px]">
                  <span className="text-tinta-tenue" aria-hidden>
                    ○
                  </span>
                  <span>
                    <span className="font-medium">{item.label}</span>{" "}
                    <span className="text-tinta-tenue">· {item.detail}</span>
                    {item.optional && <span className="text-tinta-tenue"> (opcional)</span>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {error && <Aviso texto={error} tono="error" />}

        <div className="flex items-center gap-2 border-t border-borde-suave pt-5">
          <Boton variante="sutil" onClick={onVolver}>
            Atrás
          </Boton>
          <Boton
            variante="primario"
            onClick={terminar}
            disabled={trabajando || !aceptado}
          >
            {trabajando ? "Terminando..." : "Terminar"}
          </Boton>
          {!aceptado && (
            <span className="text-[12.5px] text-tinta-tenue">
              Falta tildar la confirmación de más arriba.
            </span>
          )}
        </div>
      </div>
    </Paso>
  );
}

/* -------------------------------------------------------------------------- */
/* Asistente                                                                   */
/* -------------------------------------------------------------------------- */

/** La espera va centrada en la pagina: suelta arriba parecia un error de carga. */
function Preparando() {
  return (
    <div className="grid min-h-screen place-items-center">
      <Cargando texto="Preparando todo..." />
    </div>
  );
}

function Asistente() {
  const router = useRouter();
  const parametros = useSearchParams();
  const { tenantId, recargar, entrar, loading } = useSesion();

  const empezarNueva = parametros.get("nueva") === "1";
  const [empresa, setEmpresa] = useState<TenantProfile | null>(null);
  const [paso, setPaso] = useState(1);
  const [listo, setListo] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Se retoma el alta de la empresa activa salvo que se haya pedido una nueva.
  useEffect(() => {
    let cancelado = false;
    async function preparar() {
      if (loading) return;
      if (empezarNueva || !tenantId) {
        setListo(true);
        return;
      }
      try {
        const perfil = await api.empresa();
        if (cancelado) return;
        setEmpresa(perfil);
        setPaso(Math.min(Math.max(perfil.onboarding.step || 1, 1), PASOS.length));
      } catch (excepcion) {
        if (!cancelado) {
          setError(excepcion instanceof Error ? excepcion.message : "Error desconocido");
        }
      } finally {
        if (!cancelado) setListo(true);
      }
    }
    preparar();
    return () => {
      cancelado = true;
    };
  }, [tenantId, empezarNueva, loading]);

  const refrescarPerfil = useCallback(async () => {
    if (!empresa) return;
    try {
      setEmpresa(await api.empresa());
    } catch {
      /* el perfil en pantalla sigue siendo el ultimo bueno */
    }
  }, [empresa]);

  const irA = useCallback(
    async (numero: number) => {
      setPaso(numero);
      if (empresa) {
        api.avanzarOnboarding({ step: numero }).catch(() => {
          /* el avance es una comodidad: si no se guarda, no se pierde el alta */
        });
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [empresa],
  );

  const alCrear = async (alta: AltaDeEmpresa) => {
    setEmpresa(alta.perfil);
    // El alta devuelve la sesion del propietario y hay que quedarse con ella: los
    // pasos 2 a 6 llaman endpoints que exigen sesion, asi que sin este auto-login
    // el recorrido moriria justo despues de crear la empresa.
    await entrar({
      token: alta.token,
      usuario: alta.usuario,
      tenant: {
        id: alta.perfil.id,
        name: alta.perfil.name,
        domains: alta.perfil.domains,
      },
      requiere_empresa: false,
      empresas: [],
    });
    irA(2);
  };

  if (!listo || loading) return <Preparando />;

  return (
    <div className="min-h-screen">
      {/* La cabecera presenta la marca y es lo unico fijo del recorrido: por eso
          lleva el logotipo con su bajada y no solo el nombre de la pantalla.

          Va en Verde Monte y no en papel. El alta es el unico momento en que
          alguien se encuentra con Tero sin haberlo usado todavia, asi que es
          donde la marca tiene que presentarse: una banda solida arriba ancla el
          recorrido y lo separa del formulario, que es lo unico que la persona
          tiene que mirar. Es ademas el unico bloque de Monte de la pantalla, que
          es la racion que el manual permite. */}
      <header className="bg-monte sobre-monte">
        <div className="mx-auto flex max-w-[1100px] flex-wrap items-center justify-between gap-4 px-8 py-5">
          <Marca bajada="Puesta en marcha" tono="claro" />
          <div className="flex items-center gap-5">
            <span className="rotulo text-hueso/60">
              Paso <span className="cifra text-hueso">{paso}</span> de{" "}
              <span className="cifra text-hueso">{PASOS.length}</span>
            </span>
            {empresa && (
              <Link
                href="/"
                className="text-[13px] font-medium text-hueso/75 underline underline-offset-2 transition-colors hover:text-hueso"
              >
                {/* "Salir" solo suena a perder lo hecho, y el sistema
                    efectivamente guarda cada paso: la etiqueta lo dice. */}
                Guardar y seguir después
              </Link>
            )}
          </div>
        </div>
        {/* El avance va en Celeste Pampa y no en naranja.
            El naranja es el nivel «riesgoso» de la escala: una barra naranja
            cruzada arriba de la pantalla le ensenia al usuario que ese color
            puede no significar nada, y despues, cuando aparezca en un correo,
            ya no le va a saltar. El celeste es de la marca, no significa
            peligro y contra el Verde Monte se ve mas que el naranja. Se sube
            ademas a 4 px: a 3 px el hueso que habia antes se perdia. */}
        <div className="h-[4px] w-full bg-hueso/12">
          <div
            className="h-full bg-pampa transition-all duration-500"
            style={{ width: `${(paso / PASOS.length) * 100}%` }}
          />
        </div>
      </header>

      <div className="mx-auto grid max-w-[1100px] gap-12 px-8 py-12 lg:grid-cols-[240px_1fr]">
        <div className="lg:sticky lg:top-12 lg:self-start">
          <Riel paso={paso} onIr={irA} />
        </div>

        <div className="min-w-0">
          {error && (
            <div className="mb-6">
              <Aviso texto={error} tono="error" />
            </div>
          )}

          {/* La transicion entre pasos, con el mismo truco que usa el Shell
              para la navegacion: el `key` es el numero de paso y es todo el
              mecanismo. Cuando cambia, React desmonta el contenido del paso
              viejo y monta el nuevo, y la animacion de `.entra` vuelve a
              correr; sin el `key` React reusaria el mismo nodo y la animacion
              no se dispararia nunca despues de la primera vez.

              Hasta ahora el alta era lo unico del producto que cambiaba de
              pantalla sin ningun aviso: se apretaba "Continuar" y el formulario
              era otro, de golpe, con la cabecera y el riel iguales. El paso
              entra desde 6 px abajo y en 180 ms, lo mismo que cualquier bloque
              nuevo, asi que se ve de donde salio.

              No hay animacion de salida, por la misma razon que en el Shell:
              retener el paso viejo mientras entra el nuevo significa dos
              formularios montados a la vez y un "Continuar" que tarda. Y el
              error de arriba queda afuera del envoltorio a proposito: es un
              aviso de la pantalla entera, no del paso, y no tiene por que
              volver a entrar cada vez que se avanza.

              El movimiento corre unicamente al cambiar de paso, que siempre se
              dispara desde un boton o desde el riel: nunca mientras se escribe
              en un campo. */}
          {/* `.aparece` y no `.entra`: solo opacidad, sin desplazamiento.
              El primer campo de varios pasos tiene `autoFocus`, asi que con el
              desplazamiento de 6 px el campo se movia justo mientras tomaba el
              foco y el cursor saltaba con el. Mover algo debajo del dedo de la
              persona es el unico caso en que la animacion estorba en vez de
              ayudar, y en un formulario de seis pasos pasa seis veces. El
              fundido solo alcanza para que se note que la pantalla cambio. */}
          <div key={paso} className="aparece">
            {paso === 1 && (
              <PasoEmpresa
                perfil={empresa}
                onCreada={alCrear}
                onGuardada={(perfil) => {
                  setEmpresa(perfil);
                  irA(2);
                }}
              />
            )}

            {paso >= 2 && empresa === null && (
              <Aviso texto="Primero hay que crear la empresa, en el paso 1." tono="error" />
            )}

            {paso === 2 && empresa && (
              <PasoCasillas
                tenantId={empresa.id}
                onSiguiente={() => irA(3)}
                onVolver={() => irA(1)}
              />
            )}

            {paso === 3 && empresa && (
              <PasoContexto
                tenantId={empresa.id}
                onSiguiente={() => irA(4)}
                onVolver={() => irA(2)}
              />
            )}

            {paso === 4 && empresa && (
              <PasoConector
                tenantId={empresa.id}
                onSiguiente={() => irA(5)}
                onVolver={() => irA(3)}
              />
            )}

            {paso === 5 && empresa && (
              <PasoSensibilidad
                perfil={empresa}
                onVolver={() => irA(4)}
                onGuardada={async (perfil) => {
                  setEmpresa(perfil);
                  await refrescarPerfil();
                  irA(6);
                }}
              />
            )}

            {paso === 6 && empresa && (
              <PasoPrivacidad
                perfil={empresa}
                onVolver={() => irA(5)}
                onTerminar={async () => {
                  await api.avanzarOnboarding({ complete: true });
                  await recargar(empresa.id);
                  router.push("/");
                }}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function OnboardingPage() {
  // useSearchParams exige un limite de suspenso para que la pagina pueda
  // prerenderizarse en el build.
  return (
    <Suspense fallback={<Preparando />}>
      <Asistente />
    </Suspense>
  );
}
