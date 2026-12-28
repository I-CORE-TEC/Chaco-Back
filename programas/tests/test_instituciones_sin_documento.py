"""Instituciones con personas sin documento: se las busca por su código y se las da de alta desde ahí."""

from urllib.parse import urlencode

from django.test import TestCase
from django.urls import reverse

from legajos.models import Ciudadano
from programas.forms_dispositivos import MENSAJE_DNI_SIN_PERSONA, ReservarPlazaForm
from programas.models import OperacionStock
from programas.services.stock_personas import PersonaResuelta
from programas.tests.test_dispositivos_ingreso import BaseIngreso
from programas.tests.test_stock_web_entregar import BaseWebEntregar

CODIGO = "MF97CH-1"


def _sin_documento(codigo=CODIGO):
    return Ciudadano.objects.create(
        dni=None, codigo_sin_documento=codigo, nombre="Marta", apellido="Fernández", genero="F"
    )


class IngresoPorCodigoTests(BaseIngreso):
    def test_el_codigo_encuentra_a_la_persona_y_sigue_a_la_plaza(self):
        persona = _sin_documento()

        respuesta = self.client.post(self.url_persona, {"dni": " mf97ch-1 "})

        self.assertRedirects(respuesta, self.url_plaza)
        self.assertEqual(self._sesion()["ciudadano_id"], persona.pk)

    def test_un_codigo_que_no_existe_no_abre_el_alta_con_dni(self):
        respuesta = self.client.post(self.url_persona, {"dni": "ZZ99CH-7"})

        self.assertContains(respuesta, "No hay ningún legajo con ese código.")
        self.assertEqual(self._sesion(), {})

    def test_ofrece_el_alta_sin_documento_y_vuelve_con_el_codigo(self):
        url_alta = f"{reverse('legajos:ciudadano_sin_documento')}?{urlencode({'next': self.url_persona})}"

        self.assertContains(self.client.get(self.url_persona), url_alta.replace("&", "&amp;"))

        _sin_documento()
        respuesta = self.client.get(self.url_persona, {"dni": CODIGO})
        self.assertContains(respuesta, f'value="{CODIGO}"')

    def test_sin_ciudadano_crear_no_se_ofrece_el_alta(self):
        operador = self._operador("Solo admite", self.cis, ("dispositivo.ver", "dispositivo.admitir", "ciudadano.ver"))
        self.client.force_login(operador)

        self.assertNotContains(self.client.get(self.url_persona), reverse("legajos:ciudadano_sin_documento"))

    def test_las_sugerencias_del_ingreso_encuentran_por_codigo(self):
        _sin_documento()
        url = reverse("dispositivos:personas_buscar", args=[self.cis.pk])

        con_codigo = self.client.get(url, {"q": "MF97", "codigo": "1"}).json()["resultados"]
        sin_pedirlo = self.client.get(url, {"q": "MF97"}).json()["resultados"]

        self.assertEqual([fila["dni"] for fila in con_codigo], [CODIGO])
        self.assertEqual(sin_pedirlo, [])

    def test_reservar_una_plaza_acepta_el_codigo(self):
        persona = _sin_documento()

        form = ReservarPlazaForm({"dni": "mf97ch-1"})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["ciudadano"], persona)

    def test_reservar_con_un_codigo_que_no_existe_lo_dice(self):
        form = ReservarPlazaForm({"dni": "ZZ99CH-7"})

        self.assertFalse(form.is_valid())
        self.assertNotIn(MENSAJE_DNI_SIN_PERSONA, form.errors["dni"])


class EntregaPorCodigoTests(BaseWebEntregar):
    def test_el_codigo_muestra_a_la_persona_y_su_rotulo(self):
        _sin_documento()
        self._entrar()

        respuesta = self.client.get(self._url(), {"dni": "mf97ch-1"})

        self.assertContains(respuesta, f"Fernández, Marta · Sin documento · {CODIGO}")

    def test_se_le_entrega_y_queda_en_su_legajo(self):
        persona = _sin_documento()
        self._entrar()

        respuesta = self.client.post(self._url(), self._datos({self.colchon: 1}, dni=CODIGO))

        self.assertEqual(respuesta.status_code, 302, respuesta.content.decode()[:2000])
        self.assertEqual(OperacionStock.objects.filter(ciudadano=persona).count(), 1)

    def test_un_codigo_que_no_existe_no_da_de_alta_a_nadie(self):
        self._entrar()
        antes = Ciudadano.objects.count()

        respuesta = self.client.post(
            self._url(), self._datos({self.colchon: 1}, dni="ZZ99CH-7", nombre="A", apellido="B")
        )

        self.assertContains(respuesta, "No hay ningún legajo con ese código.")
        self.assertEqual(Ciudadano.objects.count(), antes)


class VolverDelAltaTests(BaseIngreso):
    DATOS = {
        "nombre": "Marta",
        "apellido": "Fernández",
        "genero": "F",
        "fecha_nacimiento": "1997-03-02",
        "nacio_en": "otro_pais",
        "pais": "Paraguay",
    }

    def _alta(self, volver):
        url = f"{reverse('legajos:ciudadano_sin_documento')}?{urlencode({'next': volver})}"
        return self.client.post(url, self.DATOS)

    def test_el_alta_vuelve_a_la_pantalla_con_el_codigo(self):
        respuesta = self._alta(self.url_persona)

        self.assertRedirects(respuesta, f"{self.url_persona}?dni=MF97EX-1", fetch_redirect_response=False)

    def test_no_vuelve_a_otro_sitio(self):
        respuesta = self._alta("https://malo.example/x")

        self.assertNotIn("malo.example", respuesta.url)


class RotuloDeQuienTieneDniTests(TestCase):
    def test_buscado_por_codigo_se_muestra_con_el_dni(self):
        persona = Ciudadano.objects.create(
            nombre="Ana", apellido="Gómez", dni="30999888", codigo_sin_documento="AG90CH-1"
        )
        resuelta = PersonaResuelta(dni="AG90CH-1", ciudadano=persona, datos_registro=None, datos_manual=None)
        self.assertEqual(resuelta.rotulo, "DNI 30999888")
