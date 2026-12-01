# coding=utf-8
"""Previsualiza e importa la planilla de services de camiones."""
from PyQt5.QtGui import QColor

from modelos.ModeloBase import reconnect_if_needed
from pyqt5libs.libs.controladores.ControladorBase import ControladorBase
from pyqt5libs.pyqt5libs import Ventanas
from pyqt5libs.pyqt5libs.utiles import inicializar_y_capturar_excepciones
from utiles.importacion_services_excel import (
    crear_equipos_faltantes,
    ejecutar_importacion,
    patentes_faltantes,
    preparar_importacion,
)
from vistas.ImportarServices import ImportarServicesView

COLOR_ERROR = QColor(255, 205, 205)
COLOR_AVISO = QColor(255, 246, 179)


class ImportarServicesController(ControladorBase):

    archivo = ''

    def __init__(self):
        super().__init__()
        self.view = ImportarServicesView()
        self._filas = []
        self._configuraciones = []
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btn_cancelar.clicked.connect(self.view.reject)
        self.view.btn_importar.clicked.connect(self.importar)
        self.view.chk_crear_equipos.stateChanged.connect(
            self.crear_camiones_faltantes)

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def crear_camiones_faltantes(self, *args, **kwargs):
        if not self.view.chk_crear_equipos.isChecked():
            return

        faltantes = patentes_faltantes(
            self._filas, self._configuraciones)
        if not faltantes:
            return

        detalle = "\n".join(f"- {patente}" for patente in faltantes[:10])
        if len(faltantes) > 10:
            detalle += f"\n- ... y {len(faltantes) - 10} más"
        mensaje = (
            "Se van a crear {} camiones que no existen:\n{}\n\n"
            "Se crean con chasis y motor 'SIN-DATO-<patente>' para "
            "completarlos después desde Equipos.\n\n¿Continuar?"
        ).format(len(faltantes), detalle)

        if Ventanas.showConfirmation(
                "Importar services", mensaje) != Ventanas.SI:
            self.view.chk_crear_equipos.blockSignals(True)
            self.view.chk_crear_equipos.setChecked(False)
            self.view.chk_crear_equipos.blockSignals(False)
            return

        creados = crear_equipos_faltantes(
            self._filas, self._configuraciones)
        if creados:
            Ventanas.showAlert(
                "Importar services",
                "Camiones creados:\n" + "\n".join(creados))
        self.CargaDatos()

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def CargaDatos(self, *args, **kwargs):
        if not self.archivo:
            raise ValueError("No se seleccionó ningún archivo")
        self._filas, self._configuraciones = preparar_importacion(self.archivo)

        self.view.lbl_archivo.setText(f"Archivo: {self.archivo}")
        validos = sum(1 for fila in self._filas if not fila['errores'])
        con_error = len(self._filas) - validos
        configuraciones = sum(
            1 for config in self._configuraciones if not config['errores'])
        resumen = (
            f"{validos} services listos · {con_error} con error · "
            f"{configuraciones} intervalos leídos")

        faltantes = sorted({
            fila['patente'] for fila in self._filas
            if fila['equipo'] is None
        })
        if not validos and faltantes:
            resumen += (
                " · No se encontraron estos camiones en el sistema: "
                + ", ".join(faltantes[:8]))
            if len(faltantes) > 8:
                resumen += f" (+{len(faltantes) - 8} más)"
        self.view.lbl_resumen.setText(resumen)

        detalles = []
        for fila in self._filas:
            for error in fila['errores']:
                detalles.append(
                    f"Fila {fila['fila']} ({fila['patente']}): {error}")
            for aviso in fila['advertencias']:
                detalles.append(
                    f"Fila {fila['fila']} ({fila['patente']}): {aviso}")
        for configuracion in self._configuraciones:
            for error in configuracion['errores']:
                detalles.append(
                    f"Fila {configuracion['fila']} "
                    f"({configuracion['patente']}): {error}")
            for aviso in configuracion['advertencias']:
                detalles.append(
                    f"Fila {configuracion['fila']} "
                    f"({configuracion['patente']}): {aviso}")
        self.view.lbl_detalle.setText("\n".join(detalles[:12]))

        self.view.grid_datos.limpiarGrilla()
        for fila in self._filas:
            if fila['errores']:
                estado = "ERROR: " + "; ".join(fila['errores'])
                color = COLOR_ERROR
            elif fila['advertencias']:
                estado = "AVISO: " + "; ".join(fila['advertencias'])
                color = COLOR_AVISO
            else:
                estado = "OK"
                color = None

            self.view.grid_datos.AgregaItem([
                estado,
                fila['fila'],
                fila['patente'],
                str(fila['equipo']) if fila['equipo'] else '',
                fila['fecha'].strftime('%d/%m/%Y') if fila['fecha'] else '',
                fila['kilometraje'] if fila['kilometraje'] is not None else '',
                fila['trabajo'],
                fila['repuestos'],
                fila['responsable'],
                fila['proveedor'],
                fila['proximo'] if fila['proximo'] is not None else '',
            ], backgroundColor=color)

        for configuracion in self._configuraciones:
            if configuracion['errores']:
                estado = "ERROR: " + "; ".join(configuracion['errores'])
                color = COLOR_ERROR
            elif configuracion['advertencias']:
                estado = "AVISO: " + "; ".join(
                    configuracion['advertencias'])
                color = COLOR_AVISO
            else:
                continue

            self.view.grid_datos.AgregaItem([
                estado,
                configuracion['fila'],
                configuracion['patente'],
                '',
                '',
                '',
                f"Intervalo: {configuracion['intervalo']} km",
                '',
                '',
                '',
                configuracion['intervalo'],
            ], backgroundColor=color)

        self.view.grid_datos.setColumnWidth(0, 380)
        self.view.btn_importar.setEnabled(bool(validos or any(
            not config['errores'] for config in self._configuraciones)))

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def importar(self, *args, **kwargs):
        resumen = ejecutar_importacion(
            self._filas, self._configuraciones)

        lineas = [
            f"Services importados: {resumen['importados']}",
            f"Ya existían: {resumen['existentes']}",
            f"Omitidos por error: {resumen['omitidos']}",
            f"Intervalos configurados: {resumen['configuradas']}",
        ]
        if resumen['advertencias']:
            lineas.append("")
            lineas.append("Avisos:")
            lineas.extend(resumen['advertencias'][:10])
        if resumen['errores']:
            lineas.append("")
            lineas.append("Errores:")
            lineas.extend(resumen['errores'][:10])

        Ventanas.showAlert(
            "Importación de services", "\n".join(lineas))
        self.view.accept()
