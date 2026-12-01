# coding=utf-8
"""Importación de la planilla de services de camiones.

El cliente trae un Excel con dos hojas:

- *Historial de services*: una fila por service.
- *Próximos services*: de ahí se toma el intervalo (km) configurado por
  camión. El resto de esa hoja es calculado y no se importa.

El importador no inventa datos: valida cada fila, informa lo que no pudo
resolver y nunca borra services existentes.
"""
import datetime
import decimal
import re
import unicodedata

import openpyxl

from modelos.Empleados import Empleado
from modelos.Equipos import Equipos
from modelos.Proveedores import Proveedor
from modelos.Services import ConfiguracionService, ServiceEquipo


def _texto(valor):
    if valor is None:
        return ''
    return str(valor).strip()


def _normalizar(valor):
    texto = _texto(valor).lower()
    texto = unicodedata.normalize('NFKD', texto)
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', texto).strip()


def normalizar_patente(valor):
    """Deja solo letras y números, en mayúsculas: 'AH 524-RN' -> 'AH524RN'."""
    return re.sub(r'[^A-Z0-9]', '', _normalizar(valor).upper())


def _fecha(valor):
    if isinstance(valor, datetime.datetime):
        return valor.date()
    if isinstance(valor, datetime.date):
        return valor
    texto = _texto(valor).replace('-', '/')
    for formato in ('%d/%m/%Y', '%d/%m/%y', '%Y/%m/%d'):
        try:
            return datetime.datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def _entero(valor):
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return int(round(valor))
    digitos = re.sub(r'[^0-9]', '', _texto(valor))
    return int(digitos) if digitos else None


def _decimal(valor):
    if isinstance(valor, decimal.Decimal):
        return valor
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return decimal.Decimal(str(valor))
    texto = _texto(valor).replace(' ', '')
    if not texto:
        return None
    if ',' in texto and '.' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    elif ',' in texto:
        texto = texto.replace(',', '.')
    try:
        return decimal.Decimal(texto)
    except decimal.InvalidOperation:
        return None


def _detectar_columnas_historial(encabezados):
    columnas = {}
    for indice, texto in enumerate(encabezados):
        nombre = _normalizar(texto)
        if not nombre:
            continue
        if 'fecha' in nombre:
            columnas.setdefault('fecha', indice)
        elif 'patente' in nombre or 'camion' in nombre:
            columnas.setdefault('patente', indice)
        elif 'kilometraje' in nombre or nombre.startswith('km'):
            columnas.setdefault('kilometraje', indice)
        elif 'tipo' in nombre:
            columnas.setdefault('tipo', indice)
        elif 'trabajo' in nombre:
            columnas.setdefault('trabajo', indice)
        elif 'repuesto' in nombre:
            columnas.setdefault('repuestos', indice)
        elif 'taller' in nombre or 'proveedor' in nombre:
            columnas.setdefault('proveedor', indice)
        elif 'responsable' in nombre:
            columnas.setdefault('responsable', indice)
        elif 'proximo' in nombre:
            columnas.setdefault('proximo', indice)
        elif 'costo' in nombre:
            columnas.setdefault('costo', indice)
        elif 'observacion' in nombre:
            columnas.setdefault('observaciones', indice)
    return columnas


def _detectar_columnas_config(encabezados):
    columnas = {}
    for indice, texto in enumerate(encabezados):
        nombre = _normalizar(texto)
        if 'patente' in nombre or 'camion' in nombre:
            columnas.setdefault('patente', indice)
        elif 'intervalo' in nombre:
            columnas.setdefault('intervalo', indice)
    return columnas


def _hoja(libro, contiene):
    for hoja in libro.worksheets:
        if contiene in _normalizar(hoja.title):
            return hoja
    return None


def _valor(fila, columnas, clave):
    indice = columnas.get(clave)
    if indice is None or indice >= len(fila):
        return None
    return fila[indice]


def _buscar_cabecera(filas, detector):
    for indice, fila in enumerate(filas[:15]):
        columnas = detector(fila)
        if len(columnas) >= 2:
            return columnas, indice + 1
    return None, 0


