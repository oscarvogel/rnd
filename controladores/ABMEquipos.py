import datetime
import decimal
import logging
import re
from PyQt5.QtWidgets import QMessageBox
from modelos.Combustible import MovimientoCombustible
from modelos.Empleados import Empleado
from modelos.Equipos import ChoferEquipo, Equipos, Vencimientos
from modelos.ModeloBase import reconnect_if_needed
from modelos.Proveedores import Proveedor
from modelos.Services import (
    INTERVALO_DEFAULT_KM,
    PLANTILLAS_DEFAULT,
    REPUESTOS_FRECUENTES_DEFAULT,
    ConfiguracionService,
    PlantillaService,
    RepuestoFrecuente,
    ServiceEquipo,
    intervalo_default_km,
    resumen_equipo,
)
from pyqt5libs.libs.controladores.ControladorBase import ControladorBase
from pyqt5libs.libs.controladores.ControladorBaseABM import ControladorBaseABM
from pyqt5libs.pyqt5libs import Ventanas
from pyqt5libs.pyqt5libs.Excel import Excel
from pyqt5libs.pyqt5libs.utiles import FormatoFecha, inicializar_y_capturar_excepciones
from vistas.ABMEquipos import (
    ABMEquiposView,
    MovimientosEquiposView,
    PlantillaFormView,
    PlantillasServiceView,
    ServiceFormView,
    ServicesView,
    VencimientosView,
)


def _miles(valor):
    if valor is None:
        return ''
    return f"{int(valor):,}".replace(',', '.')


def _parse_entero(texto):
    digitos = re.sub(r'[^0-9]', '', texto or '')
    if not digitos:
        return None
    return int(digitos)


def _parse_costo(texto):
    texto = (texto or '').strip().replace(' ', '')
    if not texto:
        return None
    if ',' in texto and '.' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    elif ',' in texto:
        texto = texto.replace(',', '.')
    elif re.fullmatch(r'\d{1,3}(\.\d{3})+', texto):
        # "1.500" es mil quinientos, no uno coma cinco.
        texto = texto.replace('.', '')
    try:
        return decimal.Decimal(texto)
    except decimal.InvalidOperation:
        raise ValueError(f"costo inválido '{texto}'")


class ABMEquiposController(ControladorBaseABM):
    model = Equipos
    campoclave = Equipos.id.name
    id_formulario = 662
    
    def __init__(self):
        super().__init__()
        self.view = ABMEquiposView()
        self.view.btnBorrar.setText("Baja")
        self.conectarWidgets()
        
    def conectarWidgets(self):
        super().conectarWidgets()
        self.view.btn_vencimientos.clicked.connect(self.on_click_btn_vencimientos)
        self.view.btn_services.clicked.connect(self.on_click_btn_services)
        
    def onClickBtnBorrar(self):
        row = self.view.tableView.currentRow()
        if row == -1:
            Ventanas.showAlerta("Error", "No hay fila seleccionada")
            return
        
        id_equipo = self.view.tableView.ObtenerItemNumerico(fila=row, col=0)
        if Ventanas.showConfirmation("Sistema", "Deseas dar de baja el registro seleccionado?") == QMessageBox.Ok:
            try:
                equipo = Equipos.get(Equipos.id == id_equipo)
                equipo.activo = False
                equipo.fecha_baja = datetime.datetime.now()
                equipo.save()
                
                Ventanas.showAlert("Sistema", "Registro dado de baja correctamente")
            except Exception as e:
                Ventanas.showAlert("Sistema", f"Error al dar de baja el registro: {e}")
        else:
            Ventanas.showAlert("Sistema", "Eliminacion cancelada por el usuario")

       
    @inicializar_y_capturar_excepciones
    def on_click_btn_vencimientos(self, *args, **kwargs):
        row = self.view.tableView.filaSeleccionada()
        if row == -1:
            Ventanas.showAlert("ERROR", "Debe seleccionar un movil para ver sus vencimientos")
            return
        id = self.view.tableView.ObtenerItemNumerico(fila=row, col=0)
        controlador = VencimientosController()
        controlador.id_tabla = id
        controlador.id_tipo = 'movil'
        controlador.CargaDatos()
        controlador.exec_()

    @inicializar_y_capturar_excepciones
    def on_click_btn_services(self, *args, **kwargs):
        row = self.view.tableView.filaSeleccionada()
        if row == -1:
            Ventanas.showAlert("ERROR", "Debe seleccionar un móvil para ver sus services")
            return
        id = int(self.view.tableView.ObtenerItemNumerico(fila=row, col=0))
        controlador = ServicesController()
        controlador.id_tabla = id
        controlador.CargaDatos()
        # El permiso ya se validó al entrar a Equipos: el diálogo hereda ese
        # acceso y no vuelve a pedir un formulario propio.
        controlador.exec_(valida_ingreso=False)
    
    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def onClickBtnAceptar(self, *args, **kwargs):
        if not self.model:
            Ventanas.showAlert("Sistema", "Debes establecer un modelo a actualizar")
            return
        if self.campoclave is None:
            Ventanas.showAlert("Sistema", "Debes establecer un campo clave a actualizar")
            return
        if not self.onPreClickAceptar():
            self.onPostClickAceptar()
            return

        with self.model._meta.database.atomic():
            if self.view.tipo == 'M':
                dato = self.model.get_by_id(
                    self.view.controles[self.campoclave].text()
                )
            else:
                dato = self.model()

            for control in self.view.controles:
                dato.__data__[control] = self.view.controles[control].valor()

            dato.save(force_insert=self.view.tipo == 'A')
            id_equipo = dato.id
            chofer_id = self.view.chofer_asignado.valor()
            ultimo_chofer = ChoferEquipo.ultimo_chofer(id_equipo)

            if ultimo_chofer and str(ultimo_chofer.empleado.id) != str(chofer_id or ""):
                ultimo_chofer.fecha_fin = datetime.date.today() - datetime.timedelta(days=1)
                ultimo_chofer.save()

            if chofer_id and (
                not ultimo_chofer
                or str(ultimo_chofer.empleado.id) != str(chofer_id)
            ):
                ChoferEquipo.create(
                    movil=id_equipo,
                    empleado=chofer_id,
                    fecha_inicio=datetime.date.today()
                )

            self.view.idtabla = id_equipo

        self.view.btnAceptarClicked()
        self.onPostClickAceptar()
           
    
