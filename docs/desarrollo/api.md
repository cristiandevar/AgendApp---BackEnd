# API REST

Base: `/api/`. JSON en UTF-8. Montos como **números** (`COERCE_DECIMAL_TO_STRING = False`), fechas
`AAAA-MM-DD`, horas `HH:MM[:SS]`. Los ejemplos son respuestas reales del servidor con los datos de
`seed_agenda --demo`.

## Autenticación (JWT)

| Método | Ruta | Descripción |
|---|---|---|
| POST | `auth/login/` | `{username, password}` → tokens y datos del usuario |
| POST | `auth/refresh/` | `{refresh}` → nuevo `access` (y nuevo `refresh`: hay rotación) |
| GET | `auth/yo/` | Datos del usuario logueado |

```json
POST /api/auth/login/   {"username": "ana", "password": "ana12345"}

{
  "refresh": "eyJhbGciOiJIUzI1NiIs…",
  "access": "eyJhbGciOiJIUzI1NiIs…",
  "usuario": {
    "id": 2, "username": "ana", "first_name": "Ana", "last_name": "Pérez",
    "nombre_completo": "Ana Pérez", "rol": "EMPLEADO", "modalidad_liquidacion": "DIARIA",
    "fecha_alta": "2026-11-09", "is_active": true
  }
}
```

Las demás rutas piden `Authorization: Bearer <access>`. El `access` dura 12 horas y el `refresh`, 30 días.
El token también lleva el `rol` como claim. Un superusuario siempre se informa como `ENCARGADO`.

## Permisos

| Permiso | Regla | Dónde |
|---|---|---|
| `EsEncargado` | Solo el encargado | usuarios, notificaciones |
| Cada usuario, lo propio | Sube y baja solo sus datos | `sync/subir/`, `sync/bajar/` |
| `EncargadoEditaTodosLeen` | Cualquiera logueado lee; solo el encargado escribe | parámetros, feriados, productos, tarifas, horarios |
| Solo encargado escribe + cada empleado ve lo suyo | El empleado ve únicamente sus datos; el encargado ve todo y filtra con `?empleado=<id>` | tarifas, horarios, liquidaciones, pagos, resumen del día |

## Endpoints

### Catálogo y configuración

| Método | Ruta | Notas |
|---|---|---|
| GET/PATCH | `parametros/` · `parametros/<clave>/` | No se crean ni borran: solo se edita `valor` |
| GET/POST/PUT/PATCH/DELETE | `feriados/` | `?desde=&hasta=`. Un feriado pasado responde 409 al modificar o eliminar |
| GET/POST/PUT/PATCH/DELETE | `productos/` | `?activos=1`, `?buscar=texto`. DELETE = baja lógica (queda inactivo) |
| GET/POST/PUT/PATCH/DELETE | `tarifas/` | `?empleado=`. Historial protegido (ver reglas) |
| GET/POST/PUT/PATCH/DELETE | `horarios/` | `?empleado=&desde=&hasta=` |
| GET/POST/PUT/PATCH/DELETE | `usuarios/` | `?rol=&activos=1`. DELETE = desactivar (no a uno mismo) |

```json
GET /api/productos/?activos=1
[
  {"id": "9d89bbe9-…", "nombre": "Agua mineral 500 ml", "precio_costo": 600.0, "max_diario": 2,
   "codigo_barra": "AGENDAPP-0001", "activo": true, "actualizado": "2026-11-22T23:12:32.764970-03:00"},
  …
]
```

### Hoja del día

`GET resumen-dia/?fecha=AAAA-MM-DD[&empleado=<id>]` devuelve la cuenta de la hoja de ese día: tramos,
horas, tarifa y multiplicador aplicados, saldo anterior, movimientos ordenados y saldo a la fecha.

```json
GET /api/resumen-dia/?fecha=2026-11-19
{
  "empleado": 2, "fecha": "2026-11-19", "es_feriado": false, "feriado": null,
  "multiplicador": 1.0, "tarifa_hora": 2500.0,
  "tramos": [{"entrada": "08:40", "salida": "12:00"}, {"entrada": "16:00", "salida": "20:00"}],
  "turno_abierto": false, "minutos_trabajados": 440, "horas_trabajadas": "7:20",
  "saldo_anterior": 17208.33,
  "movimientos": [
    {"id": "0aab348c-…", "tipo": "ENTRADA", "hora": "08:40", "descripcion": "Entrada", "monto": null,
     "anulado": false, "corregido": false, "fuera_de_tolerancia": true, "motivo": "Se cortó el colectivo"},
    {"id": "3b1e390d-…", "tipo": "RETIRO", "hora": "11:00", "descripcion": "1 x Sándwich de miga (x2)",
     "cantidad": 1, "precio_costo": 1500.0, "monto": -1500.0, "anulado": false, "corregido": false},
    …
  ],
  …
}
```

