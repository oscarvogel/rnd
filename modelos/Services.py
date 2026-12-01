# coding=utf-8
"""Control de services de camiones por kilometraje.

El pedido del cliente es llevar el historial de services de cada camión y saber
cuándo toca el próximo, tomando el kilometraje de las cargas de combustible.

Dos decisiones de diseño importantes:

- Las tablas son nuevas y separadas de ``equipos``. No se altera ninguna tabla
  existente.
- El ``ForeignKeyField`` se declara contra el modelo ``Equipos`` y nunca con SQL
  a mano, para que Peewee resuelva el join.
"""
import logging
from dataclasses import dataclass
from datetime import date
from typing import Optional

import peewee

from modelos.Empleados import Empleado
from modelos.Equipos import Equipos
from modelos.ModeloBase import ModeloBase
from modelos.ParametrosSistema import ParamSist
from modelos.Proveedores import Proveedor

PARAM_INTERVALO_DEFAULT_KM = 'services_intervalo_default_km'
INTERVALO_DEFAULT_KM = 10000
PORCENTAJE_AVISO_DEFAULT = 0.10

ESTADO_OK = 'OK'
ESTADO_PROXIMO = 'PROXIMO'
ESTADO_VENCIDO = 'VENCIDO'
ESTADO_SIN_DATOS = 'SIN DATOS'

MODO_REEMPLAZAR = 'reemplazar'
MODO_AGREGAR = 'agregar'


class ConfiguracionService(ModeloBase):
    """Intervalo de service configurado para un camión.

    El intervalo va por camión porque en la planilla del cliente conviven
    camiones con 40.000 km entre services y otros con 10.000 km.
    """

    id = peewee.AutoField(primary_key=True)
    equipo = peewee.ForeignKeyField(
        model=Equipos, unique=True, backref='configuracion_service',
        verbose_name='Equipo')
    intervalo_km = peewee.IntegerField(
        null=False, verbose_name='Intervalo (km)')
    aviso_km = peewee.IntegerField(
        null=False, default=0, verbose_name='Aviso (km)')
    activo = peewee.BooleanField(default=True)

    class Meta:
        table_name = 'configuracion_services'

    @classmethod
    def para_equipo(cls, equipo_id):
        """Config activa del equipo, o ``None`` si todavía no se cargó."""
        return (
            cls.select()
            .where(cls.equipo == equipo_id, cls.activo == True)
            .first()
        )

    def aviso_km_efectivo(self):
        return aviso_km_efectivo(self.intervalo_km, self.aviso_km)


class ServiceEquipo(ModeloBase):
    """Un service realizado a un camión."""

    id = peewee.AutoField(primary_key=True)
    equipo = peewee.ForeignKeyField(
        model=Equipos, index=True, backref='services',
        verbose_name='Equipo')
    fecha = peewee.DateField(null=False, verbose_name='Fecha')
    kilometraje = peewee.IntegerField(
        null=False, verbose_name='Kilometraje')
    tipo = peewee.CharField(
        max_length=50, null=True, verbose_name='Tipo de service')
    trabajo_realizado = peewee.TextField(
        null=True, verbose_name='Trabajo realizado')
    repuestos_insumos = peewee.TextField(
        null=True, verbose_name='Repuestos / insumos')
    proveedor = peewee.ForeignKeyField(
        model=Proveedor, null=True, backref='services_equipo',
        verbose_name='Taller / proveedor')
    responsable = peewee.ForeignKeyField(
        model=Empleado, null=True, backref='services_equipo',
        verbose_name='Responsable')
    costo = peewee.DecimalField(
        max_digits=12, decimal_places=2, null=True, verbose_name='Costo')
    proximo_km = peewee.IntegerField(
        null=True, verbose_name='Próximo service (km)')
    observaciones = peewee.TextField(null=True, verbose_name='Observaciones')

    class Meta:
        table_name = 'services_equipos'
        indexes = (
            (('equipo', 'fecha'), False),
            (('equipo', 'kilometraje'), False),
        )

    @classmethod
    def ultimo_service(cls, equipo_id):
        """Último service del equipo, ordenado por kilometraje real."""
        return (
            cls.select()
            .where(cls.equipo == equipo_id)
            .order_by(cls.kilometraje.desc(), cls.fecha.desc(), cls.id.desc())
            .first()
        )

    def proximo_km_calculado(self):
        """Próximo km: el override manual válido o kilómetros + intervalo."""
        if self.proximo_km and int(self.proximo_km) > int(self.kilometraje):
            return int(self.proximo_km)
        config = ConfiguracionService.para_equipo(self.equipo_id)
        intervalo = (
            int(config.intervalo_km) if config else intervalo_default_km()
        )
        return int(self.kilometraje) + intervalo


