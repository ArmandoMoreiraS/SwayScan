"""Tests del ejecutor de migraciones (lógica pura: listado y pendientes; sin BD)."""

import pytest

from app.infra import migraciones


def test_listar_ordena_por_nombre_e_ignora_otros_ficheros(tmp_path):
    ruta_b = tmp_path / "0002_b.sql"
    ruta_a = tmp_path / "0001_a.sql"
    ruta_b.write_text("SELECT 1;", encoding="utf-8")
    ruta_a.write_text("SELECT 1;", encoding="utf-8")
    (tmp_path / "notas.txt").write_text("no es una migración", encoding="utf-8")

    assert migraciones.listar(tmp_path) == [("0001_a", ruta_a), ("0002_b", ruta_b)]


@pytest.mark.parametrize("nombre_invalido", ["10_mal.sql", "0003_Mal.sql"])
def test_listar_rechaza_sql_con_nombre_invalido(tmp_path, nombre_invalido):
    (tmp_path / nombre_invalido).write_text("SELECT 1;", encoding="utf-8")

    with pytest.raises(ValueError, match=nombre_invalido.removesuffix(".sql")):
        migraciones.listar(tmp_path)


def test_listar_carpeta_vacia(tmp_path):
    assert migraciones.listar(tmp_path) == []


def test_pendientes_excluye_las_aplicadas(tmp_path):
    ruta_a = tmp_path / "0001_a.sql"
    ruta_b = tmp_path / "0002_b.sql"
    ruta_a.write_text("SELECT 1;", encoding="utf-8")
    ruta_b.write_text("SELECT 1;", encoding="utf-8")
    todas = migraciones.listar(tmp_path)

    assert migraciones.pendientes(todas, {"0001_a"}) == [("0002_b", ruta_b)]


def test_directorio_real_de_migraciones_contiene_0001():
    assert migraciones.MIGRACIONES_DIR.name == "migrations"
    nombres = [version for version, _ in migraciones.listar(migraciones.MIGRACIONES_DIR)]
    assert "0001_pruebas" in nombres


def test_migraciones_del_repositorio_en_orden():
    versiones = [version for version, _ in migraciones.listar(migraciones.MIGRACIONES_DIR)]
    assert versiones == ["0001_pruebas", "0002_calibraciones", "0003_pruebas_calibracion"]
