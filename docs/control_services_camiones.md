# Control de services de camiones

## Contexto

El cliente (Lautaro) pidió controlar los services de los camiones dentro de
**Gestión de Equipos**: historial de trabajos y aviso de cuándo toca el próximo,
hoy llevado en la planilla `Control_de_Service_de_Camiones.xlsx` (dos hojas:
*Historial de services* y *Próximos services*).

El sistema ya tiene las piezas base:

- `Equipos` (`modelos/Equipos.py`) con patente, chasis y motor.
- `MovimientoCombustible.km_hora` (`modelos/Combustible.py`), que ya recibe el
  kilometraje en cada carga de combustible.
- El patrón de "botón que abre una grilla editable colgada de un equipo":
  `Vencimientos` (`modelos/Equipos.py:43`, `vistas/ABMEquipos.py:144`,
  `controladores/ABMEquipos.py:113`).
- Envío de correo HTML: `controladores/Automatizaciones.py`
  (`enviar_correo_asunto_html`, SMTP leído de `ParamSist`/variables de entorno).
- Aviso de "una vez por día" ya resuelto en `main_automatizacion()`
  (`controladores/Automatizaciones.py:37`) con el parámetro
  `ultimo_informe_polizas`.

No hace falta un módulo nuevo: es un hermano de Vencimientos y un reporte.

## Decisiones tomadas (respuestas de Lautaro)

| # | Pregunta | Decisión |
|---|---|---|
| 1 | ¿Intervalo por km o por tiempo? | **Solo por km.** Los services se adelantan o atrasan según los km del mes. No se calcula vencimiento por fecha. |
| 2 | ¿Quién carga? | **Administración**, en la computadora. Los detalles los pasa el taller. |
| 3 | ¿Pantalla para celular? | **No en esta etapa.** Todo en el sistema de escritorio. |
| 4 | ¿De dónde sale el km actual? | **De las cargas de combustible** (`MovimientoCombustible.km_hora`). |
| 5 | ¿Intervalo por camión o por tipo? | **Por camión.** |
| 6 | ¿Costo y proveedor obligatorios? | **No.** Quedan opcionales. |
| 7 | ¿Aviso por pantalla o mail? | **Mail**, para no depender de que alguien esté en el sistema. |

## Modelo de datos

Alcance: **solo la instalación RND** (base `rnd`). No se modifica ninguna tabla
existente: el feature son dos tablas nuevas y nada más.

Dos tablas nuevas. **No se altera la tabla `equipos`.**

### `configuracion_services`

| Campo | Tipo | Notas |
|---|---|---|
| `id` | AutoField | PK |
| `equipo` | FK `Equipos`, único | Un registro por camión |
| `intervalo_km` | Integer | Obligatorio. Es el "cada cuántos km" del camión |
| `aviso_km` | Integer, default 0 | Umbral para "próximo". `0` = usar 10% del intervalo |
| `activo` | Boolean, default True | |

Si un camión no tiene fila, el reporte usa el parámetro global
`services_intervalo_default_km` (default `10000`) y lo marca como "sin
configurar" para que administración lo complete.

### `services_equipos`

| Campo | Tipo | Notas |
|---|---|---|
| `id` | AutoField | PK |
| `equipo` | FK `Equipos`, indexado | |
| `fecha` | Date | Fecha real del service (puede ser pasada) |
| `kilometraje` | Integer | Km del camión al hacer el service |
| `tipo` | Char(50), nullable | Texto libre / combo. En el Excel está vacío |
| `trabajo_realizado` | Text | "Se cambió…" |
| `repuestos_insumos` | Text | Filtros, aceite, etc. |
| `proveedor` | FK `Proveedor`, nullable | Taller. Opcional |
| `responsable` | FK `Empleado`, nullable | Quién lo hizo. Opcional |
| `costo` | Decimal(12,2), nullable | Opcional |
| `proximo_km` | Integer, nullable | Override manual. Si es null se calcula |
| `observaciones` | Text, nullable | |

Meta: `table_name = 'services_equipos'` y
`table_name = 'configuracion_services'`, explícitos, igual que `ChoferEquipo`.

Índices: `(equipo_id, fecha)` y `(equipo_id, kilometraje)`.

### `plantillas_services`

| Campo | Tipo | Notas |
|---|---|---|
| `id` | AutoField | PK |
| `nombre` | Char(100), único | Lo que ve administración en el combo |
| `modo` | Char(20) | `reemplazar` pisa el detalle; `agregar` suma una línea |
| `tipo` | Char(50), nullable | Tipo de service que completa |
| `trabajo` | Text, nullable | Texto de "Trabajo realizado" |
| `repuestos` | Text, nullable | Texto de "Repuestos / insumos" |
| `activo` | Boolean | Las inactivas no salen en el formulario |
| `orden` | Integer | Orden del combo |