class PlantillaService(ModeloBase):
    """Plantilla de carga rápida para un service.

    ``modo`` define qué hace al aplicarla: ``reemplazar`` pisa el tipo y el
    detalle, ``agregar`` suma una línea al trabajo sin borrar lo anterior
    (para el correctivo que se hizo además del preventivo).
    """

    id = peewee.AutoField(primary_key=True)
    nombre = peewee.CharField(
        max_length=100, unique=True, verbose_name='Nombre')
    modo = peewee.CharField(
        max_length=20, default=MODO_REEMPLAZAR, verbose_name='Modo')
    tipo = peewee.CharField(
        max_length=50, null=True, verbose_name='Tipo de service')
    trabajo = peewee.TextField(
        null=True, verbose_name='Trabajo realizado')
    repuestos = peewee.TextField(
        null=True, verbose_name='Repuestos / insumos')
    activo = peewee.BooleanField(default=True)
    orden = peewee.IntegerField(default=0)

    class Meta:
        table_name = 'plantillas_services'
        indexes = (
            (('activo', 'orden'), False),
        )

    @classmethod
    def activas(cls):
        return (
            cls.select()
            .where(cls.activo == True)
            .order_by(cls.orden, cls.nombre)
        )


PLANTILLAS_DEFAULT = [
    {
        'nombre': 'Preventivo: aceite y filtros',
        'modo': MODO_REEMPLAZAR,
        'tipo': 'Aceite y filtros',
        'trabajo': 'Se cambió aceite y filtros.',
        'repuestos': (
            'Aceite motor, Filtro de aceite, Filtro de combustible, '
            'Filtro de trampa'),
        'orden': 10,
    },
    {
        'nombre': 'Preventivo: filtros',
        'modo': MODO_REEMPLAZAR,
        'tipo': 'Filtros',
        'trabajo': 'Se cambiaron los filtros.',
        'repuestos': 'Filtro de aceite, Filtro de combustible, Filtro de aire',
        'orden': 20,
    },
    {
        'nombre': 'Correctivo (agregar al detalle)',
        'modo': MODO_AGREGAR,
        'tipo': 'Correctivo',
        'trabajo': 'Correctivo: ',
        'repuestos': '',
        'orden': 30,
    },
]


class RepuestoFrecuente(ModeloBase):
    """Repuesto que aparece como checkbox en el formulario de service."""

    id = peewee.AutoField(primary_key=True)
    nombre = peewee.CharField(
        max_length=100, unique=True, verbose_name='Nombre')
    activo = peewee.BooleanField(default=True)
    orden = peewee.IntegerField(default=0)

    class Meta:
        table_name = 'repuestos_frecuentes'
        indexes = (
            (('activo', 'orden'), False),
        )

    @classmethod
    def activos(cls):
        return (
            cls.select()
            .where(cls.activo == True)
            .order_by(cls.orden, cls.nombre)
        )


REPUESTOS_FRECUENTES_DEFAULT = [
    'Filtro de aceite',
    'Filtro de combustible',
    'Filtro de aire',
    'Filtro de trampa',
    'Filtro de aire acondicionado',
    'Aceite motor',
]


def asegurar_repuestos_frecuentes():
    """Carga los repuestos frecuentes base si la tabla está vacía."""
    if RepuestoFrecuente.select().count() > 0:
        return
    for indice, nombre in enumerate(REPUESTOS_FRECUENTES_DEFAULT):
        RepuestoFrecuente.create(nombre=nombre, orden=(indice + 1) * 10)


def asegurar_plantillas_service():
    """Carga las plantillas base si la tabla está vacía.

    Es idempotente: si ya hay al menos una plantilla no toca nada, para no
    resucitar las que administración haya borrado.
    """
    if PlantillaService.select().count() > 0:
        return
    for datos in PLANTILLAS_DEFAULT:
        PlantillaService.create(**datos)


@dataclass(frozen=True)
class ResumenService:
    """Estado de service de un equipo, listo para mostrar en el reporte."""

    equipo_id: int
    km_actual: Optional[int]
    fecha_km: Optional[date]
    fecha_ultimo_service: Optional[date]
    km_ultimo_service: Optional[int]
    intervalo_km: int
    proximo_km: Optional[int]
    restante_km: Optional[int]
    estado: str
    configurado: bool


