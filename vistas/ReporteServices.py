# coding=utf-8
"""Reporte de próximos services de toda la flota."""
from PyQt5.QtWidgets import QVBoxLayout, QHBoxLayout, QComboBox

from pyqt5libs.libs.vistas.VistaBase import VistaBase
from pyqt5libs.pyqt5libs.EntradaTexto import EntradaTexto
from pyqt5libs.pyqt5libs.Etiquetas import Etiqueta
from pyqt5libs.pyqt5libs.Grillas import Grilla
from pyqt5libs.pyqt5libs.utiles import inicializar_y_capturar_excepciones


class ReporteServicesView(VistaBase):

    CABECERAS = [
        'Patente', 'Equipo', 'Km actual', 'Lectura km', 'Último service',
        'Km último', 'Intervalo', 'Próximo km', 'Restan', 'Estado',
        'Último responsable', 'Observaciones', 'id',
    ]
    COL_ID = 'id'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)

    @inicializar_y_capturar_excepciones
    def setupUi(self, Form):
        self.resize(1250, 620)
        self.setWindowTitle("Próximos services")
        layout_ppal = QVBoxLayout(Form)

        filtros = QHBoxLayout()
        filtros.addWidget(Etiqueta(texto="Estado"))
        self.cbo_estado = QComboBox()
        self.cbo_estado.addItems(
            ['Todos', 'VENCIDO', 'PROXIMO', 'OK', 'SIN DATOS'])
        filtros.addWidget(self.cbo_estado)

        filtros.addWidget(Etiqueta(texto="Buscar"))
        self.buscar = EntradaTexto()
        self.buscar.setPlaceholderText("Patente o descripción")
        self.buscar.setMaximumWidth(260)
        filtros.addWidget(self.buscar)

        self.btn_actualizar = self.CreaBoton(
            "Actualizar", imagen_str="search.png")
        filtros.addWidget(self.btn_actualizar)
        filtros.addStretch()
        layout_ppal.addLayout(filtros)

        self.lbl_resumen = Etiqueta(texto="")
        layout_ppal.addWidget(self.lbl_resumen)

        self.grid_datos = Grilla()
        # Sin filas alternadas: el color de estado tiene que verse siempre.
        self.grid_datos.setAlternatingRowColors(False)
        self.grid_datos.columnasOcultas = [self.COL_ID]
        self.grid_datos.ArmaCabeceras(self.CABECERAS)
        layout_ppal.addWidget(self.grid_datos)

        botones = QHBoxLayout()
        self.btn_importar = self.CreaBoton(
            "Importar Excel", imagen_str="save.png")
        self.btn_exportar = self.CreaBoton(
            "Exportar", imagen_str="79354_excel_icon.png")
        self.btn_cerrar = self.CreaBoton("Salir", imagen_str="close.png")
        botones.addWidget(self.btn_importar)
        botones.addWidget(self.btn_exportar)
        botones.addStretch()
        botones.addWidget(self.btn_cerrar)
        layout_ppal.addLayout(botones)
