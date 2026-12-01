# coding=utf-8
"""Importación de la planilla de services del cliente."""
import datetime
from datetime import date

import openpyxl
import pytest
from peewee import SqliteDatabase

from modelos.Empleados import Empleado
from modelos.Equipos import Equipos
from modelos.ModeloBase import Auditoria
from modelos.Proveedores import Proveedor
from modelos.Tablas import TipoDeMovil
from modelos.Services import (
    ConfiguracionService,
    PlantillaService,
    RepuestoFrecuente,
    ServiceEquipo,
)
from utiles.importacion_services_excel import (
    crear_equipos_faltantes,
    ejecutar_importacion,
    leer_configuraciones,
    leer_historial,
    normalizar_patente,
    preparar_importacion,
    proximo_valido,
)


@pytest.fixture()
def db():
    database = SqliteDatabase(':memory:')
    models = [
        Equipos, Empleado, Proveedor, TipoDeMovil, ConfiguracionService,
        ServiceEquipo, PlantillaService, RepuestoFrecuente, Auditoria,
    ]
    with database.bind_ctx(models):
        database.create_tables(models)
        yield database
    database.close()


@pytest.fixture()
def excel(tmp_path):
    ruta = tmp_path / "Control_de_Service_de_Camiones.xlsx"
    libro = openpyxl.Workbook()

    historial = libro.active
    historial.title = "Historial de services"
    historial.append([
        "Fecha", "Camión / Patente", "Kilometraje", "Tipo de service",
        "Trabajo realizado", "Repuestos / insumos", "Taller / proveedor",
        "Responsable", "Próximo service (km)", "Costo ($)", "Observaciones",
    ])
    historial.append([
        datetime.datetime(2026, 5, 9), "AH524RN", 157744, "",
        "Se cambió", "Filtro de aceite", "Taller X", "Jose", 197744,
        1500.5, "",
    ])
    historial.append([
        datetime.datetime(2026, 8, 1), "XXX999", 1234, "", "Se cambió",
        "", "", "", None, None, "",
    ])

    proximos = libro.create_sheet("Próximos services")
    proximos.append([
        "Camión / Patente", "Kilometraje actual", "Último service (fecha)",
        "Último service (km)", "Intervalo (km)",
        "Próximo service a los (km)", "Km restantes", "Estado",
        "Responsable", "Observaciones",
    ])
    proximos.append([
        "AH524", 267596, None, 240276, 40000, 280276, 12680, "OK",
        "Jose", "",
    ])
    # Camión con intervalo pero sin historial (caso BOR806 del Excel real).
    proximos.append([
        "JBQ451", 723586, None, 685907, 40000, 725907, 2321, "OK",
        "Ezequiel", "",
    ])

    libro.save(ruta)
    return str(ruta)


def _crear_equipos():
    Equipos.create(
        descripcion="Camion Volvo", patente="AH524RN",
        nro_chasis="CH1", nro_motor="MO1", tipo_movil=1)
    Equipos.create(
        descripcion="Camion Scania", patente="JBQ451",
        nro_chasis="CH2", nro_motor="MO2", tipo_movil=1)


def _crear_empleado_y_taller():
    Empleado.create(
        nombre="Jose", apellido="Morel", email="jose@test.com",
        fecha_contratacion=date(2026, 1, 1))
    Proveedor.create(razon_social="Taller X")


def test_normaliza_patentes_con_espacios_y_guiones():
    assert normalizar_patente(" AH 524-RN ") == "AH524RN"
    assert normalizar_patente("ah524rn") == "AH524RN"


def test_lee_historial_y_configuraciones_del_excel(excel):
    filas = leer_historial(excel)
    assert len(filas) == 2
    assert filas[0]["patente"] == "AH524RN"
    assert filas[0]["fecha"] == date(2026, 5, 9)
    assert filas[0]["kilometraje"] == 157744
    assert filas[0]["proximo"] == 197744
    assert filas[0]["costo"] == 1500.5

    configuraciones = leer_configuraciones(excel)
    assert len(configuraciones) == 2
    assert configuraciones[0]["patente"] == "AH524"
    assert configuraciones[0]["intervalo"] == 40000
    assert configuraciones[1]["patente"] == "JBQ451"


