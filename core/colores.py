"""Colores que elige una persona y terminan en una página: formato y contraste.

El único formato que se acepta es ``#rrggbb``: es lo que emite ``<input type="color">`` y lo único que se
puede interpolar en una custom property de CSS sin riesgo de inyectar otra cosa.
"""

import re

from django.core.exceptions import ValidationError

COLOR_HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")
#: WCAG 2.1 AA para texto normal.
CONTRASTE_MINIMO = 4.5
MENSAJE_COLOR = "Escribí el color como #RRGGBB, por ejemplo #5059bc."


def es_color(valor):
    return isinstance(valor, str) and COLOR_HEX.match(valor) is not None


def _canales(color):
    return tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))


def _luminancia(canales):
    def lineal(canal):
        c = canal / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    rojo, verde, azul = (lineal(c) for c in canales)
    return 0.2126 * rojo + 0.7152 * verde + 0.0722 * azul


def _contra_blanco(canales):
    return 1.05 / (_luminancia(canales) + 0.05)


def contraste_con_blanco(color):
    """Relación de contraste WCAG entre ``color`` y el texto blanco, de 1 a 21."""
    return _contra_blanco(_canales(color))


def contraste_legible(relacion):
    """``3.18`` → ``«3,1»``: se trunca, para que 4,49 no se lea como el 4,5 que no alcanza."""
    return f"{int(relacion * 10) / 10:.1f}".replace(".", ",")


def opacidad_de_capa(color):
    """Opacidad mínima (0,70 a 1) de una capa de ``color`` para que el texto blanco se lea sobre **cualquier** imagen.

    El peor caso es un pixel blanco debajo de la capa. Un color justo en el mínimo da 1: la imagen no se ve.
    """
    canales = _canales(color)
    for centesimas in range(70, 100):
        alfa = centesimas / 100
        if _contra_blanco(tuple(c * alfa + 255 * (1 - alfa) for c in canales)) >= CONTRASTE_MINIMO:
            return alfa
    return 1.0


def validar_color(valor):
    if not es_color(valor):
        raise ValidationError(MENSAJE_COLOR)


def validar_contraste(valor):
    """El texto blanco se tiene que leer sobre ``valor`` (4,5:1)."""
    if not es_color(valor):
        return  # el formato lo informa ``validar_color``
    relacion = contraste_con_blanco(valor)
    if relacion < CONTRASTE_MINIMO:
        raise ValidationError(
            f"El texto blanco no se lee bien sobre este color ({contraste_legible(relacion)}:1; mínimo 4,5:1)."
        )
