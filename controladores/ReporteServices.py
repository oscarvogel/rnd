# coding=utf-8
"""Reporte de próximos services de toda la flota.

Toma el estado calculado por ``modelos.Services.resumen_equipo`` y lo muestra
en una grilla con semáforo. El mismo cálculo alimenta el aviso por mail.
"""
from PyQt5.QtGui import QColor

from modelos.Equipos import Equipos
from modelos.ModeloBase import reconnect_if_needed
from modelos.Services import (
    ESTADO_OK,
    ESTADO_PROXIMO,
    ESTADO_SIN_DATOS,
    ESTADO_VENCIDO,
    ServiceEquipo,
    resumen_equipo,
)
from pyqt5libs.libs.controladores.ControladorBase import ControladorBase
from pyqt5libs.pyqt5libs.utiles import inicializar_y_capturar_excepciones
from vistas.ReporteServices import ReporteServicesView

COLORES_ESTADO = {
    ESTADO_VENCIDO: QColor(255, 150, 150),
    ESTADO_PROXIMO: QColor(255, 232, 120),
}
ORDEN_ESTADO = {
    ESTADO_VENCIDO: 0,
    ESTADO_PROXIMO: 1,
    ESTADO_OK: 2,
    ESTADO_SIN_DATOS: 3,
}


def _fecha(valor):
    return valor.strftime('%d/%m/%Y') if valor else ''


class ReporteServicesController(ControladorBase):

    def __init__(self):
        super().__init__()
        self.view = ReporteServicesView()
        self._filas = []
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btn_cerrar.clicked.connect(self.view.Cerrar)
        self.view.btn_actualizar.clicked.connect(self.CargaDatos)
        self.view.btn_importar.clicked.connect(self.importar_excel)
        self.view.btn_exportar.clicked.connect(self.exportar)
        self.view.cbo_estado.currentIndexChanged.connect(self._mostrar)
        self.view.buscar.textChanged.connect(self._mostrar)
        self.view.grid_datos.doubleClicked.connect(self.editar_equipo)

    def run(self):
        self.CargaDatos()
        self.view.show()

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def CargaDatos(self, *args, **kwargs):
        self._filas = []
        equipos = (
            Equipos.select()
            .where(Equipos.activo == True)
            .order_by(Equipos.descripcion)
        )
        for equipo in equipos:
            resumen = resumen_equipo(equipo.id)
            ultimo = ServiceEquipo.ultimo_service(equipo.id)
            self._filas.append({
                'id': equipo.id,
                'patente': equipo.patente,
                'descripcion': equipo.descripcion,
                'km_actual': resumen.km_actual,
                'fecha_km': resumen.fecha_km,
                'fecha_ultimo': resumen.fecha_ultimo_service,
                'km_ultimo': resumen.km_ultimo_service,
                'intervalo': resumen.intervalo_km,
                'proximo': resumen.proximo_km,
                'restante': resumen.restante_km,
                'estado': resumen.estado,
                'configurado': resumen.configurado,
                'responsable': (
                    str(ultimo.responsable)
                    if ultimo is not None and ultimo.responsable_id else ''),
                'observaciones': (
                    ultimo.observaciones or '') if ultimo is not None else '',
            })
        self._mostrar()

    def _mostrar(self, *args, **kwargs):
        estado = self.view.cbo_estado.currentText()
        texto = self.view.buscar.text().strip().lower()

        filas = sorted(
            self._filas,
            key=lambda fila: (
                ORDEN_ESTADO.get(fila['estado'], 9),
                fila['restante'] if fila['restante'] is not None else 10 ** 12,
                fila['patente'] or '',
            ),
        )

        self.view.grid_datos.limpiarGrilla()
        mostrados = 0
        for fila in filas:
            if estado != 'Todos' and fila['estado'] != estado:
                continue
            if texto and texto not in (
                    f"{fila['patente']} {fila['descripcion']}".lower()):
                continue

            intervalo = fila['intervalo']
            if not fila['configurado']:
                intervalo = f"{intervalo} (default)"

            self.view.grid_datos.AgregaItem([
                fila['patente'] or '',
                fila['descripcion'] or '',
                fila['km_actual'] if fila['km_actual'] is not None else '',
                _fecha(fila['fecha_km']),
                _fecha(fila['fecha_ultimo']),
                fila['km_ultimo'] if fila['km_ultimo'] is not None else '',
                intervalo,
                fila['proximo'] if fila['proximo'] is not None else '',
                fila['restante'] if fila['restante'] is not None else '',
                fila['estado'],
                fila['responsable'],
                fila['observaciones'],
                fila['id'],
            ], backgroundColor=COLORES_ESTADO.get(fila['estado']))
            mostrados += 1

        conteos = {estado_: 0 for estado_ in ORDEN_ESTADO}
        for fila in self._filas:
            if fila['estado'] in conteos:
                conteos[fila['estado']] += 1
        self.view.lbl_resumen.setText(
            "{} vencidos · {} próximos · {} OK · {} sin datos"
            " · mostrando {}".format(
                conteos[ESTADO_VENCIDO],
                conteos[ESTADO_PROXIMO],
                conteos[ESTADO_OK],
                conteos[ESTADO_SIN_DATOS],
                mostrados,
            ))

    @inicializar_y_capturar_excepciones
    def importar_excel(self, *args, **kwargs):
        from PyQt5.QtWidgets import QFileDialog
        from controladores.ImportarServices import ImportarServicesController

        archivo, _filtro = QFileDialog.getOpenFileName(
            self.view,
            "Importar services desde Excel",
            "",
            "Planillas de Excel (*.xlsx)",
        )
        if not archivo:
            return

        controlador = ImportarServicesController()
        controlador.archivo = archivo
        controlador.CargaDatos()
        if controlador.HuboError:
            return

        controlador.exec_(valida_ingreso=False)
        self.CargaDatos()

    @inicializar_y_capturar_excepciones
    def exportar(self, *args, **kwargs):
        self.view.grid_datos.ExportaExcel(
            archivo="proximos_services",
            titulo="Próximos services",
        )

    @inicializar_y_capturar_excepciones
    def editar_equipo(self, *args, **kwargs):
        from controladores.ABMEquipos import ServicesController

        fila = self.view.grid_datos.filaSeleccionada()
        if fila == -1:
            return
        id_equipo = int(self.view.grid_datos.ObtenerItemNumerico(
            fila=fila, col=ReporteServicesView.COL_ID))
        if not id_equipo:
            return

        controlador = ServicesController()
        controlador.id_tabla = id_equipo
        controlador.CargaDatos()
        controlador.exec_(valida_ingreso=False)
        self.CargaDatos()
