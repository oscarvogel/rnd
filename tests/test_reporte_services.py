# coding=utf-8
"""Reporte de próximos services: armado de filas y filtros."""
import os
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtGui import QColor
from peewee import SqliteDatabase

from modelos.Equipos import Equipos
from modelos.ModeloBase import Auditoria
from modelos.Services import (
    ESTADO_OK,
    ESTADO_PROXIMO,
    ESTADO_SIN_DATOS,
    ESTADO_VENCIDO,
    ConfiguracionService,
    PlantillaService,
    RepuestoFrecuente,
    ServiceEquipo,
)


@pytest.fixture()
def qapp():
    from PyQt5.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def db():
    database = SqliteDatabase(':memory:')
    models = [
        Equipos, ConfiguracionService, ServiceEquipo, PlantillaService,
        RepuestoFrecuente, Auditoria,
    ]
    with database.bind_ctx(models):
        database.create_tables(models)
        yield database
    database.close()


def _crear_equipo(patente, descripcion):
    return Equipos.create(
        descripcion=descripcion, patente=patente,
        nro_chasis='CH-' + patente, nro_motor='MO-' + patente,
        tipo_movil=1)


def _armar_flota():
    # VENCIDO: próximo 140.000, km actual 145.000.
    vencido = _crear_equipo('AAA111', 'Camion A')
    ConfiguracionService.create(equipo=vencido.id, intervalo_km=40000)
    ServiceEquipo.create(
        equipo=vencido.id, fecha=date(2026, 5, 9), kilometraje=100000)

    # PROXIMO: restan 2.000 con aviso del 10% (4.000).
    proximo = _crear_equipo('BBB222', 'Camion B')
    ConfiguracionService.create(equipo=proximo.id, intervalo_km=40000)
    ServiceEquipo.create(
        equipo=proximo.id, fecha=date(2026, 6, 1), kilometraje=100000)

    # OK: restan 10.000.
    ok = _crear_equipo('CCC333', 'Camion C')
    ConfiguracionService.create(equipo=ok.id, intervalo_km=40000)
    ServiceEquipo.create(
        equipo=ok.id, fecha=date(2026, 7, 1), kilometraje=100000)

    # SIN DATOS: sin config y sin services.
    _crear_equipo('DDD444', 'Camion D')

    return {
        vencido.id: (145000, date(2026, 11, 20)),
        proximo.id: (138000, date(2026, 11, 20)),
        ok.id: (130000, date(2026, 11, 20)),
        # DDD444 no tiene cargas de combustible.
    }


def test_reporte_arma_estados_y_ordena_vencidos_primero(
        db, qapp, monkeypatch):
    import modelos.ModeloBase as base
    import modelos.Services as services
    from controladores.ReporteServices import ReporteServicesController

    monkeypatch.setattr(base, 'db', db)
    kms = _armar_flota()
    monkeypatch.setattr(
        services, 'km_combustible',
        lambda equipo_id: kms.get(equipo_id, (None, None)))

    controller = ReporteServicesController()
    controller.CargaDatos()

    estados = [fila['estado'] for fila in controller._filas]
    assert sorted(estados) == sorted(
        [ESTADO_VENCIDO, ESTADO_PROXIMO, ESTADO_OK, ESTADO_SIN_DATOS])

    grid = controller.view.grid_datos
    assert grid.rowCount() == 4
    assert grid.item(0, 0).text() == 'AAA111'
    assert grid.item(0, 9).text() == ESTADO_VENCIDO
    assert grid.item(0, 7).text() == '140000'
    assert grid.item(0, 8).text() == '-5000'
    assert grid.item(0, 0).background().color() == QColor(255, 150, 150)
    assert '1 vencidos · 1 próximos · 1 OK · 1 sin datos' in (
        controller.view.lbl_resumen.text())


def test_reporte_filtra_por_estado_y_texto(db, qapp, monkeypatch):
    import modelos.ModeloBase as base
    import modelos.Services as services
    from controladores.ReporteServices import ReporteServicesController

    monkeypatch.setattr(base, 'db', db)
    kms = _armar_flota()
    monkeypatch.setattr(
        services, 'km_combustible',
        lambda equipo_id: kms.get(equipo_id, (None, None)))

    controller = ReporteServicesController()
    controller.CargaDatos()
    grid = controller.view.grid_datos

    controller.view.cbo_estado.setCurrentText('OK')
    assert grid.rowCount() == 1
    assert grid.item(0, 0).text() == 'CCC333'

    controller.view.cbo_estado.setCurrentText('Todos')
    controller.view.buscar.setText('DDD')
    assert grid.rowCount() == 1
    assert grid.item(0, 0).text() == 'DDD444'


def test_menu_incluye_el_reporte_de_services():
    from utiles.menu_operativo import OPCIONES_OPERATIVAS

    validaciones = [opcion[3] for opcion in OPCIONES_OPERATIVAS]
    assert 'SERVICES_CAMIONES' in validaciones