def leer_historial(archivo):
    """Devuelve las filas de la hoja de historial ya normalizadas."""
    libro = openpyxl.load_workbook(
        archivo, data_only=True, read_only=True)
    try:
        hoja = _hoja(libro, 'historial') or libro.worksheets[0]
        filas = list(hoja.iter_rows(values_only=True))
    finally:
        libro.close()

    columnas, inicio = _buscar_cabecera(
        filas, _detectar_columnas_historial)
    if not columnas or 'fecha' not in columnas or 'patente' not in columnas:
        raise ValueError(
            "No se encontró la cabecera del historial "
            "(se esperaban columnas Fecha y Camión/Patente)")

    resultado = []
    for numero, fila in enumerate(filas[inicio:], start=inicio + 1):
        if not any(_texto(valor) for valor in fila):
            continue
        patente = _texto(_valor(fila, columnas, 'patente'))
        if not patente:
            continue
        resultado.append({
            'fila': numero,
            'patente': patente,
            'fecha': _fecha(_valor(fila, columnas, 'fecha')),
            'kilometraje': _entero(_valor(fila, columnas, 'kilometraje')),
            'tipo': _texto(_valor(fila, columnas, 'tipo'))[:50],
            'trabajo': _texto(_valor(fila, columnas, 'trabajo')),
            'repuestos': _texto(_valor(fila, columnas, 'repuestos')),
            'proveedor': _texto(_valor(fila, columnas, 'proveedor')),
            'responsable': _texto(_valor(fila, columnas, 'responsable')),
            'proximo': _entero(_valor(fila, columnas, 'proximo')),
            'costo': _decimal(_valor(fila, columnas, 'costo')),
            'observaciones': _texto(
                _valor(fila, columnas, 'observaciones')),
        })
    return resultado


def leer_configuraciones(archivo):
    """Intervalo de km por patente, tomado de la hoja de próximos."""
    libro = openpyxl.load_workbook(
        archivo, data_only=True, read_only=True)
    try:
        hoja = _hoja(libro, 'proximo')
        if hoja is None:
            return []
        filas = list(hoja.iter_rows(values_only=True))
    finally:
        libro.close()

    columnas, inicio = _buscar_cabecera(filas, _detectar_columnas_config)
    if not columnas or 'patente' not in columnas or 'intervalo' not in columnas:
        return []

    resultado = []
    for numero, fila in enumerate(filas[inicio:], start=inicio + 1):
        patente = _texto(_valor(fila, columnas, 'patente'))
        intervalo = _entero(_valor(fila, columnas, 'intervalo'))
        if not patente or not intervalo or intervalo <= 0:
            continue
        resultado.append({
            'fila': numero,
            'patente': patente,
            'intervalo': intervalo,
        })
    return resultado


def resolver_equipo(patente, equipos):
    """Busca el camión por patente, tolerando espacios y sufijos."""
    objetivo = normalizar_patente(patente)
    if not objetivo:
        return None

    exactos = [
        equipo for equipo in equipos
        if normalizar_patente(equipo.patente) == objetivo
    ]
    if exactos:
        return exactos[0]

    # "AH524" en la hoja de próximos contra "AH524RN" en el historial.
    if len(objetivo) >= 4:
        candidatos = []
        for equipo in equipos:
            patente_equipo = normalizar_patente(equipo.patente)
            if not patente_equipo:
                continue
            if (patente_equipo.startswith(objetivo)
                    or objetivo.startswith(patente_equipo)):
                candidatos.append(equipo)
        if len(candidatos) == 1:
            return candidatos[0]
    return None


def _resolver_empleado(nombre, empleados):
    buscado = _normalizar(nombre)
    if not buscado:
        return None
    for empleado in empleados:
        if _normalizar(empleado.nombre) == buscado:
            return empleado
    for empleado in empleados:
        if buscado in _normalizar(empleado.nombre):
            return empleado
    return None


def _resolver_proveedor(nombre, proveedores):
    buscado = _normalizar(nombre)
    if not buscado:
        return None
    for proveedor in proveedores:
        if _normalizar(proveedor.razon_social) == buscado:
            return proveedor
    for proveedor in proveedores:
        if buscado in _normalizar(proveedor.razon_social):
            return proveedor
    return None