def aviso_km_efectivo(intervalo_km, aviso_km=0):
    """Umbral para marcar "próximo": el configurado o el 10% del intervalo."""
    if aviso_km and int(aviso_km) > 0:
        return int(aviso_km)
    return max(1, int(round(int(intervalo_km or 0) * PORCENTAJE_AVISO_DEFAULT)))


def intervalo_default_km():
    """Intervalo para camiones sin configuración cargada."""
    try:
        valor = ParamSist.ObtenerParametro(
            PARAM_INTERVALO_DEFAULT_KM, str(INTERVALO_DEFAULT_KM))
        return max(1, int(valor))
    except Exception:
        # Base sin la tabla de parámetros (tests, primer arranque): no es un
        # error, se usa el default del código.
        return INTERVALO_DEFAULT_KM


def km_combustible(equipo_id):
    """Último km registrado en cargas de combustible.

    Se importa ``MovimientoCombustible`` de forma diferida para no acoplar el
    modelo de services al de combustible (y evitar ciclos de import).

    Retorna ``(km, fecha)``; ``(None, None)`` si el camión no tiene cargas.
    """
    try:
        from modelos.Combustible import MovimientoCombustible
        registro = (
            MovimientoCombustible.select()
            .where(MovimientoCombustible.equipo == equipo_id)
            .order_by(
                MovimientoCombustible.km_hora.desc(),
                MovimientoCombustible.fecha.desc(),
                MovimientoCombustible.fecha_grabacion.desc(),
            )
            .first()
        )
    except Exception:
        logging.debug(
            "No se pudo leer el km de combustible del equipo %s",
            equipo_id, exc_info=True)
        return None, None

    if registro is None:
        return None, None
    return int(registro.km_hora), registro.fecha


def evaluar_service(equipo_id, ultimo, km_actual, intervalo_km, aviso_km=0,
                    fecha_km=None, configurado=True):
    """Calcula el estado de service a partir del último service y el km.

    Es una función pura (no toca la base) para poder testear las reglas sin
    levantar MySQL.
    """
    intervalo = int(intervalo_km or 0)
    if ultimo is None:
        return ResumenService(
            equipo_id=equipo_id,
            km_actual=km_actual,
            fecha_km=fecha_km,
            fecha_ultimo_service=None,
            km_ultimo_service=None,
            intervalo_km=intervalo,
            proximo_km=None,
            restante_km=None,
            estado=ESTADO_SIN_DATOS,
            configurado=configurado,
        )

    km_ultimo = int(ultimo.kilometraje)
    if km_actual is None or int(km_actual) < km_ultimo:
        km_actual = km_ultimo

    proximo = ultimo.proximo_km
    if proximo and int(proximo) > km_ultimo:
        proximo = int(proximo)
    else:
        # Un "próximo" menor o igual al km del service es un dato roto:
        # se ignora y se calcula con el intervalo.
        proximo = km_ultimo + intervalo
    restante = proximo - int(km_actual)

    umbral = aviso_km_efectivo(intervalo, aviso_km)
    if restante < 0:
        estado = ESTADO_VENCIDO
    elif restante <= umbral:
        estado = ESTADO_PROXIMO
    else:
        estado = ESTADO_OK

    return ResumenService(
        equipo_id=equipo_id,
        km_actual=int(km_actual),
        fecha_km=fecha_km,
        fecha_ultimo_service=ultimo.fecha,
        km_ultimo_service=km_ultimo,
        intervalo_km=intervalo,
        proximo_km=proximo,
        restante_km=restante,
        estado=estado,
        configurado=configurado,
    )


def resumen_equipo(equipo_id):
    """Resumen de service de un camión leyendo la base."""
    config = ConfiguracionService.para_equipo(equipo_id)
    if config is not None:
        intervalo = int(config.intervalo_km)
        aviso = config.aviso_km
        configurado = True
    else:
        intervalo = intervalo_default_km()
        aviso = 0
        configurado = False

    ultimo = ServiceEquipo.ultimo_service(equipo_id)
    km_actual, fecha_km = km_combustible(equipo_id)
    if ultimo is not None and (
            km_actual is None or int(ultimo.kilometraje) > km_actual):
        km_actual, fecha_km = int(ultimo.kilometraje), ultimo.fecha

    return evaluar_service(
        equipo_id=equipo_id,
        ultimo=ultimo,
        km_actual=km_actual,
        intervalo_km=intervalo,
        aviso_km=aviso,
        fecha_km=fecha_km,
        configurado=configurado,
    )