### Notificaciones (encargado)

| Método | Ruta |
|---|---|
| GET | `notificaciones/[?no_leidas=1][&desde=<fecha-hora ISO>]` |
| GET | `notificaciones/cantidad_no_leidas/` → `{"cantidad": N}` |
| POST | `notificaciones/<id>/marcar_leida/` |
| POST | `notificaciones/marcar_todas_leidas/` |

### Pagos

| Método | Ruta | Notas |
|---|---|---|
| GET | `pagos/[?empleado=&desde=&hasta=&pendientes=1]` | El empleado ve solo los suyos |
| POST | `pagos/` | `{empleado, fecha, hora?, monto, observacion?}` registra un **adelanto** (solo el encargado) |
| POST | `pagos/<id>/anular/` | `{motivo}` |

### Liquidaciones

| Método | Ruta | Notas |
|---|---|---|
| GET | `liquidaciones/[?empleado=&estado=VIGENTE]` | |
| GET | `liquidaciones/<id>/` | Incluye `dias`: detalle por día con su estado de pago |
| GET | `liquidaciones/previsualizar/?empleado=<id>[&hasta=]` | Lo que se liquidaría, sin guardar nada |
| POST | `liquidaciones/` | `{empleado, hasta?, monto_pagado, fecha_pago?, hora_pago?, observacion?}` |
| POST | `liquidaciones/<id>/anular/` | `{motivo}`. Solo la última vigente |

```json
GET /api/liquidaciones/previsualizar/?empleado=3
{
  "empleado": 3, "modalidad": "DIARIA", "desde": "2026-11-09", "hasta": "2026-11-09",
  "saldo_anterior": 0.0, "minutos_trabajados": 0, "horas_trabajadas": "0:00",
  "ganado": 0.0, "retiros": 0.0, "adelantos": 0.0, "total_a_pagar": 0.0,
  "dias_con_turno_abierto": [], "dias": []
}
```

### Sincronización

El celular del empleado registra sin conexión y sincroniza con dos endpoints. Primero **sube** lo que
hizo y después **baja** lo que cambió en el servidor. La lógica está en `agenda/sincronizacion.py`.

#### `POST sync/subir/`

Recibe las operaciones **en el orden en que se hicieron** en el celular. Cada una lleva su
`id_operacion` (UUID generado en el teléfono) y el `momento` en que el empleado la hizo, según el reloj
del celular. `enviado_en` es la hora del celular al enviar: con eso el servidor mide el desfase del reloj.

| `tipo` | `datos` |
|---|---|
| `FICHAJE_ALTA` | `{id, fecha, hora, tipo: ENTRADA\|SALIDA, motivo}` |
| `FICHAJE_ANULAR` | `{id}` |
| `RETIRO_ALTA` | `{id, fecha, hora, producto, cantidad}` |
| `RETIRO_MODIFICAR` | `{id, producto, cantidad}` |
| `RETIRO_ANULAR` | `{id}` |

```json
POST /api/sync/subir/
{
  "enviado_en": "2026-11-23T00:51:26.613-03:00",
  "operaciones": [
    {"id_operacion": "ec20b33c-…", "tipo": "FICHAJE_ALTA", "momento": "2026-11-23T00:49:06.613-03:00",
     "datos": {"id": "2fdec8bb-…", "fecha": "2026-11-23", "hora": "08:05:00", "tipo": "ENTRADA", "motivo": ""}},
    {"id_operacion": "a7df3607-…", "tipo": "RETIRO_ALTA", "momento": "2026-11-23T00:51:06.613-03:00",
     "datos": {"id": "e1fc8b54-…", "fecha": "2026-11-23", "hora": "08:20:00", "producto": "ac3232f6-…", "cantidad": 3}}
  ]
}

200
{
  "servidor_en": "2026-11-23T00:52:06.616964-03:00",
  "desfase_reloj_segundos": 40,
  "resultados": [
    {"id_operacion": "ec20b33c-…", "estado": "ACEPTADA", "motivo": ""},
    {"id_operacion": "a7df3607-…", "estado": "RECHAZADA",
     "motivo": "Supera el máximo diario de Café (2). Ya retiró 0 hoy; puede retirar hasta 2 más."}
  ]
}
```

- **Idempotente.** Si se reenvía una operación ya procesada (por ejemplo, porque se cortó la conexión
  antes de recibir la respuesta), se devuelve el mismo resultado y no se aplica de nuevo. Un alta con un
  `id` que ya existe tampoco duplica.
