# coding=utf-8
"""Control de services de camiones: reglas de estado y esquema."""
import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from peewee import SqliteDatabase

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from modelos.Equipos import Equipos
from modelos.ModeloBase import Auditoria
from modelos.Services import (
    ESTADO_OK,
    ESTADO_PROXIMO,
    ESTADO_SIN_DATOS,
    ESTADO_VENCIDO,
    PLANTILLAS_DEFAULT,
    REPUESTOS_FRECUENTES_DEFAULT,
    ConfiguracionService,
    PlantillaService,
    RepuestoFrecuente,
    ServiceEquipo,
    aviso_km_efectivo,
    evaluar_service,
    resumen_equipo,
)

ROOT = Path(__file__).resolve().parents[1]


def _ultimo(km=100000, proximo=None, fecha=None):
    return SimpleNamespace(
        equipo_id=1,
        fecha=fecha or date(2026, 5, 9),
        kilometraje=km,
        proximo_km=proximo,
    )


# -- Reglas puras ----------------------------------------------------------

def test_aviso_es_el_diez_por_ciento_del_intervalo():
    assert aviso_km_efectivo(40000) == 4000
    assert aviso_km_efectivo(10000) == 1000
    assert aviso_km_efectivo(40000, 2000) == 2000


def test_service_vencido_por_pasarse_del_proximo_km():
    resumen = evaluar_service(1, _ultimo(100000), 145000, 40000)

    assert resumen.proximo_km == 140000
    assert resumen.restante_km == -5000
    assert resumen.estado == ESTADO_VENCIDO


def test_service_proximo_dentro_del_umbral():
    resumen = evaluar_service(1, _ultimo(100000), 138500, 40000)

    assert resumen.restante_km == 1500
    assert resumen.estado == ESTADO_PROXIMO


def test_service_ok_cuando_falta_mas_que_el_umbral():
    resumen = evaluar_service(1, _ultimo(100000), 110000, 40000)

    assert resumen.restante_km == 30000
    assert resumen.estado == ESTADO_OK


def test_umbral_configurado_pisa_el_diez_por_ciento():
    resumen = evaluar_service(
        1, _ultimo(100000), 138500, 40000, aviso_km=1000)

    assert resumen.estado == ESTADO_OK


def test_proximo_km_manual_pisa_al_calculado():
    resumen = evaluar_service(
        1, _ultimo(100000, proximo=160000), 110000, 40000)

    assert resumen.proximo_km == 160000
    assert resumen.restante_km == 50000
    assert resumen.estado == ESTADO_OK


def test_proximo_manual_menor_al_km_del_service_se_ignora():
    resumen = evaluar_service(
        1, _ultimo(100000, proximo=50000), 110000, 40000)

    assert resumen.proximo_km == 140000
    assert resumen.restante_km == 30000
    assert resumen.estado == ESTADO_OK


def test_sin_services_cargados_no_inventa_estado():
    resumen = evaluar_service(1, None, 50000, 40000)

    assert resumen.estado == ESTADO_SIN_DATOS
    assert resumen.proximo_km is None
    assert resumen.restante_km is None


def test_km_menor_al_ultimo_service_se_ajusta_al_service():
    resumen = evaluar_service(1, _ultimo(100000), 90000, 40000)

    assert resumen.km_actual == 100000
    assert resumen.restante_km == 40000


# -- Esquema ---------------------------------------------------------------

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


@pytest.fixture(scope='module')
def qapp():
    from PyQt5.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_ultimo_service_ordena_por_kilometraje(db):
    equipo = Equipos.create(
        descripcion='Camion 1', patente='TEST123',
        nro_chasis='CH1', nro_motor='MO1', tipo_movil=1)
    ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 8, 1), kilometraje=100000)
    ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 9, 1), kilometraje=120000)
    ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 10, 1), kilometraje=110000)

    ultimo = ServiceEquipo.ultimo_service(equipo.id)

    assert ultimo.kilometraje == 120000


def test_proximo_km_usa_el_intervalo_del_camion(db):
    equipo = Equipos.create(
        descripcion='Camion 1', patente='TEST123',
        nro_chasis='CH1', nro_motor='MO1', tipo_movil=1)
    ConfiguracionService.create(
        equipo=equipo.id, intervalo_km=40000)
    service = ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 8, 1), kilometraje=120000)

    assert service.proximo_km_calculado() == 160000


