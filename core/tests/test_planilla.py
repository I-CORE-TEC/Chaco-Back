"""El libro que escribe ``core.planilla`` se lee igual que el que escribía openpyxl (Cambio 689)."""

from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from django.test import SimpleTestCase
from openpyxl import Workbook, load_workbook

from core.planilla import escribir_libro

FILAS = [
    ["Texto", 'con <b> & "comillas"', " espacios ", "línea 1\nlínea 2", "ñandú 🙂"],
    [1, -2, 3.5, Decimal("10.25"), True],
    [None, "", date(2026, 12, 27), datetime(2026, 12, 27, 16, 44, 5), time(8, 30)],
    [],
    ["#N/A", "0012345", "a\r\nb", "x" * 40_000, 12345678901],
]


def _leer(contenido):
    libro = load_workbook(BytesIO(contenido))
    return {
        hoja.title: [[(celda.value, celda.number_format) for celda in fila] for fila in hoja.iter_rows()]
        for hoja in libro
    }


def _con_openpyxl(hojas):
    libro = Workbook(write_only=True)
    for nombre, filas in hojas:
        hoja = libro.create_sheet(nombre)
        for fila in filas:
            hoja.append(fila)
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


class EscribirLibroTests(SimpleTestCase):
    def _escribir(self, hojas):
        salida = BytesIO()
        escribir_libro(salida, hojas)
        return salida.getvalue()

    def test_se_lee_igual_que_el_de_openpyxl(self):
        hojas = [("Uno", FILAS), ("Dos & tres", [["a"], [date(2026, 1, 2)]])]
        self.assertEqual(_leer(self._escribir(hojas)), _leer(_con_openpyxl(hojas)))

    def test_las_filas_pueden_ser_un_generador_y_pasar_de_un_trozo(self):
        leido = _leer(self._escribir([("Hoja", ([n, f"fila {n}"] for n in range(1_203)))]))["Hoja"]
        self.assertEqual(len(leido), 1_203)
        self.assertEqual([valor for valor, _ in leido[-1]], [1_202, "fila 1202"])

    def test_una_celda_vacia_al_final_de_la_fila_se_conserva(self):
        contenido = self._escribir([("Hoja", [["a", "b", "c"], ["1", "", None]])])
        filas = list(load_workbook(BytesIO(contenido), read_only=True)["Hoja"].iter_rows(values_only=True))
        self.assertEqual(filas, [("a", "b", "c"), ("1", None, None)])

    def test_la_descarga_no_sale_marcada_como_zip64(self):
        """Un lector estricto rechaza la hoja ZIP64 que ``zipfile`` escribe sobre una respuesta HTTP."""
        respuesta = HttpResponse()
        escribir_libro(respuesta, [("Hoja", [["a"]])])
        version_para_leer = int.from_bytes(respuesta.content[4:6], "little")
        self.assertEqual(version_para_leer, 20)

    def test_una_hoja_sin_filas_tambien_abre(self):
        self.assertEqual(list(_leer(self._escribir([("Vacía", [])]))), ["Vacía"])

    def test_un_caracter_que_xml_no_admite_no_rompe_el_archivo(self):
        leido = _leer(self._escribir([("Hoja", [["a\uffffb\ud800c"]])]))["Hoja"]
        self.assertEqual(leido[0][0][0], "abc")

    def test_un_tipo_que_excel_no_conoce_falla_y_no_se_escribe_a_medias(self):
        with self.assertRaises(ValueError):
            self._escribir([("Hoja", [[object()]])])
