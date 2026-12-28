"""Las personas de una tabla del formulario, como legajos y vínculos de la persona titular (Cambio 703).

Solo corre con la persona titular validada: lo que se tipeó en el link no crea legajos solo
(B-SEG-04). Repetirlo no duplica: un integrante que ya es vínculo de la titular se saltea.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.dateparse import parse_date

from core.dni import dni_valido, normalizar_dni
from core.provincias import sin_tildes
from legajos.models import Ciudadano
from legajos.models.contactos import TipoVinculo, VinculoFamiliar
from legajos.services.sin_documento import crear_sin_documento, legajos_parecidos, lugar_por_nombre
from programas.services.becas import registrar_traza
from programas.services.condiciones import filas_de
from programas.services.foto_campos import etiqueta_de_fila, repetibles_de
from programas.services.personas import fecha_iso

GENEROS = {"f": "F", "femenino": "F", "mujer": "F", "m": "M", "masculino": "M", "varon": "M", "hombre": "M",
           "x": "X", "no binario": "X"}  # fmt: skip

#: Primera palabra de la respuesta de parentesco → vínculo. Lo que no está es «Otro».
PARENTESCOS = {
    TipoVinculo.HIJO: ("hijo", "hija"),
    TipoVinculo.PAREJA: ("pareja", "conyuge", "esposo", "esposa", "concubino", "concubina"),
    TipoVinculo.PADRE: ("padre",),
    TipoVinculo.MADRE: ("madre",),
    TipoVinculo.HERMANO: ("hermano", "hermana"),
    TipoVinculo.ABUELO: ("abuelo", "abuela"),
    TipoVinculo.TIO: ("tio", "tia"),
    TipoVinculo.PRIMO: ("primo", "prima"),
    TipoVinculo.CUÑADO: ("cunado", "cunada"),
    TipoVinculo.YERNO: ("yerno", "nuera"),
    TipoVinculo.SUEGRO: ("suegro", "suegra"),
    TipoVinculo.TUTOR: ("tutor", "tutora"),
}


@dataclass
class Resultado:
    vinculados: int = 0
    problemas: list = field(default_factory=list)


class _NoSeCrea(Exception):
    pass


def tablas_con_legajo(formulario):
    """``[(grupo, mapa)]`` de las tablas del caso marcadas como «cada fila es una persona»."""
    return [
        (grupo, grupo["repetible"]["legajos"])
        for grupo, _campos in repetibles_de(formulario.definicion)
        if grupo["repetible"].get("legajos")
    ]


def puede_crear_integrantes(formulario):
    """¿La persona titular ya está validada y el caso tiene filas para pasar a legajos?"""
    return bool(
        formulario.validado_renaper
        and formulario.ciudadano_id
        and any(filas_de((formulario.respuestas or {}).get(g["clave"])) for g, _ in tablas_con_legajo(formulario))
    )


def _comparable(texto):
    return " ".join(sin_tildes(str(texto or "")).lower().split())


def _leer(fila, mapa):
    return {dato: str(fila.get(clave) or "").strip() for dato, clave in mapa.items()}


def _persona(datos):
    """Los datos de la fila, ya normalizados. Lanza `_NoSeCrea` con lo que falta o no sirve."""
    faltan = [texto for dato, texto in (("nombre", "el nombre"), ("apellido", "el apellido")) if not datos[dato]]
    genero = GENEROS.get(_comparable(datos["genero"]))
    if not genero:
        faltan.append("el sexo")
    if faltan:
        raise _NoSeCrea(f"falta {', '.join(faltan)}")
    dni = normalizar_dni(datos["documento"])
    if datos["documento"] and not dni_valido(dni):
        raise _NoSeCrea("el número de documento no es válido")
    return datos | {
        "genero": genero,
        "documento": dni,
        "fecha_nacimiento": parse_date(fecha_iso(datos.get("fecha_nacimiento")) or ""),
    }


def _es(legajo, persona):
    fecha = persona["fecha_nacimiento"]
    return (
        _comparable(legajo.nombre) == _comparable(persona["nombre"])
        and _comparable(legajo.apellido) == _comparable(persona["apellido"])
        and (not fecha or legajo.fecha_nacimiento == fecha)
    )


def _con_dni(persona):
    legajo = Ciudadano.objects.filter(dni=persona["documento"]).first()
    if legajo:
        # No se le escribe nada: el dato de la fila no está validado.
        if _comparable(legajo.apellido) != _comparable(persona["apellido"]):
            raise _NoSeCrea("ese documento ya está en un legajo con otro apellido")
        return legajo
    nuevo = Ciudadano(
        dni=persona["documento"],
        **{campo: persona[campo] for campo in ("nombre", "apellido", "genero", "fecha_nacimiento")},
    )
    nuevo.clean_fields()
    return Ciudadano.objects.get_or_create(
        dni=nuevo.dni,
        defaults={c: getattr(nuevo, c) for c in ("nombre", "apellido", "genero", "fecha_nacimiento")},
    )[0]


def _sin_dni(persona):
    fecha = persona["fecha_nacimiento"]
    if not fecha or not persona.get("provincia"):
        raise _NoSeCrea("sin documento hacen falta la fecha y la provincia de nacimiento")
    nombre = _comparable(persona["nombre"])
    if any(_comparable(legajo.nombre) == nombre for legajo in legajos_parecidos(persona["apellido"], fecha)):
        raise _NoSeCrea("ya hay un legajo parecido (mismo nombre y fecha de nacimiento): revisalo")
    provincia, localidad = lugar_por_nombre(persona["provincia"], persona.get("localidad"))
    return crear_sin_documento(
        {
            **{campo: persona[campo] for campo in ("nombre", "apellido", "genero")},
            "fecha_nacimiento": fecha,
            "provincia": provincia,
            "localidad": localidad,
        }
    )


def _tipo_de_vinculo(texto):
    palabra = next(iter(_comparable(texto).replace("/", " ").split()), "")
    return next((tipo for tipo, palabras in PARENTESCOS.items() if palabra in palabras), TipoVinculo.OTRO)


@transaction.atomic
def crear_integrantes(formulario, usuario):
    """Crea (o encuentra) el legajo de cada fila y lo vincula a la persona titular.

    Una fila que no se puede pasar no frena a las demás: vuelve en ``problemas``.
    """
    resultado = Resultado()
    if not puede_crear_integrantes(formulario):
        return resultado
    # Con la titular tomada: dos casos suyos a la vez no crean dos veces a la misma persona.
    titular = Ciudadano.objects.select_for_update().get(pk=formulario.ciudadano_id)
    familia = [titular, *(v.ciudadano_vinculado for v in titular.vinculos_como_principal.select_related(
        "ciudadano_vinculado"))]  # fmt: skip
    cambios = []
    for grupo, mapa in tablas_con_legajo(formulario):
        for numero, fila in enumerate(filas_de((formulario.respuestas or {}).get(grupo["clave"])), start=1):
            datos = _leer(fila, mapa)
            etiqueta = etiqueta_de_fila(grupo, numero)
            try:
                persona = _persona(datos)
                dni = persona["documento"]
                if any((dni and f.dni == dni) or _es(f, persona) for f in familia):
                    continue
                with transaction.atomic():
                    legajo = _con_dni(persona) if dni else _sin_dni(persona)
                    tipo = _tipo_de_vinculo(datos.get("parentesco"))
                    VinculoFamiliar.objects.get_or_create(
                        ciudadano_principal=titular,
                        ciudadano_vinculado=legajo,
                        tipo_vinculo=tipo,
                        defaults={"convive": True, "observaciones": f"Declarado en el caso {formulario.numero}"},
                    )
            except _NoSeCrea as motivo:
                resultado.problemas.append(f"{etiqueta}: {motivo}.")
                continue
            except ValidationError as error:
                resultado.problemas.append(f"{etiqueta}: {' '.join(error.messages)}")
                continue
            familia.append(legajo)
            resultado.vinculados += 1
            cambios.append(
                (f"Legajo · {etiqueta}", "", f"Vinculado como {TipoVinculo(tipo).label} ({legajo.documento})")
            )
    registrar_traza(formulario, usuario, cambios)
    return resultado