def test_resumen_usa_el_km_de_combustible(db, monkeypatch):
    equipo = Equipos.create(
        descripcion='Camion 1', patente='TEST123',
        nro_chasis='CH1', nro_motor='MO1', tipo_movil=1)
    ConfiguracionService.create(
        equipo=equipo.id, intervalo_km=40000)
    ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 8, 1), kilometraje=100000)

    import modelos.Services as services
    monkeypatch.setattr(
        services, 'km_combustible',
        lambda equipo_id: (145000, date(2026, 11, 20)))

    resumen = resumen_equipo(equipo.id)

    assert resumen.km_actual == 145000
    assert resumen.fecha_km == date(2026, 11, 20)
    assert resumen.intervalo_km == 40000
    assert resumen.proximo_km == 140000
    assert resumen.estado == ESTADO_VENCIDO


def test_tablas_respetan_el_nombre_del_documento():
    assert ConfiguracionService._meta.table_name == 'configuracion_services'
    assert ServiceEquipo._meta.table_name == 'services_equipos'


def test_helpers_de_parseo_aceptan_formato_argentino():
    from controladores.ABMEquipos import _parse_costo, _parse_entero

    assert _parse_entero('1.469.825') == 1469825
    assert _parse_entero('') is None
    assert _parse_costo('1.500,50') == Decimal('1500.50')
    assert _parse_costo('1500.50') == Decimal('1500.50')
    assert _parse_costo('1.500') == Decimal('1500')
    assert _parse_costo('1.500.000') == Decimal('1500000')
    assert _parse_costo('') is None

    with pytest.raises(ValueError):
        _parse_costo('mil pesos')


def test_guardar_config_crea_y_actualiza_sin_duplicar(db):
    from controladores.ABMEquipos import ServicesController

    equipo = Equipos.create(
        descripcion='Camion 1', patente='TEST123',
        nro_chasis='CH1', nro_motor='MO1', tipo_movil=1)
    controller = ServicesController.__new__(ServicesController)
    controller.id_tabla = equipo.id

    controller._guardar_config(40000, 4000)
    config = ConfiguracionService.get(ConfiguracionService.equipo == equipo.id)
    assert config.intervalo_km == 40000
    assert config.aviso_km == 4000

    controller._guardar_config(45000, 0)
    config = ConfiguracionService.get(ConfiguracionService.equipo == equipo.id)
    assert config.intervalo_km == 45000
    assert config.aviso_km == 0
    assert ConfiguracionService.select().count() == 1


def _crear_equipo():
    return Equipos.create(
        descripcion='Camion 1', patente='TEST123',
        nro_chasis='CH1', nro_motor='MO1', tipo_movil=1)


def test_formulario_alta_de_service(db, qapp, monkeypatch):
    from controladores.ABMEquipos import ServiceFormController
    import modelos.ModeloBase as base

    monkeypatch.setattr(base, 'db', db)
    equipo = _crear_equipo()
    ConfiguracionService.create(equipo=equipo.id, intervalo_km=40000)

    formulario = ServiceFormController()
    formulario.id_tabla = equipo.id
    formulario.CargaDatos()

    formulario.view.km.setText('145000')
    formulario.view.fecha.setFecha(date(2026, 5, 9))
    formulario.view.tipo.setEditText('Filtros')
    formulario.view.trabajo.setText('Se cambió aceite, filtro')
    formulario.view.costo.setText('1.500,50')
    formulario.grabar()

    assert ServiceEquipo.select().count() == 1
    service = ServiceEquipo.get()
    assert service.fecha == date(2026, 5, 9)
    assert service.kilometraje == 145000
    assert service.tipo == 'Filtros'
    assert service.costo == Decimal('1500.50')
    assert service.proximo_km is None
    assert service.proximo_km_calculado() == 185000


def test_formulario_agrega_repuestos_frecuentes(qapp):
    from controladores.ABMEquipos import ServiceFormController

    formulario = ServiceFormController()
    formulario.view.repuestos.setText('Aceite motor')

    for check in formulario.view.chk_repuestos:
        if check.text() in ('Filtro de aceite', 'Filtro de combustible'):
            check.setChecked(True)

    formulario.agregar_repuestos()

    assert formulario.view.repuestos.valor() == (
        'Aceite motor, Filtro de aceite, Filtro de combustible')
    assert not any(check.isChecked() for check in formulario.view.chk_repuestos)


def test_fecha_opcional_tolera_valores_nulos(qapp):
    from vistas.ABMEquipos import FechaOpcional

    control = FechaOpcional()
    control.setText(None)

    assert control.valor() is None
    assert control.text().strip() == ''

    control.setFecha(date(2026, 5, 9))
    assert control.valor() == date(2026, 5, 9)


