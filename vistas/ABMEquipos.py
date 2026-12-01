
import datetime

from PyQt5.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QFormLayout, QGridLayout, QComboBox,
    QCheckBox, QWidget, QTabWidget, QListWidget,
)
from PyQt5.QtGui import QColor
from modelos.Empleados import ValidaEmpleado
from modelos.Equipos import ChoferEquipo, Equipos, ValidaEquipoConTexto
from modelos.Proveedores import ValidaProveedor
from modelos.ModeloBase import reconnect_if_needed
from modelos.Services import (
    MODO_AGREGAR,
    MODO_REEMPLAZAR,
    PLANTILLAS_DEFAULT,
    REPUESTOS_FRECUENTES_DEFAULT,
)
from modelos.Tablas import cboTipoMovil
from pyqt5libs.libs.vistas.VistaBase import VistaBase
from pyqt5libs.libs.vistas.ABM import ABM
from pyqt5libs.pyqt5libs.EntradaTexto import EntradaTexto
from pyqt5libs.pyqt5libs.Botones import Boton
from pyqt5libs.pyqt5libs.EntradaTexto import TextEdit
from pyqt5libs.pyqt5libs.Etiquetas import Etiqueta
from pyqt5libs.pyqt5libs.Fechas import Fecha, RangoFechas
from pyqt5libs.pyqt5libs.Grillas import Grilla
from pyqt5libs.pyqt5libs.utiles import LeerIni, imagen, inicializar_y_capturar_excepciones

FECHA_VACIA = datetime.date(1900, 1, 1)