- **Cada operación se resuelve sola.** Una rechazada no frena a las siguientes. La respuesta es 200
  aunque haya rechazos; solo es 400 si el cuerpo está mal formado (falta `enviado_en`, un `tipo`
  desconocido, más de 500 operaciones).
- **Desfase del reloj** = hora del servidor − `enviado_en` (positivo = el celular atrasa). El `momento`
  de cada operación se corrige con ese desfase. Así, el plazo de 10 minutos se cuenta con la hora en que
  el empleado actuó, aunque la operación llegue horas después.
- Si el desfase supera el parámetro `desfase_reloj_minutos` (5): también se corrigen la fecha y la hora
  de la hoja (al minuto) y el encargado recibe un aviso destacado, como mucho uno por hora por empleado.
- Las operaciones pasan por `servicios.py`, con las mismas reglas, auditoría y avisos que en línea.
  Diferencias propias de la sincronización:
  - Un fichaje que el servidor ve fuera de tolerancia pero llegó **sin motivo** se acepta igual, y el
    aviso lo destaca como "sin motivo".
  - Lo que llega para un **día liquidado** se acepta y aparece como diferencia en la liquidación.
- Todo queda registrado en `OperacionSync`; el encargado lo ve en el admin como *Operaciones sincronizadas*.

#### `GET sync/bajar/[?desde=<marca>]`

Devuelve lo que necesita la libreta. Hay que guardar la `marca` de la respuesta y mandarla como `desde`
la próxima vez (sin `desde`, baja todo y `completo` es `true`).

| Clave | Contenido |
|---|---|
| `productos`, `parametros`, `feriados`, `tarifas`, `horarios` | Catálogo **completo** cada vez (se reemplaza en el celular; así se reflejan las bajas). Feriados desde el alta hasta un año adelante; horarios de la semana pasada a 60 días adelante |
| `fichajes`, `retiros` | Los **propios** que cambiaron desde `desde`, incluidas las correcciones del encargado (`corregido`, `origen`) |
| `pagos`, `liquidaciones` | Los propios que cambiaron desde `desde` |

```json
GET /api/sync/bajar/
{
  "marca": "2026-11-23T00:52:18.217025-03:00",
  "completo": true,
  "productos": [{"id": "312b2ae4-…", "nombre": "Agua mineral 500 ml", "precio_costo": 600.0, "max_diario": 2,
                 "codigo_barra": "AGENDAPP-0001", "activo": true, "actualizado": "…"}, …],
  "parametros": […], "feriados": […], "tarifas": […], "horarios": […],
  "fichajes": [{"id": "2fdec8bb-…", "fecha": "2026-11-23", "hora": "08:05:00", "tipo": "ENTRADA", "motivo": "",
                "fuera_de_tolerancia": false, "anulado": false, "anulado_en": null, "origen": "EMPLEADO",
                "corregido": false, "registrado_en": "2026-11-23T00:49:46.613000-03:00", "actualizado": "…"}],
  "retiros": [], "pagos": [], "liquidaciones": []
}
```

Los movimientos se filtran por `actualizado` con **2 minutos de solape** antes de la marca: alguno
puede repetirse, pero ninguno se pierde por una carrera entre guardar y consultar. El celular los aplica
por `id`, así que repetirlos no tiene efecto. Los catálogos usan los mismos campos que sus endpoints
propios.

## Errores

| Código | Cuándo | Forma |
|---|---|---|
| 400 | Una regla de negocio no se cumple | `{"detalle": ["mensaje", …]}` |
| 400 | Error de un campo (serializer) | `{"campo": ["mensaje"]}` |
| 401 | Falta el token o venció | `{"detail": "…"}` (formato de DRF) |
| 403 | No tiene permiso | `{"detail": "Solo el encargado puede realizar esta acción."}` |
| 409 | Conflicto: eliminar o modificar algo protegido | `{"detalle": "mensaje"}` |

Los mensajes están escritos para mostrarse tal cual al usuario. Ejemplos reales:

```json
POST /api/tarifas/  {"empleado": 2, "monto": "3000", "vigente_desde": "2026-11-01"}
400 {"detalle": ["La fecha de vigencia no puede ser anterior a hoy."]}

POST /api/liquidaciones/  {"empleado": 2, "monto_pagado": "100", "hasta": "2026-11-10"}
400 {"detalle": ["La fecha hasta no puede ser anterior al 21/11/2026 (día siguiente a la última liquidación)."]}

DELETE /api/feriados/<id del 01/01/2026>/
409 {"detalle": "El feriado del 01/01/2026 ya pasó: no se puede cargar, modificar ni eliminar porque cambiaría lo que se pagó ese día."}
```

La app interpreta estos formatos en `data/remote/ApiError.kt` (FrontEnd).
