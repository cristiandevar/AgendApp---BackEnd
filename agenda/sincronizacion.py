"""
Sincronización con el celular del empleado.

SUBIR: el celular manda, en orden, las operaciones que hizo (con o sin conexión):
alta y anulación de fichajes; alta, modificación y anulación de retiros. Cada una trae
su id (lo genera el celular) y el momento en que el empleado la hizo según su reloj.

- Idempotente: si llega una operación ya procesada, se devuelve el resultado guardado.
- Cada operación se procesa sola: si una se rechaza, las demás siguen.
- Se usan los mismos servicios que valida, audita y notifica (`servicios.py`).
- Desfase del reloj = hora del servidor − hora del celular al enviar. Con él se corrige
  el momento de cada acción (así el plazo de 10 minutos se cuenta con la hora en que el
  empleado la hizo, aunque llegue tarde). Si supera el parámetro `desfase_reloj_minutos`,
  también se corrige la fecha y hora de la hoja y se avisa al encargado.
- Lo que llega para un día liquidado se acepta (ya ocurrió) y aparece como diferencia.

BAJAR: lo que el celular necesita para la libreta. El catálogo va completo siempre
(es chico y así se reflejan las bajas); los movimientos del empleado, solo los que
cambiaron desde la última marca (con un pequeño solape, porque reenviar es inocuo).
"""
import uuid
from datetime import datetime, timedelta

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from django.utils import timezone

from . import servicios
from .models import (
    Feriado, Fichaje, HorarioAsignado, Liquidacion, Notificacion, OperacionSync, Pago, Parametro,
    Producto, Retiro, TarifaHora,
)

Tipo = OperacionSync.Tipo
SOLAPE_BAJADA = timedelta(minutes=2)
AVISO_RELOJ_CADA = timedelta(hours=1)


# ---------- Desfase del reloj ----------

def desfase_segundos(enviado_en, ahora):
    """Hora del servidor menos hora del celular, en segundos (positivo = el celular atrasa)."""
    return round((ahora - enviado_en).total_seconds())


def margen_desfase_segundos():
    return int(Parametro.obtener(Parametro.Clave.DESFASE_RELOJ_MINUTOS)) * 60


def corregir_fecha_hora(fecha, hora, desfase):
    """Fecha y hora de la hoja corregidas por el desfase, al minuto."""
    tz = timezone.get_current_timezone()
    momento = datetime.combine(fecha, hora, tzinfo=tz) + timedelta(seconds=desfase)
    momento = momento.astimezone(tz).replace(second=0, microsecond=0)
    return momento.date(), momento.time()


def _texto_desfase(desfase):
    minutos = round(abs(desfase) / 60)
    return f"{minutos} min {'atrasado' if desfase > 0 else 'adelantado'}"


def _avisar_reloj(empleado, desfase, ahora):
    """Un aviso destacado al encargado, como mucho uno por hora por empleado."""
    reciente = Notificacion.objects.filter(
        empleado=empleado, tipo=Notificacion.Tipo.RELOJ_DESAJUSTADO, creada_en__gte=ahora - AVISO_RELOJ_CADA,
    ).exists()
    if reciente:
        return
    servicios._notificar(
        Notificacion.Tipo.RELOJ_DESAJUSTADO, empleado, timezone.localdate(ahora), None,
        f"El celular de {empleado.nombre_completo} tiene el reloj {_texto_desfase(desfase)}. "
        "Sus fichajes y retiros se corrigieron con la hora del servidor.",
        destacada=True,
    )


# ---------- Subir ----------

def _uuid(datos, campo="id"):
    valor = datos.get(campo)
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError):
        raise ValidationError(f"Falta o es inválido el id ({campo}).")


def _fecha_hora(datos, desfase, corregir):
    try:
        fecha = datetime.strptime(str(datos["fecha"]), "%Y-%m-%d").date()
        hora = datetime.strptime(str(datos["hora"])[:5], "%H:%M").time()
    except (KeyError, ValueError):
        raise ValidationError("Fecha u hora inválida.")
    if corregir:
        fecha, hora = corregir_fecha_hora(fecha, hora, desfase)
    return fecha, hora


def _producto(datos):
    try:
        return Producto.objects.get(pk=_uuid(datos, "producto"))
    except Producto.DoesNotExist:
        raise ValidationError("El producto no existe.")


def _cantidad(datos):
    try:
        cantidad = int(datos.get("cantidad"))
    except (TypeError, ValueError):
        raise ValidationError("Cantidad inválida.")
    if cantidad < 1:
        raise ValidationError("La cantidad tiene que ser al menos 1.")
    return cantidad


def _propio(modelo, empleado, id_, que):
    try:
        return modelo.objects.get(pk=id_, empleado=empleado)
    except modelo.DoesNotExist:
        raise ValidationError(f"No se encontró el {que} en el servidor.")


