"""La app manda personas sin documento: Formulario 1, ingreso a la cama, reservas y Becas."""

from unittest import mock

from rest_framework import status
from rest_framework.test import APIClient

from core.models import Provincia
from legajos.models import Ciudadano
from programas.models import CasoEmergencia, Estadia, Formulario, ReservaPlaza
from programas.tests.base_emergencia_api import _url
from programas.tests.test_api_campo_robustez import _AltaBase
from programas.tests.test_api_emergencia_plazas_ingreso import BaseIngresoApi
from programas.tests.test_emergencia_alojar_base import BaseAlojar, ficha_minima

SIN_DOC = {
    "sin_documento": True,
    "nombre": "Matías",
    "apellido": "Fariña",
    "sexo": "M",
    "fecha_nacimiento": "1997-04-02",
    "provincia_nacimiento": "Chaco",
}
SIN_DOC_FICHA = {"sin_documento": True, "sexo": "F", "fecha_nacimiento": "2010-05-01", "provincia_nacimiento": "Chaco"}


class Formulario1SinDocumentoApiTests(BaseAlojar):
    def setUp(self):
        super().setUp()
        Provincia.objects.get_or_create(nombre="Chaco")
        self.api = APIClient()
        self.api.force_authenticate(self.agente)

    def _enviar(self, **cambios):
        cuerpo = {
            "uuid_cliente": "0b6f6c1e-3c5a-4a39-9d3b-6d8f4f0a1b11",
            "traslado": "BOMBEROS",
            "adultos_m": 1,
            "direccion": "Av. 25 de Mayo 100",
            **SIN_DOC,
            **cambios,
        }
        cuerpo = {clave: valor for clave, valor in cuerpo.items() if valor is not None}
        return self.api.post("/api/emergencia/casos/", cuerpo, format="multipart")

    def test_crea_el_legajo_y_devuelve_el_codigo(self):
        respuesta = self._enviar()
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED, respuesta.data)
        self.assertEqual(respuesta.data["codigo_sin_documento"], "MF97CH-1")
        caso = CasoEmergencia.objects.get(pk=respuesta.data["id"])
        self.assertFalse(caso.grupo.responsable.dni)

    def test_sin_provincia_el_error_va_en_su_campo(self):
        respuesta = self._enviar(provincia_nacimiento=None)
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("provincia_nacimiento", respuesta.data)

    def test_con_dni_no_hay_codigo(self):
        respuesta = self._enviar(sin_documento=None, dni="30111222")
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED, respuesta.data)
        self.assertEqual(respuesta.data["codigo_sin_documento"], "")


class LlegadaSinDocumentoApiTests(BaseAlojar):
    def setUp(self):
        super().setUp()
        Provincia.objects.get_or_create(nombre="Chaco")
        self.api = APIClient()
        self.api.force_authenticate(self.guardia)

    def test_confirmar_a_un_integrante_sin_documento(self):
        caso, derivacion = self._aceptado()
        ficha = ficha_minima("", datos_personales={"dni": "", "nombre": "Ana", "apellido": "Gómez", **SIN_DOC_FICHA})
        respuesta = self.api.post(
            f"/api/emergencia/casos/{caso.pk}/integrantes/2/confirmar/",
            {
                "uuid_cliente": "0b6f6c1e-3c5a-4a39-9d3b-6d8f4f0a1b22",
                "ficha": ficha,
                "plaza_id": self._reservas(derivacion)[0].plaza.pk,
            },
            format="json",
        )
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED, respuesta.data)
        persona = respuesta.data["integrante"]["persona"]
        self.assertEqual(persona["dni"], "")
        self.assertEqual(persona["codigo_sin_documento"], "AG10CH-1")

    def test_el_responsable_con_dni_no_trae_codigo(self):
        caso, _ = self._aceptado()
        respuesta = self.api.get(f"/api/emergencia/casos/{caso.pk}/integrantes/")
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK, respuesta.data)
        self.assertEqual(respuesta.data["integrantes"][0]["responsable"]["codigo_sin_documento"], "")


SIN_DOC_INGRESO = {
    "sin_documento": True,
    "nombre": "Lucía",
    "apellido": "Ferreyra",
    "sexo": "F",
    "fecha_nacimiento": "1990-05-17",
    "provincia_nacimiento": "Chaco",
}