def test_formulario_muestra_el_proximo_automatico(qapp):
    from controladores.ABMEquipos import ServiceFormController

    formulario = ServiceFormController()
    formulario.intervalo_km = 40000

    formulario.view.km.setText('145000')
    assert '185.000' in formulario.view.lbl_proximo_calculado.text()

    formulario.view.proximo_km.setText('190000')
    assert formulario.view.lbl_proximo_calculado.text() == 'Manual'

    formulario.view.proximo_km.setText('')
    assert '185.000' in formulario.view.lbl_proximo_calculado.text()


def test_plantilla_preventiva_carga_tipo_trabajo_y_repuestos(qapp):
    from controladores.ABMEquipos import ServiceFormController

    formulario = ServiceFormController()
    formulario.view.plantilla.setCurrentIndex(1)

    assert formulario.view.tipo.currentText() == 'Aceite y filtros'
    assert 'aceite y filtros' in formulario.view.trabajo.valor().lower()
    assert 'Filtro de aceite' in formulario.view.repuestos.valor()
    assert formulario.view.plantilla.currentIndex() == 0


def test_plantilla_correctivo_agrega_sin_borrar_el_preventivo(qapp):
    from controladores.ABMEquipos import ServiceFormController

    formulario = ServiceFormController()
    formulario.view.tipo.setEditText('Aceite y filtros')
    formulario.view.trabajo.setText('Se cambió aceite y filtros.')

    formulario.view.plantilla.setCurrentIndex(3)

    assert formulario.view.trabajo.valor().startswith(
        'Se cambió aceite y filtros.\nCorrectivo: ')
    assert formulario.view.tipo.currentText() == 'Aceite y filtros'


def test_formulario_edita_un_service(db, qapp, monkeypatch):
    from controladores.ABMEquipos import ServiceFormController
    import modelos.ModeloBase as base

    monkeypatch.setattr(base, 'db', db)
    equipo = _crear_equipo()
    service = ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 5, 9),
        kilometraje=100000, tipo='Aceite')

    formulario = ServiceFormController()
    formulario.id_tabla = equipo.id
    formulario.service_id = service.id
    formulario.CargaDatos()

    assert formulario.view.km.text() == '100000'
    assert formulario.view.tipo.currentText() == 'Aceite'

    formulario.view.km.setText('101000')
    formulario.view.trabajo.setText('Actualizado')
    formulario.grabar()

    actualizado = ServiceEquipo.get_by_id(service.id)
    assert actualizado.kilometraje == 101000
    assert actualizado.trabajo_realizado == 'Actualizado'
    assert ServiceEquipo.select().count() == 1


def test_services_carga_historial_y_resumen(db, qapp, monkeypatch):
    from controladores.ABMEquipos import ServicesController
    import modelos.ModeloBase as base
    import modelos.Services as services

    monkeypatch.setattr(base, 'db', db)
    monkeypatch.setattr(
        services, 'km_combustible',
        lambda equipo_id: (150000, date(2026, 11, 20)))

    equipo = _crear_equipo()
    ConfiguracionService.create(equipo=equipo.id, intervalo_km=40000)
    ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 8, 1), kilometraje=100000)
    ServiceEquipo.create(
        equipo=equipo.id, fecha=date(2026, 10, 1), kilometraje=120000)

    controller = ServicesController()
    controller.id_tabla = equipo.id
    controller.CargaDatos()

    assert controller.view.grid_datos.rowCount() == 2
    assert controller.view.intervalo_km.text() == '40000'
    assert 'Km actual: 150.000' in controller.view.lbl_proximo.text()
    assert 'Próximo: 160.000' in controller.view.lbl_proximo.text()
    assert 'Restan: 10.000' in controller.view.lbl_proximo.text()
    assert 'OK' in controller.view.lbl_proximo.text()


def test_migracion_y_demo_incluyen_las_tablas():
    migraciones = (
        ROOT / 'controladores' / 'Migraciones.py'
    ).read_text(encoding='utf-8')
    assert 'fase("services_camiones", self._fase_services)' in migraciones
    assert 'def _fase_services' in migraciones

    demo = (ROOT / 'demo_seed.py').read_text(encoding='utf-8')
    assert 'ConfiguracionService,' in demo
    assert 'PlantillaService,' in demo
    assert 'RepuestoFrecuente,' in demo
    assert 'ServiceEquipo,' in demo
    assert 'asegurar_plantillas_service()' in demo
    assert 'asegurar_repuestos_frecuentes()' in demo