def preparar_importacion(archivo):
    """Lee la planilla y resuelve camiones/empleados sin grabar nada."""
    filas = leer_historial(archivo)
    configuraciones = leer_configuraciones(archivo)
    equipos = list(Equipos.select())
    empleados = list(Empleado.select())
    proveedores = list(Proveedor.select())

    for fila in filas:
        fila['errores'] = []
        fila['advertencias'] = []
        fila['equipo'] = resolver_equipo(fila['patente'], equipos)
        fila['empleado'] = _resolver_empleado(
            fila['responsable'], empleados)
        fila['taller'] = _resolver_proveedor(
            fila['proveedor'], proveedores)

        if fila['equipo'] is None:
            fila['errores'].append(
                f"No se encontró el camión '{fila['patente']}'")
        if fila['fecha'] is None:
            fila['errores'].append('Fecha inválida o vacía')
        if fila['kilometraje'] is None:
            fila['errores'].append('Kilometraje inválido o vacío')
        if fila['responsable'] and fila['empleado'] is None:
            fila['advertencias'].append(
                f"No se encontró el responsable '{fila['responsable']}'")
        if fila['proveedor'] and fila['taller'] is None:
            fila['advertencias'].append(
                f"No se encontró el proveedor '{fila['proveedor']}'")

    equipos_con_historial = {
        fila['equipo'].id for fila in filas
        if fila['equipo'] is not None and not fila['errores']
    }

    for configuracion in configuraciones:
        configuracion['errores'] = []
        configuracion['advertencias'] = []
        configuracion['equipo'] = resolver_equipo(
            configuracion['patente'], equipos)
        if configuracion['equipo'] is None:
            configuracion['errores'].append(
                f"No se encontró el camión '{configuracion['patente']}'")
            continue

        actual = ConfiguracionService.para_equipo(configuracion['equipo'].id)
        if actual is not None and int(actual.intervalo_km) != configuracion['intervalo']:
            configuracion['advertencias'].append(
                "Ya tiene intervalo {} km; no se va a pisar".format(
                    actual.intervalo_km))
        if configuracion['equipo'].id not in equipos_con_historial:
            configuracion['advertencias'].append(
                "No hay services en el historial: el estado va a quedar "
                "SIN DATOS")

    intervalos = {
        configuracion['equipo'].id: configuracion['intervalo']
        for configuracion in configuraciones
        if configuracion['equipo'] is not None
    }
    for fila in filas:
        if fila['equipo'] is None or fila['proximo'] is None:
            continue
        intervalo = intervalos.get(fila['equipo'].id)
        if not proximo_valido(
                fila['proximo'], fila['kilometraje'], intervalo):
            fila['advertencias'].append(
                "Se ignora el próximo km {} porque no coincide con el "
                "intervalo del camión".format(fila['proximo']))
            fila['proximo'] = None

    return filas, configuraciones


def proximo_valido(proximo, kilometraje, intervalo=None):
    """Descarta próximos km que no pueden ser reales.

    El Excel del cliente trae valores como 20.929 para un camión con 685.907
    km: si el próximo no es mayor al kilometraje, o se aleja demasiado del
    intervalo configurado, se ignora y el sistema lo calcula solo.
    """
    if proximo is None or kilometraje is None:
        return True
    diferencia = int(proximo) - int(kilometraje)
    if diferencia <= 0:
        return False
    if intervalo:
        tolerancia = max(1000, int(int(intervalo) * 0.2))
        if abs(diferencia - int(intervalo)) > tolerancia:
            return False
    elif diferencia > 200000:
        return False
    return True