class VencimientosController(ControladorBase):
    
    id_tabla = 0
    id_tipo = ''
    
    def __init__(self):
        super().__init__()
        self.view = VencimientosView()
        self.conectarWidgets()
        
    def conectarWidgets(self):
        self.view.btn_cerrar.clicked.connect(self.view.Cerrar)
        self.view.btn_grabar.clicked.connect(self.grabar)
        self.view.btn_borrar.clicked.connect(self.borrar)
        
    @inicializar_y_capturar_excepciones
    def grabar(self, *args, **kwargs):
        ids_existentes = set()
        
        # Obtener todos los vencimientos existentes de una sola vez (optimización)
        if self.id_tipo == 'movil':
            vencimientos_existentes = Vencimientos.select().where(Vencimientos.movil == self.id_tabla)
        else:
            vencimientos_existentes = Vencimientos.select().where(Vencimientos.personal == self.id_tabla)

        ids_existentes = {v.id for v in vencimientos_existentes}

        nuevos_o_actualizados = set()

        with Vencimientos._meta.database.atomic():  # Usamos una transacción
            for row in range(self.view.grid_datos.rowCount()):
                id = self.view.grid_datos.ObtenerItemNumerico(fila=row, col='id')
                fecha = self.view.grid_datos.ObtenerItemFecha(fila=row, col='Fecha')
                detalle = self.view.grid_datos.ObtenerItem(fila=row, col='Detalle')

                # Si id está presente y existe en BD: actualizamos
                if id and id in ids_existentes:
                    vencimiento = Vencimientos.get_by_id(id)
                else:
                    # Si no, creamos uno nuevo
                    vencimiento = Vencimientos()

                    # Asignar según tipo
                    if self.id_tipo == 'movil':
                        vencimiento.movil = self.id_tabla
                    else:
                        vencimiento.personal = self.id_tabla

                vencimiento.fecha_vencimiento = fecha
                vencimiento.descripcion = detalle
                vencimiento.save()

                nuevos_o_actualizados.add(vencimiento.id)
        self.view.Cerrar()
    
    @inicializar_y_capturar_excepciones
    def CargaDatos(self, *args, **kwargs):
        self.view.grid_datos.limpiarGrilla()
        vencimientos = Vencimientos.select()
        if self.id_tipo == 'movil':
            vencimientos = vencimientos.where(
                Vencimientos.movil == self.id_tabla
            )
        else:
            vencimientos = vencimientos.where(
                Vencimientos.personal == self.id_tabla
            )
        for vencimiento in vencimientos:
            self.view.grid_datos.AgregaItem([
                vencimiento.fecha_vencimiento, vencimiento.descripcion, vencimiento.id
            ])
    
    @inicializar_y_capturar_excepciones
    def borrar(self, *args, **kwargs):
        """borra un vencimiento seleccionado
        """
        row = self.view.grid_datos.filaSeleccionada()
        if row == -1:
            Ventanas.showAlert("Sistema", "Debe seleccionar un vencimiento a borrar")
            return

        id_vencimiento = self.view.grid_datos.ObtenerItemNumerico(fila=row, col='id')

        if Ventanas.showConfirmation("Sistema", "Desea borrar el vencimiento seleccionado?") == Ventanas.SI:
            vencimiento = Vencimientos.get_by_id(id_vencimiento)
            vencimiento.delete_instance()
            self.CargaDatos()


