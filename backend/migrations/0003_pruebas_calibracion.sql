-- 0003: referencias de la prueba a calibración y cero (spec 003)
ALTER TABLE pruebas
  ADD COLUMN calibracion_id uuid REFERENCES calibraciones(id),
  ADD COLUMN cero_id uuid REFERENCES ceros(id),
  ADD COLUMN cero_usado text CHECK (cero_usado IN ('anterior','promedio')),
  ADD COLUMN vacio_posterior_id uuid REFERENCES ceros(id);