def test_prepara_importacion_resuelve_y_marca_errores(db, excel):
    _crear_equipos()
    _crear_empleado_y_taller()

    filas, configuraciones = preparar_importacion(excel)

    assert filas[0]["errores"] == []
    assert filas[0]["equipo"].patente == "AH524RN"
    assert filas[0]["empleado"].nombre == "Jose"
    assert filas[0]["taller"].razon_social == "Taller X"

    assert filas[1]["equipo"] is None
    assert "No se encontró el camión 'XXX999'" in filas[1]["errores"]

    # AH524 resuelve contra AH524RN por prefijo.
    assert configuraciones[0]["equipo"].patente == "AH524RN"
    assert configuraciones[0]["errores"] == []
    assert configuraciones[0]["advertencias"] == []

    # JBQ451 solo figura en la hoja de próximos: se configura pero avisa.
    assert configuraciones[1]["equipo"].patente == "JBQ451"
    assert any(
        'SIN DATOS' in aviso
        for aviso in configuraciones[1]["advertencias"])


def test_descarta_proximos_km_inconsistentes():
    assert not proximo_valido(20929, 685907, 40000)
    assert not proximo_valido(800000, 685907, 40000)
    assert not proximo_valido(100, 100, 40000)
    assert not proximo_valido(900000, 685907, None)

    assert proximo_valido(725907, 685907, 40000)
    assert proximo_valido(725907, 685907, None)


def test_crea_camiones_faltantes_con_datos_provisorios(db, excel):
    TipoDeMovil.create(descripcion="CAMION", activo=True)

    filas, configuraciones = preparar_importacion(excel)
    assert all(fila['equipo'] is None for fila in filas)

    creados = crear_equipos_faltantes(filas, configuraciones)

    assert 'AH524RN' in creados
    assert 'JBQ451' in creados
    assert 'AH524' not in creados  # prefijo de AH524RN, no se duplica
    assert not Equipos.select().where(Equipos.patente == 'AH524').exists()

    creado = Equipos.get(Equipos.patente == 'AH524RN')
    assert creado.nro_chasis.startswith('SIN-DATO-')
    assert creado.nro_motor.startswith('SIN-DATO-')

    filas, configuraciones = preparar_importacion(excel)
    assert filas[0]['equipo'].patente == 'AH524RN'
    assert configuraciones[0]['equipo'].patente == 'AH524RN'
    assert configuraciones[1]['equipo'].patente == 'JBQ451'


def test_importa_services_y_configuracion_sin_duplicar(db, excel):
    _crear_equipos()
    _crear_empleado_y_taller()

    filas, configuraciones = preparar_importacion(excel)
    resumen = ejecutar_importacion(filas, configuraciones)

    assert resumen["importados"] == 1
    assert resumen["omitidos"] == 1
    assert resumen["configuradas"] == 2
    assert ServiceEquipo.select().count() == 1

    service = ServiceEquipo.get()
    assert service.fecha == date(2026, 5, 9)
    assert service.kilometraje == 157744
    assert service.trabajo_realizado == "Se cambió"
    assert service.responsable.nombre == "Jose"
    assert service.proveedor.razon_social == "Taller X"
    assert service.proximo_km == 197744

    assert ConfiguracionService.select().count() == 2
    configuracion = ConfiguracionService.get(
        ConfiguracionService.equipo == service.equipo_id)
    assert configuracion.intervalo_km == 40000

    filas, configuraciones = preparar_importacion(excel)
    resumen = ejecutar_importacion(filas, configuraciones)

    assert resumen["importados"] == 0
    assert resumen["existentes"] == 1
    assert resumen["configuradas"] == 0
    assert ServiceEquipo.select().count() == 1