class ServicesController(ControladorBase):

    id_tabla = 0

    def __init__(self):
        super().__init__()
        self.view = ServicesView()
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btn_cerrar.clicked.connect(self.view.Cerrar)
        self.view.btn_guardar_config.clicked.connect(self.grabar_config)
        self.view.btn_borrar.clicked.connect(self.borrar)
        self.view.btn_agregar.clicked.connect(self.agregar_service)
        self.view.btn_editar.clicked.connect(self.editar_service)
        self.view.btn_configuracion.clicked.connect(self.administrar_plantillas)
        self.view.grid_datos.doubleClicked.connect(self.editar_service)

    @inicializar_y_capturar_excepciones
    def administrar_plantillas(self, *args, **kwargs):
        controlador = PlantillasServiceController()
        controlador.CargaDatos()
        controlador.exec_(valida_ingreso=False)

    def _texto(self, fila, columna):
        indice = self.view.grid_datos.cabeceras.index(columna)
        item = self.view.grid_datos.item(fila, indice)
        return item.text().strip() if item else ''

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def CargaDatos(self, *args, **kwargs):
        equipo = Equipos.get_by_id(self.id_tabla)
        self.view.setWindowTitle(f"Services de {equipo}")

        config = ConfiguracionService.para_equipo(self.id_tabla)
        if config is not None:
            intervalo = config.intervalo_km
            aviso = config.aviso_km
        else:
            intervalo = intervalo_default_km()
            aviso = 0
        self.view.intervalo_km.setText(str(intervalo))
        self.view.aviso_km.setText(str(aviso) if aviso else '')

        self.view.grid_datos.limpiarGrilla()
        services = (
            ServiceEquipo.select()
            .where(ServiceEquipo.equipo == self.id_tabla)
            .order_by(ServiceEquipo.fecha, ServiceEquipo.id)
        )
        for service in services:
            self.view.grid_datos.AgregaItem([
                service.fecha,
                service.kilometraje,
                service.tipo or '',
                service.trabajo_realizado or '',
                service.repuestos_insumos or '',
                service.proveedor.razon_social if service.proveedor else '',
                service.responsable.nombre if service.responsable else '',
                service.costo if service.costo is not None else '',
                service.proximo_km if service.proximo_km else '',
                service.observaciones or '',
                service.id,
            ])
        self.actualizar_resumen()

    @inicializar_y_capturar_excepciones
    def actualizar_resumen(self, *args, **kwargs):
        resumen = resumen_equipo(self.id_tabla)
        partes = []
        if resumen.km_actual is not None:
            texto_km = f"Km actual: {_miles(resumen.km_actual)}"
            if resumen.fecha_km:
                texto_km += f" ({resumen.fecha_km.strftime('%d/%m/%Y')})"
            partes.append(texto_km)
        if resumen.proximo_km is None:
            partes.append("Sin services cargados")
        else:
            partes.append(f"Próximo: {_miles(resumen.proximo_km)} km")
            partes.append(f"Restan: {_miles(resumen.restante_km)} km")
            partes.append(resumen.estado)
        self.view.lbl_proximo.setText('  ·  '.join(partes))

    @inicializar_y_capturar_excepciones
    def agregar_service(self, *args, **kwargs):
        self._abrir_formulario(0)

    @inicializar_y_capturar_excepciones
    def editar_service(self, *args, **kwargs):
        fila = self.view.grid_datos.filaSeleccionada()
        if fila == -1:
            return
        id_service = _parse_entero(self._texto(fila, ServicesView.COL_ID))
        if not id_service:
            return
        self._abrir_formulario(id_service)

    def _abrir_formulario(self, service_id):
        controlador = ServiceFormController()
        controlador.id_tabla = self.id_tabla
        controlador.service_id = service_id
        controlador.CargaDatos()
        controlador.exec_(valida_ingreso=False)
        self.CargaDatos()

    def _guardar_config(self, intervalo, aviso):
        config, _creado = ConfiguracionService.get_or_create(
            equipo=self.id_tabla,
            defaults={
                'intervalo_km': intervalo,
                'aviso_km': aviso,
                'activo': True,
            },
        )
        cambios = False
        if int(config.intervalo_km) != intervalo:
            config.intervalo_km = intervalo
            cambios = True
        if int(config.aviso_km or 0) != aviso:
            config.aviso_km = aviso
            cambios = True
        if not config.activo:
            config.activo = True
            cambios = True
        if cambios:
            config.save()

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def grabar_config(self, *args, **kwargs):
        intervalo = _parse_entero(self.view.intervalo_km.text())
        if not intervalo or intervalo <= 0:
            Ventanas.showAlert(
                "Sistema", "El intervalo de service debe ser mayor a cero")
            return
        aviso = _parse_entero(self.view.aviso_km.text()) or 0

        self._guardar_config(intervalo, aviso)
        Ventanas.showAlert("Sistema", "Intervalo de service guardado")
        self.actualizar_resumen()

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def borrar(self, *args, **kwargs):
        fila = self.view.grid_datos.filaSeleccionada()
        if fila == -1:
            Ventanas.showAlert("Sistema", "Debe seleccionar un service para borrar")
            return

        id_service = _parse_entero(self._texto(fila, ServicesView.COL_ID))
        if not id_service:
            return
        if Ventanas.showConfirmation(
                "Sistema",
                "¿Desea borrar el service seleccionado?") != Ventanas.SI:
            return

        service = ServiceEquipo.get_by_id(id_service)
        service.delete_instance()
        self.CargaDatos()