class FechaOpcional(Fecha):
    """Fecha que tolera NULL en la base.

    ``Fecha`` revienta si el ABM le pasa ``None``. Este control muestra vacío
    el valor nulo y devuelve ``None`` al guardar, para no inventar una fecha.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMinimumDate(FECHA_VACIA)
        self.setSpecialValueText(" ")

    def setFecha(self, fecha=None, format=None):
        if fecha is None:
            self.setDate(FECHA_VACIA)
            return
        super().setFecha(fecha, format)

    def valor(self):
        fecha = self.toPyDate()
        return None if fecha == FECHA_VACIA else fecha


class ABMEquiposView(ABM):
    model = Equipos
    ordenBusqueda = [Equipos.descripcion, Equipos.patente]
    campoClave = Equipos.id
    titulo = "Tabla de Equipos"
    autoincremental = True
    # Con Vencimientos + Services conviene mostrar los dos botones en la barra
    # en vez de esconderlos en "Más acciones".
    agrupar_botones_adicionales = "never"
    if LeerIni("basedatos") == "fg":
        dynamicBackColor = {Equipos.baja.name: {'valor': True, 'color': QColor(128, 128, 128)}}
        camposAMostrar = [Equipos.id, Equipos.descripcion, Equipos.patente, Equipos.baja]
    else:
        dynamicBackColor = {Equipos.activo.name: {'valor': False, 'color': QColor(128, 128, 128)}}
        camposAMostrar = [Equipos.id, Equipos.descripcion, Equipos.patente, Equipos.activo]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
    def ArmaCarga(self):
        layout_codigo = self.ArmaEntrada(Equipos.id)
        self.ArmaEntrada(Equipos.descripcion, layout_codigo)
        self.ArmaEntrada(Equipos.patente, layout_codigo)
        numeros = self.ArmaEntrada(Equipos.nro_chasis)
        self.ArmaEntrada(Equipos.nro_motor, boxlayout=numeros)
        self.ArmaEntrada(Equipos.capacidad_tanque, boxlayout=numeros)
        fecha = self.ArmaEntrada(
            Equipos.fecha_adquisicion, control=FechaOpcional())
        self.ArmaEntrada(Equipos.tipo_movil, boxlayout=fecha, control=cboTipoMovil())
        layout_equipo = self.ArmaEntrada(Equipos.movil_asociado, control=ValidaEquipoConTexto(texto=""), layout=True)
        self.chofer_asignado = ValidaEmpleado(texto="Chofer Asignado", solo_numeros=True, ancho=50)
        layout_equipo.addLayout(self.chofer_asignado)
        self.ArmaEntrada(Equipos.observaciones, control=TextEdit())
        
    def BotonesAdicionales(self):
        self.btn_vencimientos = self.CreaBoton("Vencimientos", imagen_str="vencimiento.png")
        self.horizontalLayout.addWidget(self.btn_vencimientos)
        self.btn_services = self.CreaBoton("Services", imagen_str="maquinas.png")
        self.horizontalLayout.addWidget(self.btn_services)
    
    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def PostClickModifica(self):
        chofer_asignado = ChoferEquipo.ultimo_chofer(self.idtabla)
        if chofer_asignado:
            self.chofer_asignado.setText(chofer_asignado.empleado.id)
        else:
            self.chofer_asignado.setText("")

class MovimientosEquiposView(VistaBase):
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)
        
    @inicializar_y_capturar_excepciones
    def setupUi(self, Form, *args, **kwargs):
        layout_ppal = QVBoxLayout(Form)
        self.setWindowTitle("Movimientos por equipo")
        self.resize(1200, 500)
        
        self.layout_fechas = RangoFechas()
        layout_ppal.addLayout(self.layout_fechas)
        self.layout_fechas.desde_fecha.setFecha(-90)
        
        self.grid_produccion = Grilla()
        cabecera = [
            'Funcionario',
            'Periodo',
            'Fecha',
            'Hora Inicio',
            'Hora Fin',
            'Horas Trabajadas',
            'Tipo de Operación',
            'Producción',
            'Unidad de Producción',
            'Observaciones',
            'Empresa',
            'Predio',
            'Prod/Hr',
            'Lts/Hr',
        ]
        self.grid_produccion.ArmaCabeceras(cabeceras=cabecera)
        layout_ppal.addWidget(self.grid_produccion)
        
        self.grid_combustible = Grilla()
        cabecera = [
            'Fecha', 'Tipo de Combustible', 'Km/Hora', 'Precio por Litro',
            'Ingreso', 'Egreso', 'Consumo', 'Unidad de Negocio', 'Paniol', 'Remito', 'ID'
        ]
        self.grid_combustible.ArmaCabeceras(cabeceras=cabecera)
        layout_ppal.addWidget(self.grid_combustible)
        
        layout_totales = QHBoxLayout()
        lbl_total_combustible = Etiqueta(texto="Total combustible")
        self.total_combustible = EntradaTexto()
        layout_totales.addWidget(lbl_total_combustible)
        layout_totales.addWidget(self.total_combustible)
        
        lbl_total_produccion = Etiqueta(texto="Total produccion")
        self.total_produccion = EntradaTexto()
        layout_totales.addWidget(lbl_total_produccion)
        layout_totales.addWidget(self.total_produccion)
        
        lbl_lts_produccion = Etiqueta(texto="LTs / Prod")
        self.lts_produccion = EntradaTexto()
        layout_totales.addWidget(lbl_lts_produccion)
        layout_totales.addWidget(self.lts_produccion)
        
        layout_ppal.addLayout(layout_totales)

        layout_promedios = QHBoxLayout()
        lbl_produccion_hr = Etiqueta(texto="Prod/Hr")
        self.text_prod_hr = EntradaTexto()
        layout_promedios.addWidget(lbl_produccion_hr)
        layout_promedios.addWidget(self.text_prod_hr)
        
        lbl_ltrs_hr = Etiqueta(texto="Lts/Hr")
        self.text_ltr_hr = EntradaTexto()
        layout_promedios.addWidget(lbl_ltrs_hr)
        layout_promedios.addWidget(self.text_ltr_hr)
        
        layout_ppal.addLayout(layout_promedios)
        
        layout_botones = QHBoxLayout()
        self.btn_exporta = Boton(texto="Exportar", imagen=imagen("79354_excel_icon.png"))
        self.btn_cerrar = Boton(texto="Cerrar", imagen=imagen("close.png"))
        layout_botones.addWidget(self.btn_exporta)
        layout_botones.addWidget(self.btn_cerrar)
        layout_ppal.addLayout(layout_botones)
        
class VencimientosView(VistaBase):
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)
        
    @inicializar_y_capturar_excepciones
    def setupUi(self, Form):
        self.resize(600, 350)
        self.setWindowTitle(f"Vencimientos de ")
        layout_ppal = QVBoxLayout(Form)
        
        self.grid_datos = Grilla()
        self.grid_datos.ArmaCabeceras([
            'Fecha', 'Detalle', 'id'
        ])
        self.grid_datos.columnasHabilitadas = [0, 1]
        layout_ppal.addWidget(self.grid_datos)
        
        layout_botones = QHBoxLayout()
        self.btn_grabar = self.CreaBoton("Guardar", imagen_str="save.png")
        self.btn_borrar = self.CreaBoton("Borrar", imagen_str="delete.png")
        self.btn_cerrar = self.CreaBoton("Salir", imagen_str="close.png")
        layout_botones.addWidget(self.btn_grabar)
        layout_botones.addWidget(self.btn_borrar)
        layout_botones.addWidget(self.btn_cerrar)
        layout_ppal.addLayout(layout_botones)


class ServicesView(VistaBase):
    """Historial de services de un camión.

    La grilla es de solo lectura: los services se cargan y editan en un
    formulario aparte (``ServiceFormView``). Arriba van los datos de
    configuración que definen cuándo vence el próximo service.
    """

    CABECERAS = [
        'Fecha', 'Km', 'Tipo', 'Trabajo realizado', 'Repuestos / insumos',
        'Taller / proveedor', 'Responsable', 'Costo', 'Próximo km',
        'Observaciones', 'id',
    ]
    COL_ID = 'id'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)

    @inicializar_y_capturar_excepciones
    def setupUi(self, Form):
        self.resize(1150, 620)
        self.setWindowTitle("Services de equipo")
        layout_ppal = QVBoxLayout(Form)

        layout_config = QHBoxLayout()
        layout_config.addWidget(Etiqueta(texto="Intervalo (km)"))
        self.intervalo_km = EntradaTexto()
        self.intervalo_km.setMaximumWidth(90)
        layout_config.addWidget(self.intervalo_km)

        layout_config.addWidget(Etiqueta(texto="Aviso (km)"))
        self.aviso_km = EntradaTexto()
        self.aviso_km.setMaximumWidth(90)
        layout_config.addWidget(self.aviso_km)

        self.btn_guardar_config = self.CreaBoton(
            "Guardar intervalo", imagen_str="save.png")
        layout_config.addWidget(self.btn_guardar_config)
        layout_config.addStretch()
        layout_ppal.addLayout(layout_config)

        self.lbl_proximo = Etiqueta(texto="")
        layout_ppal.addWidget(self.lbl_proximo)

        self.grid_datos = Grilla()
        self.grid_datos.columnasOcultas = [self.COL_ID]
        self.grid_datos.ArmaCabeceras(self.CABECERAS)
        layout_ppal.addWidget(self.grid_datos)

        layout_botones = QHBoxLayout()
        self.btn_agregar = self.CreaBoton(
            "Agregar service", imagen_str="new.png")
        self.btn_editar = self.CreaBoton("Editar", imagen_str="edit.png")
        self.btn_borrar = self.CreaBoton("Borrar", imagen_str="delete.png")
        self.btn_configuracion = self.CreaBoton(
            "Configuración", imagen_str="edit.png")
        self.btn_cerrar = self.CreaBoton("Salir", imagen_str="close.png")
        layout_botones.addWidget(self.btn_agregar)
        layout_botones.addWidget(self.btn_editar)
        layout_botones.addWidget(self.btn_borrar)
        layout_botones.addWidget(self.btn_configuracion)
        layout_botones.addWidget(self.btn_cerrar)
        layout_ppal.addLayout(layout_botones)


class ServiceFormView(VistaBase):
    """Alta y edición de un service puntual."""

    TIPOS_SERVICE = [
        '', 'Aceite y filtros', 'Filtros', 'Frenos', 'Neumáticos',
        'Suspensión', 'Motor', 'Eléctrico', 'Correctivo', 'Otro',
    ]
    REPUESTOS_FRECUENTES = REPUESTOS_FRECUENTES_DEFAULT
    # Las plantillas reales viven en la tabla `plantillas_services`. Este
    # listado es solo el fallback para una base sin plantillas cargadas.
    PLANTILLAS = PLANTILLAS_DEFAULT

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)

    @inicializar_y_capturar_excepciones
    def setupUi(self, Form):
        self.resize(640, 730)
        self.setWindowTitle("Service")
        layout_ppal = QVBoxLayout(Form)

        formulario = QFormLayout()
        self.fecha = Fecha(fecha=0)
        formulario.addRow(Etiqueta(texto="Fecha"), self.fecha)

        self.km = EntradaTexto()
        self.km.setPlaceholderText("Ej: 145000")
        formulario.addRow(Etiqueta(texto="Kilometraje"), self.km)

        self.plantilla = QComboBox()
        self.plantilla.addItem('Sin plantilla', None)
        for datos in self.PLANTILLAS:
            self.plantilla.addItem(datos['nombre'], datos.get('id'))
        formulario.addRow(Etiqueta(texto="Plantilla"), self.plantilla)

        self.tipo = QComboBox()
        self.tipo.setEditable(True)
        self.tipo.addItems(self.TIPOS_SERVICE)
        formulario.addRow(Etiqueta(texto="Tipo de service"), self.tipo)

        self.trabajo = TextEdit(alto=70)
        self.trabajo.setPlaceholderText(
            "Ej: Se cambió aceite y filtros. Se revisó tren delantero.")
        formulario.addRow(Etiqueta(texto="Trabajo realizado"), self.trabajo)

        self.repuestos = TextEdit(alto=70)
        self.repuestos.setPlaceholderText(
            "Ej: Filtro de aceite, filtro de combustible, filtro de aire.")
        formulario.addRow(Etiqueta(texto="Repuestos / insumos"), self.repuestos)

        self.chk_repuestos = []
        contenedor_repuestos = QWidget()
        layout_contenedor = QVBoxLayout(contenedor_repuestos)
        layout_contenedor.setContentsMargins(0, 0, 0, 0)
        layout_contenedor.setSpacing(2)
        self.grilla_repuestos = QGridLayout()
        layout_contenedor.addLayout(self.grilla_repuestos)
        self.btn_agregar_repuestos = self.CreaBoton(
            "Agregar seleccionados", imagen_str="new.png")
        layout_contenedor.addWidget(self.btn_agregar_repuestos)
        formulario.addRow(
            Etiqueta(texto="Repuestos frecuentes"), contenedor_repuestos)
        self.cargar_repuestos_frecuentes(self.REPUESTOS_FRECUENTES)

        self.proveedor = ValidaProveedor(texto="Taller / proveedor")
        self.proveedor.lineEditCodigo.setMaximumWidth(120)
        self.proveedor.lineEditCodigo.setPlaceholderText("F2")
        self.proveedor.lineEditCodigo.setToolTip(
            "Código del proveedor o F2/Enter para buscarlo")
        formulario.addRow(self.proveedor)

        self.responsable = ValidaEmpleado(texto="Responsable")
        self.responsable.lineEditCodigo.setMaximumWidth(120)
        self.responsable.lineEditCodigo.setPlaceholderText("F2")
        self.responsable.lineEditCodigo.setToolTip(
            "Código del empleado o F2/Enter para buscarlo")
        formulario.addRow(self.responsable)

        self.costo = EntradaTexto()
        formulario.addRow(Etiqueta(texto="Costo"), self.costo)

        self.proximo_km = EntradaTexto()
        self.proximo_km.setMaximumWidth(140)
        self.lbl_proximo_calculado = Etiqueta(texto="")
        contenedor_proximo = QWidget()
        layout_proximo = QVBoxLayout(contenedor_proximo)
        layout_proximo.setContentsMargins(0, 0, 0, 0)
        layout_proximo.setSpacing(2)
        layout_proximo.addWidget(self.proximo_km)
        layout_proximo.addWidget(self.lbl_proximo_calculado)
        formulario.addRow(
            Etiqueta(texto="Próximo service (km)"), contenedor_proximo)

        self.observaciones = TextEdit(alto=60)
        formulario.addRow(Etiqueta(texto="Observaciones"), self.observaciones)

        layout_ppal.addLayout(formulario)

        layout_botones = QHBoxLayout()
        self.btn_grabar = self.CreaBoton("Guardar", imagen_str="save.png")
        self.btn_cancelar = self.CreaBoton("Cancelar", imagen_str="close.png")
        layout_botones.addWidget(self.btn_grabar)
        layout_botones.addWidget(self.btn_cancelar)
        layout_ppal.addLayout(layout_botones)

    def cargar_repuestos_frecuentes(self, nombres):
        while self.grilla_repuestos.count():
            item = self.grilla_repuestos.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.chk_repuestos = []
        for indice, nombre in enumerate(nombres):
            check = QCheckBox(nombre)
            self.chk_repuestos.append(check)
            self.grilla_repuestos.addWidget(check, indice // 3, indice % 3)


class PlantillasServiceView(VistaBase):
    """Listado de plantillas de service."""

    CABECERAS = [
        'Nombre', 'Modo', 'Tipo', 'Trabajo realizado',
        'Repuestos / insumos', 'Activo', 'id',
    ]
    COL_ID = 'id'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)

    @inicializar_y_capturar_excepciones
    def setupUi(self, Form):
        self.resize(1050, 560)
        self.setWindowTitle("Configuración de services")
        layout_ppal = QVBoxLayout(Form)

        self.tabs = QTabWidget()
        layout_ppal.addWidget(self.tabs)

        tab_plantillas = QWidget()
        layout_plantillas = QVBoxLayout(tab_plantillas)
        self.grid_datos = Grilla()
        self.grid_datos.columnasOcultas = [self.COL_ID]
        self.grid_datos.ArmaCabeceras(self.CABECERAS)
        layout_plantillas.addWidget(self.grid_datos)

        botones_plantillas = QHBoxLayout()
        self.btn_agregar = self.CreaBoton("Agregar", imagen_str="new.png")
        self.btn_editar = self.CreaBoton("Editar", imagen_str="edit.png")
        self.btn_borrar = self.CreaBoton("Borrar", imagen_str="delete.png")
        botones_plantillas.addWidget(self.btn_agregar)
        botones_plantillas.addWidget(self.btn_editar)
        botones_plantillas.addWidget(self.btn_borrar)
        layout_plantillas.addLayout(botones_plantillas)
        self.tabs.addTab(tab_plantillas, "Plantillas")

        tab_repuestos = QWidget()
        layout_repuestos = QVBoxLayout(tab_repuestos)
        self.lista_repuestos = QListWidget()
        layout_repuestos.addWidget(self.lista_repuestos)

        fila_repuesto = QHBoxLayout()
        self.nuevo_repuesto = EntradaTexto()
        self.nuevo_repuesto.setPlaceholderText("Ej: Filtro de hidráulico")
        self.btn_agregar_repuesto = self.CreaBoton(
            "Agregar", imagen_str="new.png")
        self.btn_borrar_repuesto = self.CreaBoton(
            "Eliminar", imagen_str="delete.png")
        fila_repuesto.addWidget(self.nuevo_repuesto)
        fila_repuesto.addWidget(self.btn_agregar_repuesto)
        fila_repuesto.addWidget(self.btn_borrar_repuesto)
        layout_repuestos.addLayout(fila_repuesto)
        self.tabs.addTab(tab_repuestos, "Repuestos frecuentes")

        layout_botones = QHBoxLayout()
        self.btn_cerrar = self.CreaBoton("Salir", imagen_str="close.png")
        layout_botones.addWidget(self.btn_cerrar)
        layout_ppal.addLayout(layout_botones)


class PlantillaFormView(VistaBase):
    """Alta y edición de una plantilla de service."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setupUi(self)

    @inicializar_y_capturar_excepciones
    def setupUi(self, Form):
        self.resize(600, 560)
        self.setWindowTitle("Plantilla de service")
        layout_ppal = QVBoxLayout(Form)

        formulario = QFormLayout()
        self.nombre = EntradaTexto()
        formulario.addRow(Etiqueta(texto="Nombre"), self.nombre)

        self.modo = QComboBox()
        self.modo.addItem("Reemplazar el detalle", MODO_REEMPLAZAR)
        self.modo.addItem("Agregar al detalle", MODO_AGREGAR)
        formulario.addRow(Etiqueta(texto="Modo"), self.modo)

        self.tipo = QComboBox()
        self.tipo.setEditable(True)
        self.tipo.addItems(ServiceFormView.TIPOS_SERVICE)
        formulario.addRow(Etiqueta(texto="Tipo de service"), self.tipo)

        self.trabajo = TextEdit(alto=90)
        formulario.addRow(Etiqueta(texto="Trabajo realizado"), self.trabajo)

        self.repuestos = TextEdit(alto=90)
        formulario.addRow(
            Etiqueta(texto="Repuestos / insumos"), self.repuestos)

        self.activo = QCheckBox("Activa")
        self.activo.setChecked(True)
        formulario.addRow(Etiqueta(texto="Estado"), self.activo)

        layout_ppal.addLayout(formulario)

        layout_botones = QHBoxLayout()
        self.btn_grabar = self.CreaBoton("Guardar", imagen_str="save.png")
        self.btn_cancelar = self.CreaBoton("Cancelar", imagen_str="close.png")
        layout_botones.addWidget(self.btn_grabar)
        layout_botones.addWidget(self.btn_cancelar)
        layout_ppal.addLayout(layout_botones)
        