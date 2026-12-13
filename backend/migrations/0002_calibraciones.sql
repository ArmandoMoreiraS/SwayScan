-- 0002: ceros, calibraciones y validaciones rápidas (spec 003)
CREATE TABLE ceros (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  creado_en timestamptz NOT NULL DEFAULT now(),
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  fuente text NOT NULL CHECK (fuente IN ('tara','posterior_prueba')),
  valores jsonb NOT NULL,                 -- {"C1":120000.4,...} cuentas
  lecturas integer NOT NULL CHECK (lecturas >= 1),
  dispersion jsonb                        -- null cuando viene de tarar (el contrato no la devuelve)
);
CREATE INDEX ceros_origen_fecha_idx ON ceros (origen, creado_en DESC);

CREATE TABLE calibraciones (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version bigint GENERATED ALWAYS AS IDENTITY UNIQUE,   -- correlativa; puede haber saltos si un insert falla
  creada_en timestamptz NOT NULL DEFAULT now(),
  terminada_en timestamptz,
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  firmware_version text NOT NULL,
  estado text NOT NULL DEFAULT 'en_curso' CHECK (estado IN ('en_curso','incompleta','aceptada','rechazada')),
  motivo text,
  vigente boolean NOT NULL DEFAULT false,
  en_duda boolean NOT NULL DEFAULT false,
  reemplazada_en timestamptz,
  retirada_en timestamptz,
  motivo_retirada text,
  ficha jsonb NOT NULL,        -- posiciones, pesas, sensibilidad_aprox, modelo, umbrales, metricas, criterios_fallidos, persona, rechazos, duracion_ajuste_s
  capturas jsonb NOT NULL DEFAULT '[]'::jsonb,
  CHECK (NOT vigente OR estado = 'aceptada')
);
CREATE UNIQUE INDEX calibraciones_vigente_uk ON calibraciones (origen) WHERE vigente;

CREATE TABLE validaciones_rapidas (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  creada_en timestamptz NOT NULL DEFAULT now(),
  terminada_en timestamptz,
  calibracion_id uuid NOT NULL REFERENCES calibraciones(id),
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  estado text NOT NULL DEFAULT 'en_curso' CHECK (estado IN ('en_curso','incompleta','terminada')),
  resultado text CHECK (resultado IN ('pasa','falla')),
  ficha jsonb NOT NULL,        -- posiciones, umbrales, errores
  capturas jsonb NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX validaciones_calibracion_idx ON validaciones_rapidas (calibracion_id, terminada_en DESC);
