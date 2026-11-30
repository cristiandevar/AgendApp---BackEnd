# Modelo de datos

Todas las entidades están en `agenda/models.py`. Las claves son UUID (salvo `Usuario`, `Parametro` y
`Notificacion`, que usan el id entero de Django).

```mermaid
erDiagram
    Usuario ||--o{ TarifaHora : "cobra"
    Usuario ||--o{ HorarioAsignado : "tiene"
    Usuario ||--o{ Fichaje : "marca"
    Usuario ||--o{ Retiro : "retira"
    Usuario ||--o{ Pago : "recibe"
    Usuario ||--o{ Liquidacion : "se le liquida"
    Usuario ||--o{ Notificacion : "recibe (encargado)"
    Producto ||--o{ Retiro : "se retira"
    Fichaje ||--o{ AuditoriaFichaje : "historial"
    Retiro ||--o{ AuditoriaRetiro : "historial"
    Usuario ||--o{ OperacionSync : "sincroniza"
    Liquidacion ||--o{ Pago : "aplica"

    Usuario { string username string rol string modalidad_liquidacion date date_joined }
    Parametro { string clave decimal valor }
    Feriado { date fecha string descripcion decimal multiplicador }
    Producto { string nombre decimal precio_costo int max_diario string codigo_barra bool activo }
    TarifaHora { decimal monto date vigente_desde }
    HorarioAsignado { date fecha time hora_inicio time hora_fin }
    Fichaje { date fecha time hora string tipo bool fuera_de_tolerancia string motivo bool anulado string origen bool corregido datetime registrado_en }
    Retiro { date fecha time hora int cantidad decimal precio_costo bool anulado string origen bool corregido datetime registrado_en }
    Pago { string tipo date fecha time hora decimal monto bool anulado }
    Liquidacion { date desde date hasta decimal total_a_pagar decimal monto_pagado decimal saldo_resultante string estado }
    Notificacion { string tipo string mensaje date fecha bool destacada bool leida }
    OperacionSync { string tipo string estado datetime momento_corregido int desfase_reloj_segundos }
```

## Entidades

### Usuario
Extiende el usuario de Django (`AUTH_USER_MODEL = "agenda.Usuario"`).

| Campo | Significado |
|---|---|
| `rol` | `ENCARGADO` o `EMPLEADO`. Un encargado queda automáticamente como staff y superusuario. |
| `modalidad_liquidacion` | `DIARIA`, `SEMANAL`, `QUINCENAL`, `MENSUAL` o `TRIMESTRAL`: el período que se sugiere al liquidar. |
| `date_joined` | La fecha de alta: desde ahí arranca la primera liquidación. |

### Parametro
Valores configurables, con default si no están cargados (`Parametro.obtener(clave)`):

| Clave | Default | Uso |
|---|---|---|
| `tolerancia_minutos` | 15 | Margen para fichar sin motivo respecto del horario asignado |
| `anulacion_fichaje_minutos` | 10 | Plazo del empleado para anular un fichaje o modificar/anular un retiro |
| `multiplicador_feriado` | 2 | Multiplicador que toma un feriado nuevo si no se indica otro |
| `desfase_reloj_minutos` | 5 | Si el reloj del celular difiere más que esto del servidor, se corrige la hora y se avisa al encargado |

### Feriado
Fecha única, descripción y **multiplicador propio** (copiado del parámetro al crearlo). Uno de fecha
pasada no se crea, modifica ni elimina (`clean` / `validar_eliminable`).

### Producto
`nombre` único, `precio_costo`, `max_diario` (por empleado y por día; 0 = sin límite), `codigo_barra`
opcional y único (vacío se guarda como `NULL`), `activo`. No se maneja stock. Eliminarlo desde la API
es una baja lógica: queda inactivo y los retiros históricos lo siguen referenciando.

### TarifaHora
Historial de monto por hora de cada empleado (`vigente_desde`, única por empleado y fecha). Una tarifa nueva
rige desde hoy en adelante **y** después del último fichaje del empleado. Solo se modifica o elimina si
todavía no empezó a regir.

### HorarioAsignado
Tramos esperados por día (puede haber varios: mañana y tarde). Inicio < fin (no cruzan la medianoche) y
sin superposición con otro tramo del mismo día.

