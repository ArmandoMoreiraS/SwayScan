-- 0001: registro de la prueba (spec 002)
CREATE TABLE pruebas (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  condicion smallint NOT NULL CHECK (condicion BETWEEN 1 AND 4),
  duracion_s double precision NOT NULL CHECK (duracion_s > 0),
  estado text NOT NULL DEFAULT 'activa' CHECK (estado IN ('activa','completada','detenida','interrumpida','fallida')),
  inicio_en timestamptz NOT NULL DEFAULT now(),
  fin_en timestamptz,
  calibracion text NOT NULL,
  firmware_version text NOT NULL,
  contrato_dispositivo text NOT NULL,
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  recibidas integer NOT NULL DEFAULT 0, validas integer NOT NULL DEFAULT 0, invalidas integer NOT NULL DEFAULT 0,
  fuera_de_orden integer NOT NULL DEFAULT 0, duplicadas integer NOT NULL DEFAULT 0, perdidas integer NOT NULL DEFAULT 0,
  frecuencia_hz double precision
);
CREATE INDEX pruebas_estado_idx ON pruebas (estado);
