"""«Nuevo caso»: quiénes viven en la casa del responsable, para tildar quiénes se evacúan (Cambio 714)."""

from django.urls import reverse
from django.utils import timezone

from legajos.models import Ciudadano, Vivienda
from programas.tests.test_emergencia_base import OPERAR
from programas.tests.test_emergencia_mesa import URL_NUEVO, BaseMesa


def _nacido_hace(anios):
    return timezone.localdate().replace(month=1, day=1, year=timezone.localdate().year - anios)


class ConvivientesDelResponsableTests(BaseMesa):
    def setUp(self):
        super().setUp()
        casa = Vivienda.objects.create(domicilio="Alberdi 850")
        self._persona("30111222", "Rosa", casa, 49, "F")
        self._persona("40111222", "Julián", casa, 12, "M")
        self._persona("5111222", "Elsa", casa, 70, "F")
        Ciudadano.objects.create(dni="50111222", nombre="Sin", apellido="Fecha", vivienda=casa)
        self._persona("20999888", "Vecino", Vivienda.objects.create(domicilio="Otra 1"), 30, "M")
        self.url = reverse("emergencia:convivientes")
        self.con_legajo = self._persona_de_mesa("mesa-ve", [OPERAR, "ciudadano.ver"], "Mesa", "Ve")
        self.sin_legajo = self._persona_de_mesa("mesa-no", [OPERAR], "Mesa", "No")

    def _persona(self, dni, nombre, casa, anios, genero):
        Ciudadano.objects.create(
            dni=dni, nombre=nombre, apellido="Gómez", vivienda=casa, fecha_nacimiento=_nacido_hace(anios), genero=genero
        )

    def test_devuelve_a_los_demas_de_la_casa_con_su_tramo(self):
        self.client.force_login(self.con_legajo)
        personas = self.client.get(self.url, {"dni": "30.111.222"}).json()["personas"]
        self.assertEqual(
            {p["nombre"]: p["casillero"] for p in personas},
            {"Julián Gómez": "menores_m", "Elsa Gómez": "mayores_f", "Sin Fecha": ""},
        )

    def test_sin_dni_conocido_o_sin_casa_no_hay_nadie(self):
        self.client.force_login(self.con_legajo)
        Ciudadano.objects.create(dni="60111222", nombre="Sola", apellido="Persona")
        for dni in ("", "99999999", "60111222"):
            self.assertEqual(self.client.get(self.url, {"dni": dni}).json()["personas"], [])

    def test_exige_ver_ciudadanos(self):
        self.client.force_login(self.sin_legajo)
        self.assertEqual(self.client.get(self.url, {"dni": "30111222"}).status_code, 403)
        self.assertNotIn(self.url, self.client.get(URL_NUEVO).content.decode())

    def test_nuevo_caso_ofrece_el_bloque_a_quien_ve_ciudadanos(self):
        self.client.force_login(self.con_legajo)
        self.assertIn(f'data-convivientes-url="{self.url}"', self.client.get(URL_NUEVO).content.decode())

    def test_un_rechazo_devuelve_lo_que_ya_se_sumo(self):
        self.client.force_login(self.con_legajo)
        respuesta = self.client.post(URL_NUEVO, self._formulario1(direccion="", convivientes_sumados="30111222|011"))
        self.assertContains(respuesta, 'value="30111222|011"', status_code=400)
