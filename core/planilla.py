"""Escritura rápida de libros XLSX de solo datos (Cambio 689).

``openpyxl`` arma un objeto por celda y serializa cada uno por separado: con 20.000 casos
× 35 columnas eso son 5 s de CPU, y mientras duran el proceso no atiende bien a nadie más.
Acá el XML de las hojas se escribe como texto y ``openpyxl`` pone el resto —índice del
libro, estilos y formato de fechas—, así que el archivo se lee igual que antes.

Sirve para hojas sin formato, fórmulas ni anchos de columna. Para lo demás, ``openpyxl``.
"""

import re
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel

#: Filas que se juntan antes de comprimir: fila por fila son decenas de miles de escrituras.
FILAS_POR_TROZO = 500

#: Tope de caracteres de una celda en Excel. ``openpyxl`` también corta ahí.
LARGO_MAXIMO = 32_767

#: Lo que XML 1.0 no admite y puede venir en un texto cargado por una persona.
_NO_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

_ABRE_HOJA = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
)
_CIERRA_HOJA = "</sheetData></worksheet>"
_CARPETA_HOJAS = "xl/worksheets/"


def escribir_libro(destino, hojas):
    """Escribe en ``destino`` (un archivo binario) un XLSX con ``hojas``: ``(nombre, filas)``.

    Cada fila es una lista de valores ya saneados (:func:`core.exportacion.celda_segura`).
    ``filas`` puede ser un generador y se recorre una sola vez.
    """
    libro = Workbook(write_only=True)
    with ZipFile(destino, "w", ZIP_DEFLATED) as archivo:
        for numero, (nombre, filas) in enumerate(hojas, 1):
            hoja = libro.create_sheet(nombre)
            with archivo.open(f"{_CARPETA_HOJAS}sheet{numero}.xml", "w", force_zip64=True) as salida:
                for trozo in _trozos_de_hoja(hoja, filas):
                    salida.write(trozo.encode())

        # Va al final: los estilos de fecha se registran en el libro al escribir las celdas.
        esqueleto = BytesIO()
        libro.save(esqueleto)
        with ZipFile(esqueleto) as partes:
            for parte in partes.namelist():
                if not parte.startswith(_CARPETA_HOJAS):
                    archivo.writestr(parte, partes.read(parte))


def _trozos_de_hoja(hoja, filas):
    letras = []
    pendiente = [_ABRE_HOJA]
    for numero, fila in enumerate(filas, 1):
        while len(letras) < len(fila):
            letras.append(get_column_letter(len(letras) + 1))
        celdas = "".join([_celda(hoja, f"{letra}{numero}", valor) for letra, valor in zip(letras, fila)])
        pendiente.append(f'<row r="{numero}">{celdas}</row>')
        if len(pendiente) >= FILAS_POR_TROZO:
            yield "".join(pendiente)
            pendiente = []
    pendiente.append(_CIERRA_HOJA)
    yield "".join(pendiente)


def _celda(hoja, referencia, valor):
    if valor is None or valor == "":
        return f'<c r="{referencia}"/>'  # vacía pero presente: todas las filas miden lo mismo
    if type(valor) is str:
        texto = escape(_NO_XML.sub("", valor[:LARGO_MAXIMO]), {"\r": "&#13;"})
        return f'<c r="{referencia}" t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>'
    if type(valor) is int:
        return f'<c r="{referencia}"><v>{valor}</v></c>'
    return _celda_con_openpyxl(hoja, referencia, valor)


def _celda_con_openpyxl(hoja, referencia, valor):
    """Fechas, decimales y booleanos: el tipo y el formato los decide ``openpyxl``."""
    celda = WriteOnlyCell(hoja, value=valor)
    if celda.data_type == "s":  # una subclase de `str`, como un texto traducible ya resuelto
        return _celda(hoja, referencia, str(celda.value))
    if celda.data_type == "b":
        return f'<c r="{referencia}" t="b"><v>{int(valor)}</v></c>'
    numero = to_excel(valor, hoja.parent.epoch) if celda.is_date else celda.value
    return f'<c r="{referencia}" s="{celda.style_id}"><v>{numero}</v></c>'
