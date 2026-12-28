"""La sigla de dos letras de cada provincia, para el código de quien no tiene documento.

Vive en el código y no en una columna de `core.Provincia`: la tabla se recarga desde el
fixture en cada arranque y pisaría el valor. Son fijas: cambiar una cambia los códigos que
se generen de ahí en más, no los ya asignados. Por eso Chaco (CH), Chubut (CU), Córdoba (CO)
y Corrientes (CR), que comparten letras, se resolvieron a mano.
"""

from __future__ import annotations

import unicodedata

#: Nacidos en otro país: no hay provincia que poner.
SIGLA_EXTERIOR = "EX"

#: Nombre de `core/fixtures/localidad_municipio_provincia.json`, sin tildes y en minúsculas.
SIGLAS = {
    "ciudad autonoma de buenos aires": "CF",
    "buenos aires": "BA",
    "catamarca": "CA",
    "cordoba": "CO",
    "corrientes": "CR",
    "chaco": "CH",
    "chubut": "CU",
    "entre rios": "ER",
    "formosa": "FO",
    "jujuy": "JU",
    "la pampa": "LP",
    "la rioja": "LR",
    "mendoza": "MZ",
    "misiones": "MI",
    "neuquen": "NQ",
    "rio negro": "RN",
    "salta": "SA",
    "san juan": "SJ",
    "san luis": "SL",
    "santa cruz": "SC",
    "santa fe": "SF",
    "santiago del estero": "SE",
    "tucuman": "TU",
    "tierra del fuego, antartida e islas del atlantico sur": "TF",
}


def sin_tildes(texto):
    """``texto`` sin tildes ni diéresis; la eñe queda como ene."""
    descompuesto = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(letra for letra in descompuesto if not unicodedata.combining(letra))


def sigla_de_provincia(nombre):
    """La sigla de la provincia, o ``None`` si el nombre no es el de una de las 24."""
    return SIGLAS.get(" ".join(sin_tildes(nombre).lower().split()))
