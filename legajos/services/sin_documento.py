"""El legajo de una persona que no tiene documento (Cambio 699).

El DNI queda vacío —no se inventa uno (Cambio 469)— y la persona se identifica con un
código propio: iniciales, año, provincia de nacimiento y un número, ``MF97BA-1``. Es la
**única** puerta que lo genera: la usan todos los módulos que dan de alta personas.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.models import Localidad, Provincia
from core.provincias import SIGLA_EXTERIOR, sigla_de_provincia, sin_tildes

from ..models import Ciudadano
from .ciudadanos import CiudadanosService

#: Altas simultáneas con la misma base que se toleran antes de rendirse.
MAXIMO_INTENTOS = 20

OBLIGATORIO = "Este dato es obligatorio para quien no tiene documento."
SIN_LETRAS = "Tiene que tener al menos una letra."
FECHA_FUTURA = "La fecha de nacimiento no puede ser futura."
PROVINCIA_SIN_SIGLA = "Elegí una de las provincias del listado."
LOCALIDAD_DE_OTRA_PROVINCIA = "La localidad no es de esa provincia."
PAIS_LARGO = "El nombre del país es demasiado largo."
TEXTO_LARGO = "Admite hasta {maximo} caracteres."
PROVINCIA_O_PAIS = "Cargá la provincia o el otro país, no los dos."


def _inicial(texto):
    return next((letra for letra in sin_tildes(texto).upper() if "A" <= letra <= "Z"), "")


def base_del_codigo(nombre, apellido, fecha_nacimiento, sigla):
    """El código sin su número: ``MF97BA``."""
    return f"{_inicial(nombre)}{_inicial(apellido)}{fecha_nacimiento.year % 100:02d}{sigla}"


def _ultimo_numero(base):
    codigos = Ciudadano.objects.filter(codigo_sin_documento__istartswith=f"{base}-").values_list(
        "codigo_sin_documento", flat=True
    )
    # Se compara como número: como texto, «-10» queda antes que «-2».
    return max((int(codigo.rsplit("-", 1)[1]) for codigo in codigos), default=0)


def lugar_por_nombre(provincia, localidad):
    """``(Provincia, Localidad)`` por nombre; ``None`` en lo que falte o no se encuentre.

    El nombre de una localidad se repite entre municipios de una provincia: para el lugar de
    nacimiento alcanza con cualquiera de ellas.
    """
    provincia = Provincia.objects.filter(nombre=provincia).order_by("pk").first() if provincia else None
    if not provincia or not localidad:
        return provincia, None
    return provincia, (
        Localidad.objects.filter(nombre=localidad, municipio__provincia=provincia).order_by("pk").first()
    )


def _limpiar(datos):
    limpio = {campo: datos.get(campo) for campo in ("genero", "fecha_nacimiento", "provincia", "localidad")}
    limpio.update({campo: " ".join(str(datos.get(campo) or "").split()) for campo in ("nombre", "apellido", "pais")})
    return limpio


def validar_datos(datos):
    """``{campo: mensaje}`` de lo que falta o no sirve para dar el alta. Vacío si está bien."""
    datos = _limpiar(datos)
    errores = {}
    for campo in ("nombre", "apellido"):
        if not datos[campo]:
            errores[campo] = OBLIGATORIO
        elif not _inicial(datos[campo]):
            errores[campo] = SIN_LETRAS
        elif len(datos[campo]) > (maximo := Ciudadano._meta.get_field(campo).max_length):
            errores[campo] = TEXTO_LARGO.format(maximo=maximo)
    for campo in ("genero", "fecha_nacimiento"):
        if not datos[campo]:
            errores[campo] = OBLIGATORIO
    if datos["fecha_nacimiento"] and datos["fecha_nacimiento"] > timezone.localdate():
        errores["fecha_nacimiento"] = FECHA_FUTURA

    provincia, localidad = datos["provincia"], datos["localidad"]
    if datos["pais"]:
        if provincia or localidad:
            errores["pais"] = PROVINCIA_O_PAIS
        elif len(datos["pais"]) > Ciudadano._meta.get_field("pais_nacimiento").max_length:
            errores["pais"] = PAIS_LARGO
        return errores
    if not provincia:
        errores["provincia"] = OBLIGATORIO
    elif sigla_de_provincia(provincia.nombre) is None:
        errores["provincia"] = PROVINCIA_SIN_SIGLA
    # Sin localidad se puede: el catálogo no las tiene todas (Santiago del Estero trae dos).
    if localidad and provincia and (localidad.municipio is None or localidad.municipio.provincia_id != provincia.pk):
        errores["localidad"] = LOCALIDAD_DE_OTRA_PROVINCIA
    return errores


def _comparable(texto):
    return " ".join(sin_tildes(texto).lower().split())


def legajos_parecidos(apellido, fecha_nacimiento):
    """Los legajos con ese apellido y esa fecha de nacimiento, tengan DNI o no.

    El nombre no se compara: suele venir abreviado o con otro orden. Las tildes se sacan en
    Python porque no todos los motores las ignoran igual.
    """
    buscado = _comparable(apellido)
    candidatos = Ciudadano.objects.filter(activo=True, fecha_nacimiento=fecha_nacimiento).order_by("nombre", "pk")
    return [persona for persona in candidatos if _comparable(persona.apellido) == buscado]


def crear_sin_documento(datos):
    """Da de alta el legajo y le asigna el código. Devuelve el `Ciudadano`.

    ``datos``: ``nombre``, ``apellido``, ``genero``, ``fecha_nacimiento`` (`date`) y el lugar
    de nacimiento, que es ``provincia`` y, si figura en el catálogo, ``localidad`` (instancias), o ``pais`` (texto)
    si nació afuera. Lo que falta o no sirve sale como `ValidationError` por campo.

    No busca si la persona ya tiene un legajo (`legajos_parecidos`): eso lo resuelve quien la
    llama, porque un link público no puede revelarlo y el backoffice sí.
    """
    limpio = _limpiar(datos)
    if errores := validar_datos(limpio):
        raise ValidationError(errores)

    persona = Ciudadano(
        nombre=limpio["nombre"],
        apellido=limpio["apellido"],
        genero=limpio["genero"],
        fecha_nacimiento=limpio["fecha_nacimiento"],
        provincia_nacimiento=limpio["provincia"],
        localidad_nacimiento=limpio["localidad"],
        pais_nacimiento=limpio["pais"] or None,
        dni_fisico=Ciudadano.DniFisico.NO_TIENE,
    )
    persona.clean_fields(exclude=["dni"])

    sigla = SIGLA_EXTERIOR if limpio["pais"] else sigla_de_provincia(limpio["provincia"].nombre)
    base = base_del_codigo(limpio["nombre"], limpio["apellido"], limpio["fecha_nacimiento"], sigla)
    primero = _ultimo_numero(base) + 1
    # Se avanza de a uno y no se relee el último: dentro de una transacción REPEATABLE READ,
    # MySQL seguiría sin mostrar la fila que ganó el número y el reintento chocaría siempre.
    for numero in range(primero, primero + MAXIMO_INTENTOS):
        persona.codigo_sin_documento = f"{base}-{numero}"
        try:
            with transaction.atomic():
                persona.save(force_insert=True)
        except IntegrityError:
            if numero == primero + MAXIMO_INTENTOS - 1:
                raise
            persona.pk = None
            continue
        break
    transaction.on_commit(CiudadanosService.invalidate_ciudadanos_cache)
    return persona