class IngresoSinDocumentoApiTests(BaseIngresoApi):
    def setUp(self):
        super().setUp()
        Provincia.objects.get_or_create(nombre="Chaco")
        self.con_codigo = Ciudadano.objects.create(
            nombre="Juan", apellido="Sosa", codigo_sin_documento="JS80CH-1", dni=None
        )

    def test_ingresa_a_quien_no_tiene_documento(self):
        respuesta = self._ingresar(persona_nueva=SIN_DOC_INGRESO)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        estadia = Estadia.objects.get(pk=respuesta.data["estadia_id"])
        self.assertEqual(estadia.ciudadano.codigo_sin_documento, "LF90CH-1")

    def test_sin_provincia_no_queda_nada(self):
        respuesta = self._ingresar(persona_nueva={**SIN_DOC_INGRESO, "provincia_nacimiento": ""})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("provincia_nacimiento", respuesta.data)
        self.assertFalse(Ciudadano.objects.filter(apellido="Ferreyra").exists())

    def test_sin_dni_ni_la_marca_pide_el_dni(self):
        respuesta = self._ingresar(persona_nueva={"nombre": "Lucía", "apellido": "Ferreyra"})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("dni", respuesta.data)

    def test_paso_1_encuentra_por_el_codigo(self):
        respuesta = self._persona("js80ch-1")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["persona"]["id"], self.con_codigo.pk)
        self.assertEqual(respuesta.data["persona"]["codigo_sin_documento"], "JS80CH-1")

    def test_reserva_por_el_codigo(self):
        respuesta = self._como(self.admin).post(
            _url("plaza-reservar", self.otra_plaza.pk), {"dni": "JS80CH-1"}, format="json"
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(ReservaPlaza.objects.filter(ciudadano=self.con_codigo).exists())


class BecasSinDocumentoApiTests(_AltaBase):
    def setUp(self):
        super().setUp()
        Provincia.objects.get_or_create(nombre="Chaco")

    def _cargar(self, **cambios):
        datos = {
            "sin_documento": True,
            "nombre": "Matías",
            "apellido": "Fariña",
            "sexo": "M",
            "fecha_nacimiento": "1997-04-02",
            "nacimiento": {"provincia": "Chaco", "localidad": "", "pais": ""},
            **cambios,
        }
        return self.client.post(self.url, self._cuerpo(datos_identificacion=datos), format="json")

    def test_nace_el_legajo_con_codigo(self):
        respuesta = self._cargar()
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(respuesta.json()["ciudadano_codigo"], "MF97CH-1")

    def test_si_hay_un_parecido_lo_resuelve_la_revision(self):
        Ciudadano.objects.create(nombre="Mati", apellido="Fariña", fecha_nacimiento="1997-04-02", dni="30111222")
        respuesta = self._cargar()
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        caso = Formulario.objects.get(pk=respuesta.json()["id"])
        self.assertIsNone(caso.ciudadano_id)
        self.assertTrue(caso.datos_identificacion["sin_documento"])
        self.assertEqual(respuesta.json()["ciudadano_codigo"], "")

    def test_el_segundo_caso_de_la_misma_persona_queda_marcado(self):
        primero = self._cargar()
        segundo = self._cargar()
        self.assertEqual(segundo.status_code, 201, segundo.content)
        caso = Formulario.objects.get(pk=segundo.json()["id"])
        self.assertTrue(caso.conflicto_duplicado)
        self.assertEqual(caso.duplicado_de_id, primero.json()["id"])

    def test_sin_provincia_es_400(self):
        respuesta = self._cargar(nacimiento={"provincia": ""})
        self.assertEqual(respuesta.status_code, 400, respuesta.content)
        self.assertIn("provincia", respuesta.json()["datos_identificacion"])

    def test_el_reintento_devuelve_el_mismo_caso(self):
        datos = {
            "sin_documento": True,
            "nombre": "Ana",
            "apellido": "Paz",
            "sexo": "F",
            "fecha_nacimiento": "2000-01-01",
            "nacimiento": {"provincia": "Chaco"},
        }
        cuerpo = self._cuerpo(datos_identificacion=datos)
        primero = self.client.post(self.url, cuerpo, format="json")
        segundo = self.client.post(self.url, cuerpo, format="json")
        self.assertEqual(segundo.status_code, 200, segundo.content)
        self.assertEqual(primero.json()["id"], segundo.json()["id"])


class BecasSinDocumentoBordesTests(BecasSinDocumentoApiTests):
    def test_un_nombre_demasiado_largo_es_400_y_no_guarda(self):
        respuesta = self._cargar(nombre="a" * 130)
        self.assertEqual(respuesta.status_code, 400, respuesta.content)
        self.assertFalse(Formulario.objects.exists())

    def test_el_reintento_completa_un_alta_cortada(self):
        datos = {
            "sin_documento": True,
            "nombre": "Ana",
            "apellido": "Paz",
            "sexo": "F",
            "fecha_nacimiento": "2000-01-01",
            "nacimiento": {"provincia": "Chaco"},
        }
        cuerpo = self._cuerpo(datos_identificacion=datos)
        with mock.patch("programas.api.views.resolver_ciudadano_offline", side_effect=RuntimeError("corte")):
            self.client.raise_request_exception = False
            self.client.post(self.url, cuerpo, format="json")
        respuesta = self.client.post(self.url, cuerpo, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(respuesta.json()["ciudadano_codigo"], "AP00CH-1")

    def test_el_mismo_uuid_con_otra_persona_es_409(self):
        base = {"sin_documento": True, "sexo": "F", "fecha_nacimiento": "2000-01-01"}
        base["nacimiento"] = {"provincia": "Chaco"}
        cuerpo = self._cuerpo(datos_identificacion={**base, "nombre": "Ana", "apellido": "Paz"})
        self.client.post(self.url, cuerpo, format="json")
        cuerpo["datos_identificacion"] = {**base, "nombre": "Eva", "apellido": "Ruiz"}
        respuesta = self.client.post(self.url, cuerpo, format="json")
        self.assertEqual(respuesta.status_code, 409, respuesta.content)

    def test_un_origen_de_escaneo_no_da_la_identidad_por_validada(self):
        respuesta = self._cargar(origen="scan")
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertFalse(Formulario.objects.get(pk=respuesta.json()["id"]).validado_renaper)

    def test_la_marca_de_texto_en_el_dni_se_acepta(self):
        respuesta = self._cargar(dni="Sin documento")
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