Se cargan tres plantillas base la primera vez que se crea la tabla
(`asegurar_plantillas_service`): preventivo aceite y filtros, preventivo
filtros y correctivo. Si la tabla ya tiene filas no se toca, para no resucitar
las que administración haya borrado.

### `repuestos_frecuentes`

| Campo | Tipo | Notas |
|---|---|---|
| `id` | AutoField | PK |
| `nombre` | Char(100), único | Lo que ve el checkbox |
| `activo` | Boolean | Los inactivos no salen en el formulario |
| `orden` | Integer | Orden de los checkboxes |

Se cargan seis repuestos base la primera vez que se crea la tabla
(`asegurar_repuestos_frecuentes`). Igual que las plantillas, si ya hay filas no
se tocan.

### Reglas de implementación

- El FK se declara como `peewee.ForeignKeyField(Equipos)` y **nunca** con SQL a
  mano. La columna en la tabla nueva es `equipo_id` (int).
- Cero SQL crudo: todo por ORM.
- Solo se crean las dos tablas nuevas. No se agregan columnas ni constraints a
  tablas existentes.

## Cálculos

```
km_actual   = max(último MovimientoCombustible.km_hora,
                  último ServiceEquipo.kilometraje)
ultimo      = service con mayor kilometraje del equipo (desempate por fecha)
proximo_km  = ultimo.proximo_km  si no es null
              si no, ultimo.kilometraje + intervalo_km
restante    = proximo_km - km_actual
estado      = VENCIDO  si restante < 0
              PROXIMO  si 0 <= restante <= aviso_km
              OK       en otro caso
```

Notas:

- El próximo se ancla al **km real del último service**, no al teórico. Si el
  service se hizo 5.000 km tarde, el siguiente igual vence a `intervalo_km` de
  donde realmente se hizo.
- Se usa `km_actual` de combustible porque es el dato que ya se carga. Si un
  camión no carga combustible, su km queda viejo: el reporte lo muestra con la
  fecha del último registro de km para que se note.
- El reporte de flota no debe hacer N+1 contra la base remota. Una sola query
  con `MAX(km_hora)` agrupada por equipo + una lectura del último service por
  equipo (7 camiones hoy; si crece, subquery).

## Pantallas

### 1. Botón "Services" en `ABMEquipos`

- Va al lado de "Vencimientos" (`vistas/ABMEquipos.py:49`), mismo tamaño e
  ícono.
- Abre un diálogo con el historial del camión en una grilla de solo lectura.
  Columnas: Fecha, Km, Tipo, Trabajo realizado, Repuestos, Taller/Proveedor,
  Responsable, Costo, Próximo km, Observaciones.
- "Agregar service", el botón "Editar" o doble clic sobre una fila abren un
  formulario con Fecha, Km, Tipo, Trabajo realizado, Repuestos, Taller
  (buscador de proveedor), Responsable (buscador de empleado), Costo, Próximo
  km y Observaciones. Fecha y Km son obligatorios.
- El tipo de service es un combo editable con opciones frecuentes (aceite y
  filtros, frenos, neumáticos, etc.) y permite escribir otro.
- Plantillas de carga rápida: "Preventivo: aceite y filtros" y "Preventivo:
  filtros" completan tipo, trabajo y repuestos; "Correctivo (agregar al
  detalle)" suma una línea al trabajo sin borrar lo que ya estaba cargado.
  Salen de la tabla `plantillas_services`, no del código.
- El botón "Configuración" del historial abre una ventana con dos solapas:
  "Plantillas" (nombre, modo, tipo, trabajo, repuestos y activa) y "Repuestos
  frecuentes" (alta y baja de nombres). Así administración edita todo sin tocar
  el programa. Si las tablas están vacías, el formulario usa los datos de
  fábrica como respaldo.
- Los repuestos frecuentes salen de la tabla `repuestos_frecuentes`, se marcan
  con checkboxes y se agregan al texto con un botón; el campo queda libre para
  repuestos fuera de la lista.
- Taller y responsable se buscan por código o con F2/Enter.
- En el formulario, si `proximo_km` queda vacío no se graba un valor: el
  sistema lo calcula con el intervalo del camión y muestra el cálculo en vivo
  ("Automático: km + intervalo = próximo"). Si se escribe un valor, pasa a
  "Manual" y ese valor pisa al cálculo.
