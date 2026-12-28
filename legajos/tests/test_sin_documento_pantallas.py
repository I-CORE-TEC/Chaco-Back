"""El listado, la ficha, la exportación y los buscadores con una persona sin DNI (Cambio 699)."""

from datetime import date
from io import StringIO

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from core.templatetags.nodo_ui import rotulo_documento
from legajos.models import Ciudadano
from legajos.selectors.ciudadanos import buscar_ciudadanos_rapido
from legajos.services.sin_documento import crear_sin_documento


class PantallasSinDocumentoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.persona = crear_sin_documento(
            {
                "nombre": "Ana",
                "apellido": "Paz",
                "genero": "F",
                "fecha_nacimiento": date(1980, 1, 1),
                "pais": "Paraguay",
            }
        )
        cls.con_dni = Ciudadano.objects.create(nombre="Eva", apellido="Paz", dni="30111222")
        cls.admin = User.objects.create_superuser("admin-sin-doc", "a@example.com", "x")

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def test_el_codigo_que_genera_el_alta_se_rotula_como_codigo(self):
        self.assertEqual(rotulo_documento(self.persona.documento), "Sin documento · AP80EX-1")

    def test_el_listado_muestra_el_codigo_y_no_consulta_por_fila(self):
        respuesta = self.client.get(reverse("legajos:ciudadanos"), {"search": "Paz"})
        self.assertContains(respuesta, "Sin documento · AP80EX-1")
        self.assertContains(respuesta, "DNI 30.111.222")
        self.assertNotContains(respuesta, "None")

    def test_la_ficha_rotula_el_codigo(self):
        respuesta = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.persona.pk]))
        self.assertContains(respuesta, "Sin documento · AP80EX-1")
        self.assertNotContains(respuesta, "DNI None")

    def test_editar_no_avisa_un_dni_invalido(self):
        respuesta = self.client.get(reverse("legajos:ciudadano_editar", args=[self.persona.pk]))
        self.assertNotContains(respuesta, "no cumple la regla")

    def test_la_exportacion_lleva_el_codigo(self):
        texto = self.client.get(reverse("legajos:ciudadanos_exportar_csv")).content.decode()
        self.assertIn("AP80EX-1,Paz,Ana", texto)

    def test_los_buscadores_devuelven_el_codigo(self):
        self.assertEqual({fila["dni"] for fila in buscar_ciudadanos_rapido("Paz")}, {"AP80EX-1", "30111222"})
        cuerpo = self.client.get(reverse("dashboard:api_buscar_ciudadanos"), {"q": "Paz"}).json()
        self.assertEqual(
            {fila["documento"] for fila in cuerpo["results"]}, {"Sin documento · AP80EX-1", "DNI 30111222"}
        )

    def test_no_es_un_dni_a_corregir(self):
        salida = StringIO()
        call_command("listar_dni_no_normalizados", stdout=salida)
        self.assertNotIn("Paz, Ana", salida.getvalue())