def test_plantillas_default_se_cargan_una_sola_vez(db):
    from modelos.Services import asegurar_plantillas_service

    assert PlantillaService.select().count() == 0
    asegurar_plantillas_service()
    assert PlantillaService.select().count() == len(PLANTILLAS_DEFAULT)

    asegurar_plantillas_service()
    assert PlantillaService.select().count() == len(PLANTILLAS_DEFAULT)


def test_repuestos_default_se_cargan_una_sola_vez(db):
    from modelos.Services import asegurar_repuestos_frecuentes

    assert RepuestoFrecuente.select().count() == 0
    asegurar_repuestos_frecuentes()
    assert RepuestoFrecuente.select().count() == len(
        REPUESTOS_FRECUENTES_DEFAULT)

    asegurar_repuestos_frecuentes()
    assert RepuestoFrecuente.select().count() == len(
        REPUESTOS_FRECUENTES_DEFAULT)


def test_formulario_carga_repuestos_de_la_base(db, qapp, monkeypatch):
    from controladores.ABMEquipos import ServiceFormController
    import modelos.ModeloBase as base

    monkeypatch.setattr(base, 'db', db)
    RepuestoFrecuente.create(nombre='Filtro hidráulico', orden=10)

    formulario = ServiceFormController()
    formulario.id_tabla = 1
    formulario.CargaDatos()

    textos = [check.text() for check in formulario.view.chk_repuestos]
    assert 'Filtro hidráulico' in textos


def test_configuracion_agrega_repuesto(db, qapp, monkeypatch):
    from controladores.ABMEquipos import PlantillasServiceController
    import modelos.ModeloBase as base

    monkeypatch.setattr(base, 'db', db)
    controller = PlantillasServiceController()
    controller.CargaDatos()

    controller.view.nuevo_repuesto.setText('Filtro hidráulico')
    controller.agregar_repuesto()

    assert RepuestoFrecuente.select().where(
        RepuestoFrecuente.nombre == 'Filtro hidráulico').exists()
    textos = [
        controller.view.lista_repuestos.item(i).text()
        for i in range(controller.view.lista_repuestos.count())
    ]
    assert 'Filtro hidráulico' in textos


def test_formulario_carga_plantillas_de_la_base(db, qapp, monkeypatch):
    from controladores.ABMEquipos import ServiceFormController
    import modelos.ModeloBase as base

    monkeypatch.setattr(base, 'db', db)
    PlantillaService.create(
        nombre='Frenos especial', modo='reemplazar', tipo='Frenos',
        trabajo='Se cambiaron pastillas.', repuestos='Pastillas de freno')

    formulario = ServiceFormController()
    formulario.id_tabla = 1
    formulario.CargaDatos()

    combo = formulario.view.plantilla
    nombres = [combo.itemText(i) for i in range(combo.count())]
    assert 'Frenos especial' in nombres

    combo.setCurrentIndex(nombres.index('Frenos especial'))

    assert formulario.view.tipo.currentText() == 'Frenos'
    assert 'pastillas' in formulario.view.trabajo.valor().lower()


def test_plantilla_form_crea_y_edita(db, qapp, monkeypatch):
    from controladores.ABMEquipos import PlantillaFormController
    import modelos.ModeloBase as base

    monkeypatch.setattr(base, 'db', db)

    formulario = PlantillaFormController()
    formulario.CargaDatos()
    formulario.view.nombre.setText('Plantilla frenos')
    formulario.view.modo.setCurrentIndex(0)
    formulario.view.tipo.setEditText('Frenos')
    formulario.view.trabajo.setText('Se revisaron frenos.')
    formulario.view.repuestos.setText('Pastillas')
    formulario.grabar()

    plantilla = PlantillaService.get(
        PlantillaService.nombre == 'Plantilla frenos')
    assert plantilla.modo == 'reemplazar'
    assert plantilla.tipo == 'Frenos'
    assert plantilla.activo is True

    edicion = PlantillaFormController()
    edicion.plantilla_id = plantilla.id
    edicion.CargaDatos()
    assert edicion.view.nombre.text() == 'Plantilla frenos'

    edicion.view.nombre.setText('Plantilla frenos v2')
    edicion.view.modo.setCurrentIndex(1)
    edicion.grabar()

    plantilla = PlantillaService.get_by_id(plantilla.id)
    assert plantilla.nombre == 'Plantilla frenos v2'
    assert plantilla.modo == 'agregar'
    assert PlantillaService.select().count() == 1