class ServiceFormController(ControladorBase):

    id_tabla = 0
    service_id = 0
    intervalo_km = INTERVALO_DEFAULT_KM

    def __init__(self):
        super().__init__()
        self.view = ServiceFormView()
        self._plantillas = [dict(datos) for datos in PLANTILLAS_DEFAULT]
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btn_grabar.clicked.connect(self.grabar)
        self.view.btn_cancelar.clicked.connect(self.view.reject)
        self.view.btn_agregar_repuestos.clicked.connect(
            self.agregar_repuestos)
        self.view.plantilla.currentIndexChanged.connect(
            self.aplicar_plantilla)
        self.view.km.textChanged.connect(self.actualizar_proximo_automatico)
        self.view.proximo_km.textChanged.connect(
            self.actualizar_proximo_automatico)

    def actualizar_proximo_automatico(self, *args, **kwargs):
        """Muestra el próximo km calculado sin grabar un valor fijo."""
        if self.view.proximo_km.text().strip():
            self.view.lbl_proximo_calculado.setText("Manual")
            self.view.proximo_km.setPlaceholderText("")
            return

        km = _parse_entero(self.view.km.text())
        if km is None:
            self.view.lbl_proximo_calculado.setText(
                f"Automático: km + {_miles(self.intervalo_km)} km")
            self.view.proximo_km.setPlaceholderText("Automático")
            return

        proximo = int(km) + int(self.intervalo_km)
        self.view.lbl_proximo_calculado.setText(
            f"Automático: {_miles(km)} + {_miles(self.intervalo_km)} = "
            f"{_miles(proximo)} km")
        self.view.proximo_km.setPlaceholderText(f"Automático: {_miles(proximo)}")

    def _cargar_plantillas(self):
        """Trae las plantillas de la base; si no hay, deja las de fábrica."""
        try:
            filas = list(PlantillaService.activas())
        except Exception:
            logging.debug(
                "No se pudieron leer las plantillas de service",
                exc_info=True)
            filas = []

        if not filas:
            self._plantillas = [dict(datos) for datos in PLANTILLAS_DEFAULT]
            return

        self._plantillas = [
            {
                'id': fila.id,
                'nombre': fila.nombre,
                'modo': fila.modo,
                'tipo': fila.tipo or '',
                'trabajo': fila.trabajo or '',
                'repuestos': fila.repuestos or '',
            }
            for fila in filas
        ]
        self.view.plantilla.blockSignals(True)
        self.view.plantilla.clear()
        self.view.plantilla.addItem('Sin plantilla', None)
        for plantilla in self._plantillas:
            self.view.plantilla.addItem(
                plantilla['nombre'], plantilla.get('id'))
        self.view.plantilla.blockSignals(False)

    def _cargar_repuestos_frecuentes(self):
        """Trae los repuestos frecuentes de la base; si no hay, los de fábrica."""
        try:
            nombres = [fila.nombre for fila in RepuestoFrecuente.activos()]
        except Exception:
            logging.debug(
                "No se pudieron leer los repuestos frecuentes",
                exc_info=True)
            nombres = []
        if not nombres:
            nombres = list(REPUESTOS_FRECUENTES_DEFAULT)
        self.view.cargar_repuestos_frecuentes(nombres)

    @inicializar_y_capturar_excepciones
    def aplicar_plantilla(self, indice, *args, **kwargs):
        if indice <= 0:
            return
        plantilla = self._plantillas[indice - 1]
        modo = plantilla.get('modo', 'reemplazar')

        if modo == 'reemplazar':
            if self.view.trabajo.valor().strip():
                if Ventanas.showConfirmation(
                        "Sistema",
                        "¿Reemplazar el detalle cargado con la plantilla?") != Ventanas.SI:
                    self.view.plantilla.setCurrentIndex(0)
                    return
            self.view.tipo.setEditText(plantilla.get('tipo', ''))
            self.view.trabajo.setText(plantilla.get('trabajo', ''))
            self.view.repuestos.setText(plantilla.get('repuestos', ''))
        else:
            actual = self.view.trabajo.valor().rstrip()
            texto = plantilla.get('trabajo', '')
            self.view.trabajo.setText(
                f"{actual}\n{texto}" if actual else texto)
            if not self.view.tipo.currentText().strip():
                self.view.tipo.setEditText(plantilla.get('tipo', ''))
            self.view.trabajo.setFocus()

        self.view.plantilla.setCurrentIndex(0)

    def agregar_repuestos(self, *args, **kwargs):
        seleccionados = [
            check.text() for check in self.view.chk_repuestos
            if check.isChecked()
        ]
        if not seleccionados:
            return
        actual = self.view.repuestos.valor().strip().strip(',')
        texto = ', '.join(seleccionados)
        self.view.repuestos.setText(
            f"{actual}, {texto}" if actual else texto)
        for check in self.view.chk_repuestos:
            check.setChecked(False)

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def CargaDatos(self, *args, **kwargs):
        self._cargar_plantillas()
        self._cargar_repuestos_frecuentes()
        config = ConfiguracionService.para_equipo(self.id_tabla)
        self.intervalo_km = (
            int(config.intervalo_km) if config else intervalo_default_km())

        if not self.service_id:
            self.view.setWindowTitle("Nuevo service")
            self.view.fecha.setFecha(datetime.date.today())
            self.actualizar_proximo_automatico()
            return

        service = ServiceEquipo.get_by_id(self.service_id)
        if int(service.equipo_id) != int(self.id_tabla):
            raise ValueError("El service no pertenece a este equipo")

        self.view.setWindowTitle(
            f"Service del {service.fecha.strftime('%d/%m/%Y')}")
        self.view.fecha.setFecha(service.fecha)
        self.view.km.setText(str(service.kilometraje))
        self.view.tipo.setEditText(service.tipo or '')
        self.view.trabajo.setText(service.trabajo_realizado or '')
        self.view.repuestos.setText(service.repuestos_insumos or '')
        self.view.costo.setText(
            str(service.costo) if service.costo is not None else '')
        self.view.proximo_km.setText(
            str(service.proximo_km) if service.proximo_km else '')
        self.view.observaciones.setText(service.observaciones or '')

        if service.proveedor_id:
            self.view.proveedor.setText(service.proveedor_id)
            self.view.proveedor.textNombre.setText(str(service.proveedor))
        if service.responsable_id:
            self.view.responsable.setText(service.responsable_id)
            self.view.responsable.textNombre.setText(str(service.responsable))

        self.actualizar_proximo_automatico()

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def grabar(self, *args, **kwargs):
        km = _parse_entero(self.view.km.text())
        if km is None:
            Ventanas.showAlert("Sistema", "El kilometraje es obligatorio")
            return
        try:
            costo = _parse_costo(self.view.costo.text())
        except ValueError as exc:
            Ventanas.showAlert("Sistema", str(exc))
            return

        proveedor_id = _parse_entero(self.view.proveedor.valor())
        responsable_id = _parse_entero(self.view.responsable.valor())
        if proveedor_id and not Proveedor.select().where(
                Proveedor.id == proveedor_id).exists():
            Ventanas.showAlert("Sistema", "El proveedor no existe")
            return
        if responsable_id and not Empleado.select().where(
                Empleado.id == responsable_id).exists():
            Ventanas.showAlert("Sistema", "El responsable no existe")
            return

        if self.service_id:
            service = ServiceEquipo.get_by_id(self.service_id)
            if int(service.equipo_id) != int(self.id_tabla):
                raise ValueError("El service no pertenece a este equipo")
        else:
            service = ServiceEquipo(equipo=self.id_tabla)

        service.fecha = self.view.fecha.valor()
        service.kilometraje = km
        service.tipo = self.view.tipo.currentText().strip()[:50] or None
        service.trabajo_realizado = self.view.trabajo.valor().strip() or None
        service.repuestos_insumos = self.view.repuestos.valor().strip() or None
        service.proveedor = proveedor_id
        service.responsable = responsable_id
        service.costo = costo
        service.proximo_km = _parse_entero(self.view.proximo_km.text())
        service.observaciones = self.view.observaciones.valor().strip() or None
        service.save()
        self.view.accept()


