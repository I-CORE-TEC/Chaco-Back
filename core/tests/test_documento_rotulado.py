"""El rótulo de una persona con DNI o con el código de quien no tiene (Cambio 699)."""

from django.template import Context, Template
from django.test import SimpleTestCase

from core.dni import es_codigo_sin_documento
from core.templatetags.nodo_ui import rotulo_documento


class DocumentoRotuladoTests(SimpleTestCase):
    def test_un_dni_lleva_puntos_y_su_nombre(self):
        self.assertEqual(rotulo_documento("30111222"), "DNI 30.111.222")

    def test_un_codigo_dice_que_no_tiene_documento(self):
        self.assertEqual(rotulo_documento("MF97BA-12"), "Sin documento · MF97BA-12")

    def test_un_dni_mal_guardado_sigue_siendo_un_dni(self):
        self.assertEqual(rotulo_documento("9000141A"), "DNI 9000141A")

    def test_vacio(self):
        for valor in (None, ""):
            self.assertEqual(rotulo_documento(valor), "Sin documento")

    def test_que_es_un_codigo(self):
        for valor, esperado in (("MF97BA-1", True), ("MF97BA", False), ("30111222", False), (None, False)):
            with self.subTest(valor=valor):
                self.assertIs(es_codigo_sin_documento(valor), esperado)

    def test_escapa_el_texto(self):
        html = Template("{% load nodo_ui %}{{ v|rotulo_documento }}").render(Context({"v": "<b>"}))
        self.assertEqual(html, "DNI &lt;b&gt;")