def _aplicar(empleado, tipo, datos, momento, desfase, corregir_hora):
    """Aplica una operación. Devuelve el id de la entidad afectada o lanza ValidationError."""
    if tipo == Tipo.FICHAJE_ALTA:
        id_ = _uuid(datos)
        existente = Fichaje.objects.filter(pk=id_).first()
        if existente:  # ya había llegado por otra operación: no se duplica
            if existente.empleado_id != empleado.pk:
                raise ValidationError("El fichaje pertenece a otro empleado.")
            return id_
        fecha, hora = _fecha_hora(datos, desfase, corregir_hora)
        tipo_fichaje = datos.get("tipo")
        if tipo_fichaje not in Fichaje.Tipo.values:
            raise ValidationError("Tipo de fichaje inválido.")
        servicios.registrar_fichaje(
            empleado, fecha=fecha, hora=hora, tipo=tipo_fichaje, motivo=datos.get("motivo") or "",
            registrado_en=momento, id=id_, desde_sincronizacion=True, desfase_reloj_segundos=desfase,
        )
        return id_

    if tipo == Tipo.FICHAJE_ANULAR:
        fichaje = _propio(Fichaje, empleado, _uuid(datos), "fichaje")
        servicios.anular_fichaje_empleado(fichaje, empleado, ahora=momento)
        return fichaje.pk

    if tipo == Tipo.RETIRO_ALTA:
        id_ = _uuid(datos)
        existente = Retiro.objects.filter(pk=id_).first()
        if existente:
            if existente.empleado_id != empleado.pk:
                raise ValidationError("El retiro pertenece a otro empleado.")
            return id_
        fecha, hora = _fecha_hora(datos, desfase, corregir_hora)
        servicios.registrar_retiro(
            empleado, fecha=fecha, hora=hora, producto=_producto(datos), cantidad=_cantidad(datos),
            registrado_en=momento, id=id_, desfase_reloj_segundos=desfase,
        )
        return id_

    if tipo == Tipo.RETIRO_MODIFICAR:
        retiro = _propio(Retiro, empleado, _uuid(datos), "retiro")
        servicios.modificar_retiro_empleado(
            retiro, empleado, producto=_producto(datos), cantidad=_cantidad(datos), ahora=momento,
        )
        return retiro.pk

    if tipo == Tipo.RETIRO_ANULAR:
        retiro = _propio(Retiro, empleado, _uuid(datos), "retiro")
        servicios.anular_retiro_empleado(retiro, empleado, ahora=momento)
        return retiro.pk

    raise ValidationError(f"Tipo de operación desconocido: {tipo}.")


def _resultado(op):
    return {"id_operacion": str(op.id), "estado": op.estado, "motivo": op.motivo}


def subir(empleado, *, enviado_en, operaciones, ahora=None):
    """
    `operaciones`: lista de dicts {id_operacion, tipo, momento (datetime), datos}, en el
    orden en que se hicieron en el celular. Devuelve el desfase y el resultado de cada una.
    """
    ahora = ahora or timezone.now()
    desfase = desfase_segundos(enviado_en, ahora)
    corregir_hora = abs(desfase) > margen_desfase_segundos()
    resultados = []
    nuevas = 0

    for op in operaciones:
        previa = OperacionSync.objects.filter(pk=op["id_operacion"]).first()
        if previa:
            if previa.empleado_id != empleado.pk:
                resultados.append({"id_operacion": str(op["id_operacion"]), "estado": OperacionSync.Estado.RECHAZADA,
                                   "motivo": "La operación pertenece a otro empleado."})
            else:
                resultados.append(_resultado(previa))  # reenvío: misma respuesta, sin aplicar de nuevo
            continue

        momento = op["momento"] + timedelta(seconds=desfase)
        datos = op.get("datos") or {}
        estado, motivo, entidad = OperacionSync.Estado.ACEPTADA, "", None
        try:
            with transaction.atomic():
                entidad = _aplicar(empleado, op["tipo"], datos, momento, desfase, corregir_hora)
        except ValidationError as e:
            estado, motivo = OperacionSync.Estado.RECHAZADA, " ".join(e.messages)
        except ObjectDoesNotExist:
            estado, motivo = OperacionSync.Estado.RECHAZADA, "No se encontró el dato en el servidor."

        registro = OperacionSync.objects.create(
            id=op["id_operacion"], empleado=empleado, tipo=op["tipo"], entidad_id=entidad,
            momento_celular=op["momento"], momento_corregido=momento, desfase_reloj_segundos=desfase,
            datos=datos, estado=estado, motivo=motivo,
        )
        resultados.append(_resultado(registro))
        nuevas += 1

    if nuevas and corregir_hora:
        _avisar_reloj(empleado, desfase, ahora)

    return {"servidor_en": timezone.localtime(ahora), "desfase_reloj_segundos": desfase, "resultados": resultados}


# ---------- Bajar ----------

def bajar(empleado, *, desde=None, ahora=None):
    """
    Datos para la libreta. `desde` = la `marca` de la bajada anterior (None = todo).
    Devuelve querysets; la vista los serializa.
    """
    ahora = ahora or timezone.now()
    hoy = timezone.localdate(ahora)

    def movimientos(modelo):
        qs = modelo.objects.filter(empleado=empleado)
        return qs if desde is None else qs.filter(actualizado__gte=desde - SOLAPE_BAJADA)

    # Catálogo completo (los mismos rangos que descargaba la app hasta la Fase 3).
    desde_feriados = min(empleado.fecha_alta, hoy) - timedelta(days=1)
    return {
        "marca": timezone.localtime(ahora),
        "completo": desde is None,
        "productos": Producto.objects.filter(activo=True),
        "parametros": Parametro.objects.all(),
        "feriados": Feriado.objects.filter(fecha__gte=desde_feriados, fecha__lte=hoy + timedelta(days=365)),
        "tarifas": TarifaHora.objects.filter(empleado=empleado),
        "horarios": HorarioAsignado.objects.filter(
            empleado=empleado, fecha__gte=hoy - timedelta(days=7), fecha__lte=hoy + timedelta(days=60),
        ),
        "fichajes": movimientos(Fichaje),
        "retiros": movimientos(Retiro).select_related("producto"),
        "pagos": movimientos(Pago),
        "liquidaciones": movimientos(Liquidacion),
    }