- Arriba del historial van `Intervalo (km)` y `Aviso (km)` con su botón
  "Guardar intervalo".
- Un resumen en la misma pantalla muestra km actual, próximo service, km
  restantes y estado.
- Hereda el permiso `ABM_EQUIPOS` (`id_formulario = 662`). No hace falta
  fórmula nueva.
- Con dos acciones adicionales, "Vencimientos" y "Services" se muestran las dos
  en la barra; no se esconden en "Más acciones".

### 2. Reporte "Próximos services"

- Entrada de menú nueva en *Maestros* o *Operaciones*, con `for_valid`
  `SERVICES_CAMIONES` en `utiles/menu_operativo.py` (seed idempotente).
- Tabla de toda la flota: Patente, Descripción, Km actual, Fecha lectura km,
  Último service (fecha/km), Intervalo, Próximo km, Km restantes, Estado,
  Último responsable, Observaciones.
- Resumen arriba de la grilla: `X vencidos · Y próximos · Z OK · W sin datos
  · mostrando N`.
- Fila coloreada: VENCIDO en rojo, PROXIMO en amarillo, OK normal (mismo
  criterio que `dynamicBackColor` del ABM).
- Filtro por estado y por texto (patente/descripción).
- Botón Exportar a Excel, reutilizando `pyqt5libs.pyqt5libs.Excel` como hace
  `MovimientosEquiposView`.
- Doble clic en una fila abre el diálogo de Services de ese camión.

## Aviso por mail

- Función `notificar_services()` en un módulo propio
  (`utiles/aviso_services.py`), que arma el HTML y usa
  `enviar_correo_asunto_html`.
- Contenido: solo camiones **VENCIDOS** y **PRÓXIMOS**, con patente, km
  restante y próximo km. Si no hay ninguno, no manda nada (ni un mail vacío).
- Parámetros (`ParamSist`):
  - `services_email_destinatarios`: direcciones separadas por coma.
  - `services_ultimo_aviso`: `dd/mm/yyyy`, para no repetir el mail el mismo día.
  - `services_intervalo_default_km`: default `10000`.
- Disparo:
  1. Al iniciar la app, en un hilo, después del login (para no colgar el
     arranque).
  2. El mismo módulo ejecutable por separado (`python -m utiles.aviso_services`)
     para programarlo con el Programador de tareas de Windows / cron del VPS.

**Riesgo a definir:** si nadie abre el sistema, el disparo desde el
login no manda nada. El correo "por si justo vence y no hay nadie" depende de
programar la ejecución diaria en el VPS o en una PC que quede encendida. El
código queda listo para las dos vías; falta decidir dónde se programa.

También hay que confirmar que producción tenga cargados `smtp_server`,
`email_address` y `email_password` en `ParamSist` (o las variables `SMTP_*`).

## Migración

- Nueva fase `_fase_services` en `MigracionBaseDatos.Migrar()`
  (`controladores/Migraciones.py:143`), idempotente como las demás:
  `_tablas()` + `db.create_tables([ConfiguracionService, ServiceEquipo], safe=True)`
  y `_cache_tablas = None` al final.
- **No repetir** el caso de `Vencimientos` y `ChoferEquipo`, que no están en
  ninguna fase y por eso no se crean en una base limpia.
- La fase corre en cada login contra MySQL remoto: si las tablas ya existen,
  no ejecutar DDL.

## Import inicial del Excel

Se hace desde **Próximos services → Importar Excel**. Primero muestra una
vista previa con cada fila y su estado (OK / AVISO / ERROR); recién al confirmar
graba. Se puede volver a correr sin duplicar: la clave es
`(equipo, fecha, kilometraje)`.

Si los camiones del archivo no existen en Equipos, el importador no los inventa.
Hay una opción explícita **"Crear los camiones que no existan"**: al marcarla,
pide confirmación y los da de alta con `SIN-DATO-<patente>` en chasis y motor
(tipo de móvil `CAMION`, o el primero activo) para completarlos después. Las
patentes que son prefijo de otra (AH524 vs AH524RN) no se duplican.

Se importa **solo la hoja "Historial de services"**. De la hoja
"Próximos services" se toma únicamente la columna **Intervalo (km)** para
cargar `configuracion_services`; el resto de esa hoja es derivado y no se
importa.

