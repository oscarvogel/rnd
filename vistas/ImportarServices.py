# coding=utf-8
"""Vista previa de la importación de services desde Excel."""
from PyQt5.QtWidgets import QVBoxLayout, QHBoxLayout, QCheckBox

from pyqt5libs.libs.vistas.VistaBase import VistaBase
from pyqt5libs.pyqt5libs.Etiquetas import Etiqueta
from pyqt5libs.pyqt5libs.Grillas import Grilla
from pyqt5libs.pyqt5libs.utiles import inicializar_y_capturar_excepciones


class ImportarServicesView(VistaBase):

    CABECERAS = [
        'Estado', 'Fila', 'Patente', 'Equipo', 'Fecha', 'Km',
        'Trabajo realizado', 'Repuestos', 'Responsable', 'Taller',
        'Próximo km',
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)

    @inicializar_y_capturar_excepciones
    def setupUi(self, Form):
        self.resize(1300, 600)
        self.setWindowTitle("Importar services desde Excel")
        layout_ppal = QVBoxLayout(Form)

        self.lbl_archivo = Etiqueta(texto="")
        layout_ppal.addWidget(self.lbl_archivo)

        self.lbl_resumen = Etiqueta(texto="")
        layout_ppal.addWidget(self.lbl_resumen)

        self.lbl_detalle = Etiqueta(texto="")
        self.lbl_detalle.setWordWrap(True)
        layout_ppal.addWidget(self.lbl_detalle)

        self.chk_crear_equipos = QCheckBox(
            "Crear los camiones que no existan "
            "(con datos provisorios para completar después)")
        layout_ppal.addWidget(self.chk_crear_equipos)

        self.grid_datos = Grilla()
        self.grid_datos.ArmaCabeceras(self.CABECERAS)
        layout_ppal.addWidget(self.grid_datos)

        layout_botones = QHBoxLayout()
        self.btn_importar = self.CreaBoton(
            "Importar", imagen_str="save.png")
        self.btn_cancelar = self.CreaBoton(
            "Cancelar", imagen_str="close.png")
        layout_botones.addWidget(self.btn_importar)
        layout_botones.addWidget(self.btn_cancelar)
        layout_ppal.addLayout(layout_botones)