### Fichaje
Una marca de `ENTRADA` o `SALIDA`. Los tramos trabajados se arman de a pares (entrada → salida).

| Campo | Significado |
|---|---|
| `fecha`, `hora` | Lo que muestra y ordena la hoja |
| `fuera_de_tolerancia`, `motivo` | Si quedó fuera de horario, el motivo es obligatorio |
| `anulado`, `anulado_en` | Anulado = no suma; nunca se borra |
| `origen` | `EMPLEADO` (desde su celular) o `ENCARGADO` (cargado por el encargado) |
| `corregido` | Lo creó o modificó el encargado (la app lo marca con un lápiz) |
| `registrado_en` | Momento exacto en que se registró en el dispositivo, corregido por el desfase del reloj (el plazo corre desde acá) |
| `recibido_en` | Momento en que llegó al servidor |
| `desfase_reloj_segundos` | Al sincronizar: hora del servidor menos hora del celular (positivo = el celular atrasa) |

### Retiro
Producto, cantidad y **`precio_costo` congelado** al retirar. `subtotal = precio_costo × cantidad`. Mismos
campos de estado y origen que el fichaje.

### AuditoriaFichaje / AuditoriaRetiro
Cada alta, modificación o anulación hecha por el encargado (o por el empleado dentro del plazo) deja una
fila con `datos_anteriores`, `datos_nuevos`, usuario, fecha y `motivo` (obligatorio si fue el encargado).
Son de solo lectura.

### Pago
Dinero entregado al empleado ("Recibido" en la libreta).

- `ADELANTO`: entregado sin liquidar. Queda pendiente (`liquidacion` vacía) hasta que la próxima liquidación lo descuenta.
- `LIQUIDACION`: el pago hecho al liquidar.
- Se anulan con motivo; nunca se borran.

### Liquidacion
Período contiguo `desde`–`hasta` de un empleado, con los totales **congelados**: `saldo_anterior`,
`minutos_trabajados`, `ganado`, `retiros`, `adelantos`, `total_a_pagar`, `monto_pagado`,
`saldo_resultante`. Estado `VIGENTE` o `ANULADA` (con quién, cuándo y motivo). `actualizado` permite bajar
al celular solo las que cambiaron.

### Notificacion
Aviso al encargado de lo que registran los empleados (entrada, salida, retiro, fichaje anulado, retiro
modificado o anulado) y de un **reloj de celular desajustado**. `destacada` = requiere atención (fuera de
horario o reloj desajustado). `referencia_id` es el fichaje o retiro (vacío en el aviso de reloj). Se
marca como leída.

### OperacionSync
Cada operación que subió un celular al sincronizar, con su resultado. El **id lo genera el celular**:
si la reenvía, se devuelve el resultado guardado y no se aplica dos veces.

| Campo | Significado |
|---|---|
| `tipo` | `FICHAJE_ALTA`, `FICHAJE_ANULAR`, `RETIRO_ALTA`, `RETIRO_MODIFICAR`, `RETIRO_ANULAR` |
| `entidad_id` | El fichaje o retiro afectado |
| `momento_celular` / `momento_corregido` | Cuándo lo hizo el empleado según su reloj / corregido por el desfase |
| `desfase_reloj_segundos` | Medido en ese envío |
| `datos` | Lo que mandó el celular |
| `estado`, `motivo` | `ACEPTADA` o `RECHAZADA` (con el motivo, que el celular le muestra al empleado) |

## Migraciones

| Migración | Contenido |
|---|---|
| 0001 | Modelo inicial |
| 0002 | Retiros, auditoría y notificaciones |
| 0003 | Historial de tarifas y feriados (multiplicador propio) |
| 0004 | Liquidaciones, pagos y hora propia de cada movimiento |
| 0005 | `Producto.codigo_barra` (Fase 3) |
| 0006 | Sincronización (Fase 4): `OperacionSync`, desfase de reloj en fichajes y retiros, parámetro `desfase_reloj_minutos`, `Liquidacion.actualizado`, aviso de reloj |

Toda modificación de modelos va con su migración (`python manage.py makemigrations agenda`) y en el
mismo commit. Ver [Cómo aportar](como-aportar.md#migraciones).