| Excel | Modelo |
|---|---|
| Fecha | `fecha` |
| Camión / Patente | `equipo` (match por patente, normalizando espacios y mayúsculas) |
| Kilometraje | `kilometraje` |
| Tipo de service | `tipo` (vacío → null) |
| Trabajo realizado | `trabajo_realizado` |
| Repuestos / insumos | `repuestos_insumos` |
| Taller / proveedor | `proveedor` (vacío → null) |
| Responsable | `responsable` (match por nombre de empleado) |
| Próximo service (km) | `proximo_km` (se importa tal cual, para no reinterpretar) |
| Costo ($) | `costo` |
| Observaciones | `observaciones` |

Además hay que cargar `configuracion_services` con el intervalo que surge de la
planilla: 40.000 km para los pesados (BOR806, JBQ451, KNR683, NKI045, AH524RN)
y 10.000 km para LNO660 y AH227AH.

### Inconsistencias detectadas en el Excel (validar antes de importar)

1. **BOR806** figura como VENCIDO en "Próximos" pero no tiene ninguna fila en
   el historial: no hay de dónde salga su último service en 38.127 km.
2. **KNR683**: el historial dice 1.469.825 km y "Próximos" dice 1.512.813 km.
   Diferencia de 43.000 km: faltan services en el historial o el km está mal.
3. **AH524** en "Próximos" vs **AH524RN** en historial: es el mismo camión con
   dos nombres. Hay que unificar la patente en `Equipos`.
4. **JBQ451**: "Próximo service 20.929" no coincide con su intervalo de 40.000
   (con el km actual le restan 2.321).
5. **AH227AH** no tiene fecha de último service.
6. Ningún "Kilometraje actual" tiene fecha de lectura.

El importador reporta estos casos en la vista previa: las filas con error no se
graban, las que tienen avisos sí (por ejemplo, responsable no encontrado) y se
entrega la lista de pendientes para corregir con el cliente.

## Fuera de alcance

- Pantalla o carga desde celular.
- Vencimiento por fecha / por tiempo.
- Plan de mantenimiento por tipo de service (filtros cada 10k, aceite cada 20k).
- Costos por proveedor y reportes de gasto.
- Adjuntar fotos, facturas o remitos al service.
- Modificar la tabla `equipos` o cualquier tabla existente.
- Automatización del envío sin intervención (decisión de infraestructura).

## Criterios de aceptación

- Desde Equipos, un camión tiene botón "Services" que lista su historial y
  permite alta, edición y baja sin salir del ABM.
- Al guardar un service con `proximo_km` vacío, se completa con
  `kilometraje + intervalo_km` del camión.
- El reporte "Próximos services" muestra los 7 camiones con km actual tomado de
  las cargas de combustible, próximo km, restantes y estado, y se exporta a
  Excel.
- Un camión sin intervalo configurado usa el default y queda marcado.
- `python -m utiles.aviso_services` envía un mail con los vencidos y próximos,
  y no repite el envío el mismo día.
- `MigracionBaseDatos` crea las dos tablas en una base limpia y no ejecuta DDL
  si ya existen.
- `pytest tests/` sigue verde.

## Estimación

| Tarea | Días |
|---|---|
| Modelo + migración idempotente | 1 |
| Diálogo Services en Equipos | 1 |
| Reporte + export | 1 |
| Aviso por mail (módulo + parámetros) | 1 |
| Import del Excel + validación de datos | 1 |
| Pruebas de integración con la base real | 0,5 |
| **Total** | **~5,5** |

## Estado de implementación

- [x] Modelos `ConfiguracionService` y `ServiceEquipo` (`modelos/Services.py`).
- [x] Reglas de cálculo (`evaluar_service`, `resumen_equipo`) y lectura del km
  de combustible.
- [x] Migración `_fase_services` idempotente en `controladores/Migraciones.py`.
- [x] Tablas incluidas en `demo_seed.py` (RND DEMO / SQLite).
- [x] Tests en `tests/test_services_camiones.py`.
- [x] Botón "Services" en el ABM de Equipos con historial y formulario de alta/
  edición, más configuración de intervalo por camión.
- [x] Plantillas de service y repuestos frecuentes en tablas configurables, con
  pantalla de administración.
- [x] Reporte "Próximos services" con filtros, semáforo, export y acceso desde
  el menú (`SERVICES_CAMIONES`).
- [ ] Aviso por mail.
- [x] Import del Excel con vista previa, validación e idempotencia.

## Pendientes de definición

1. ¿Dónde se programa el envío diario del mail: VPS, una PC fija o solo al
   abrir el sistema?
2. Confirmar credenciales SMTP de producción y destinatarios del aviso
   (administración, taller, dueño).
3. Validar con el cliente las 6 inconsistencias del Excel antes de importar.