class PlantillasServiceController(ControladorBase):
    """Administración de las plantillas de service."""

    def __init__(self):
        super().__init__()
        self.view = PlantillasServiceView()
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btn_cerrar.clicked.connect(self.view.Cerrar)
        self.view.btn_agregar.clicked.connect(self.agregar)
        self.view.btn_editar.clicked.connect(self.editar)
        self.view.btn_borrar.clicked.connect(self.borrar)
        self.view.btn_agregar_repuesto.clicked.connect(self.agregar_repuesto)
        self.view.btn_borrar_repuesto.clicked.connect(self.borrar_repuesto)
        self.view.grid_datos.doubleClicked.connect(self.editar)

    def _texto(self, fila, columna):
        indice = self.view.grid_datos.cabeceras.index(columna)
        item = self.view.grid_datos.item(fila, indice)
        return item.text().strip() if item else ''

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def CargaDatos(self, *args, **kwargs):
        self.view.grid_datos.limpiarGrilla()
        plantillas = PlantillaService.select().order_by(
            PlantillaService.orden, PlantillaService.nombre)
        for plantilla in plantillas:
            self.view.grid_datos.AgregaItem([
                plantilla.nombre,
                plantilla.modo,
                plantilla.tipo or '',
                plantilla.trabajo or '',
                plantilla.repuestos or '',
                plantilla.activo,
                plantilla.id,
            ])
        self._cargar_repuestos()

    def _cargar_repuestos(self):
        self.view.lista_repuestos.clear()
        repuestos = RepuestoFrecuente.select().order_by(
            RepuestoFrecuente.orden, RepuestoFrecuente.nombre)
        for repuesto in repuestos:
            self.view.lista_repuestos.addItem(repuesto.nombre)

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def agregar_repuesto(self, *args, **kwargs):
        nombre = self.view.nuevo_repuesto.text().strip()
        if not nombre:
            Ventanas.showAlert("Sistema", "Escribí el nombre del repuesto")
            return
        if RepuestoFrecuente.select().where(
                RepuestoFrecuente.nombre == nombre).exists():
            Ventanas.showAlert("Sistema", "Ese repuesto ya existe")
            return

        ordenes = [
            fila.orden
            for fila in RepuestoFrecuente.select(RepuestoFrecuente.orden)
        ]
        RepuestoFrecuente.create(
            nombre=nombre, orden=(max(ordenes) if ordenes else 0) + 10)
        self.view.nuevo_repuesto.clear()
        self._cargar_repuestos()

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def borrar_repuesto(self, *args, **kwargs):
        item = self.view.lista_repuestos.currentItem()
        if item is None:
            Ventanas.showAlert(
                "Sistema", "Seleccioná un repuesto para eliminar")
            return
        if Ventanas.showConfirmation(
                "Sistema",
                "¿Desea eliminar el repuesto seleccionado?") != Ventanas.SI:
            return

        RepuestoFrecuente.get(
            RepuestoFrecuente.nombre == item.text()).delete_instance()
        self._cargar_repuestos()

    @inicializar_y_capturar_excepciones
    def agregar(self, *args, **kwargs):
        self._abrir_formulario(0)

    @inicializar_y_capturar_excepciones
    def editar(self, *args, **kwargs):
        fila = self.view.grid_datos.filaSeleccionada()
        if fila == -1:
            return
        id_plantilla = _parse_entero(
            self._texto(fila, PlantillasServiceView.COL_ID))
        if id_plantilla:
            self._abrir_formulario(id_plantilla)

    def _abrir_formulario(self, plantilla_id):
        controlador = PlantillaFormController()
        controlador.plantilla_id = plantilla_id
        controlador.CargaDatos()
        controlador.exec_(valida_ingreso=False)
        self.CargaDatos()

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def borrar(self, *args, **kwargs):
        fila = self.view.grid_datos.filaSeleccionada()
        if fila == -1:
            Ventanas.showAlert(
                "Sistema", "Debe seleccionar una plantilla para borrar")
            return

        id_plantilla = _parse_entero(
            self._texto(fila, PlantillasServiceView.COL_ID))
        if not id_plantilla:
            return
        if Ventanas.showConfirmation(
                "Sistema",
                "¿Desea borrar la plantilla seleccionada?") != Ventanas.SI:
            return

        PlantillaService.get_by_id(id_plantilla).delete_instance()
        self.CargaDatos()