def patentes_faltantes(filas, configuraciones):
    """Patentes del archivo que no tienen camión en el sistema.

    Si una patente es prefijo de otra (AH524 y AH524RN), se descarta la corta:
    al crear la larga, la corta se resuelve sola.
    """
    patentes = []
    for fila in filas:
        if fila['equipo'] is None:
            patentes.append(fila['patente'])
    for configuracion in configuraciones:
        if configuracion['equipo'] is None:
            patentes.append(configuracion['patente'])

    unicas = []
    vistas = set()
    for patente in patentes:
        normalizada = normalizar_patente(patente)
        if normalizada and normalizada not in vistas:
            vistas.add(normalizada)
            unicas.append(patente)

    resultado = []
    for patente in unicas:
        normalizada = normalizar_patente(patente)
        if any(
                normalizada != normalizar_patente(otra)
                and normalizar_patente(otra).startswith(normalizada)
                for otra in unicas):
            continue
        resultado.append(patente)
    return resultado


def crear_equipos_faltantes(filas, configuraciones):
    """Crea los camiones que faltan con chasis/motor provisorios.

    Se usa desde la importación cuando administración acepta expresamente
    crearlos. Los datos provisorios quedan como ``SIN-DATO-<patente>`` para
    completarlos después desde el ABM de Equipos.
    """
    from modelos.Tablas import TipoDeMovil

    faltantes = patentes_faltantes(filas, configuraciones)
    if not faltantes:
        return []

    tipo = TipoDeMovil.select().where(
        TipoDeMovil.descripcion == 'CAMION').first()
    if tipo is None:
        tipo = (
            TipoDeMovil.select()
            .where(TipoDeMovil.activo == True)
            .order_by(TipoDeMovil.id)
            .first()
        )
    if tipo is None:
        raise ValueError(
            "No hay tipos de móvil cargados. Cargá uno en Tablas antes de "
            "importar")

    creados = []
    with Equipos._meta.database.atomic():
        for patente in faltantes:
            normalizada = normalizar_patente(patente)
            provisorio = f"SIN-DATO-{normalizada}"[:30]
            if Equipos.select().where(
                    (Equipos.patente == patente)
                    | (Equipos.nro_chasis == provisorio)).exists():
                continue
            Equipos.create(
                descripcion=f"Camión {normalizada}",
                patente=patente.strip(),
                nro_chasis=provisorio,
                nro_motor=provisorio,
                tipo_movil=tipo.id,
                activo=True,
            )
            creados.append(normalizada)
    return creados


def ejecutar_importacion(filas, configuraciones):
    """Graba los services y las configuraciones ya preparadas."""
    resumen = {
        'importados': 0,
        'existentes': 0,
        'omitidos': 0,
        'configuradas': 0,
        'advertencias': [],
        'errores': [],
    }

    with ServiceEquipo._meta.database.atomic():
        for fila in filas:
            if fila['errores']:
                resumen['omitidos'] += 1
                continue

            _service, creado = ServiceEquipo.get_or_create(
                equipo=fila['equipo'].id,
                fecha=fila['fecha'],
                kilometraje=fila['kilometraje'],
                defaults={
                    'tipo': fila['tipo'] or None,
                    'trabajo_realizado': fila['trabajo'] or None,
                    'repuestos_insumos': fila['repuestos'] or None,
                    'proveedor': fila['taller'],
                    'responsable': fila['empleado'],
                    'costo': fila['costo'],
                    'proximo_km': fila['proximo'],
                    'observaciones': fila['observaciones'] or None,
                },
            )
            if creado:
                resumen['importados'] += 1
            else:
                resumen['existentes'] += 1

        for configuracion in configuraciones:
            if configuracion['errores']:
                continue
            actual = ConfiguracionService.para_equipo(
                configuracion['equipo'].id)
            if actual is None:
                ConfiguracionService.create(
                    equipo=configuracion['equipo'].id,
                    intervalo_km=configuracion['intervalo'],
                    aviso_km=0,
                    activo=True,
                )
                resumen['configuradas'] += 1
            elif int(actual.intervalo_km) != configuracion['intervalo']:
                resumen['advertencias'].append(
                    "{}: ya tenía intervalo {} km, no se pisó con {} km".format(
                        configuracion['patente'],
                        actual.intervalo_km,
                        configuracion['intervalo'],
                    ))

    for fila in filas:
        for advertencia in fila['advertencias']:
            resumen['advertencias'].append(
                f"Fila {fila['fila']}: {advertencia}")
        for error in fila['errores']:
            resumen['errores'].append(
                f"Fila {fila['fila']}: {error}")

    return resumen