class PlantillaFormController(ControladorBase):

    plantilla_id = 0

    def __init__(self):
        super().__init__()
        self.view = PlantillaFormView()
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btn_grabar.clicked.connect(self.grabar)
        self.view.btn_cancelar.clicked.connect(self.view.reject)

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def CargaDatos(self, *args, **kwargs):
        if not self.plantilla_id:
            self.view.setWindowTitle("Nueva plantilla")
            self.view.modo.setCurrentIndex(0)
            self.view.activo.setChecked(True)
            return

        plantilla = PlantillaService.get_by_id(self.plantilla_id)
        self.view.setWindowTitle(f"Plantilla: {plantilla.nombre}")
        self.view.nombre.setText(plantilla.nombre)
        indice = self.view.modo.findData(plantilla.modo)
        self.view.modo.setCurrentIndex(indice if indice >= 0 else 0)
        self.view.tipo.setEditText(plantilla.tipo or '')
        self.view.trabajo.setText(plantilla.trabajo or '')
        self.view.repuestos.setText(plantilla.repuestos or '')
        self.view.activo.setChecked(plantilla.activo)

    @reconnect_if_needed
    @inicializar_y_capturar_excepciones
    def grabar(self, *args, **kwargs):
        nombre = self.view.nombre.text().strip()
        if not nombre:
            Ventanas.showAlert("Sistema", "El nombre es obligatorio")
            return

        consulta = PlantillaService.select().where(
            PlantillaService.nombre == nombre)
        if self.plantilla_id:
            consulta = consulta.where(
                PlantillaService.id != self.plantilla_id)
        if consulta.exists():
            Ventanas.showAlert(
                "Sistema", "Ya existe una plantilla con ese nombre")
            return

        if self.plantilla_id:
            plantilla = PlantillaService.get_by_id(self.plantilla_id)
        else:
            plantilla = PlantillaService()
            ordenes = [
                fila.orden
                for fila in PlantillaService.select(PlantillaService.orden)
            ]
            plantilla.orden = (max(ordenes) if ordenes else 0) + 10

        plantilla.nombre = nombre
        plantilla.modo = self.view.modo.currentData()
        plantilla.tipo = self.view.tipo.currentText().strip()[:50] or None
        plantilla.trabajo = self.view.trabajo.valor().strip() or None
        plantilla.repuestos = self.view.repuestos.valor().strip() or None
        plantilla.activo = self.view.activo.isChecked()
        plantilla.save()
        self.view.accept()