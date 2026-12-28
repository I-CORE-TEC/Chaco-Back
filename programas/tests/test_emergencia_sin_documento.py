"""Emergencia: quien no tiene documento se aloja con su código (reemplaza la D-10 del Cambio 469)."""

from datetime import date

from django.core.exceptions import ValidationError

from core.models import Provincia
from legajos.models import Ciudadano
from programas.forms_emergencia import NuevoCasoMesaForm
from programas.services import emergencia_alojar as servicio
from programas.services.emergencia_alta import crear_caso
from programas.services.emergencia_ficha import ficha_minima_valida, normalizar_ficha
from programas.tests.test_emergencia_alojar_base import BaseAlojar, ficha_minima

SIN_DOC = {"sin_documento": True, "provincia_nacimiento": "Chaco"}


class BaseSinDocumento(BaseAlojar):
    def setUp(self):
        super().setUp()
        Provincia.objects.get_or_create(nombre="Chaco")

    def _datos_sin_documento(self, **cambios):
        datos = {"nombre": "Matías", "apellido": "Fariña", "sexo": "M", "fecha_nacimiento": date(1997, 4, 2)}
        return self._datos(**{**datos, **SIN_DOC, "dni": "", **cambios})

    def _crear(self, **cambios):
        return crear_caso(usuario=self.operador, origen="MESA", datos_formulario1=self._datos_sin_documento(**cambios))


class ResponsableSinDocumentoTests(BaseSinDocumento):
    def test_nace_un_legajo_con_codigo(self):
        caso = self._crear()
        responsable = caso.grupo.responsable
        self.assertEqual(responsable.codigo_sin_documento, "MF97CH-1")
        self.assertFalse(responsable.dni)
        self.assertEqual(responsable.fecha_nacimiento, date(1997, 4, 2))

    def test_falta_la_provincia(self):
        with self.assertRaises(ValidationError) as contexto:
            self._crear(provincia_nacimiento="")
        self.assertIn("provincia_nacimiento", contexto.exception.message_dict)

    def test_un_parecido_frena_hasta_confirmar(self):
        self._crear()
        with self.assertRaises(ValidationError) as contexto:
            self._crear()
        aviso = " ".join(contexto.exception.message_dict["otra_persona"])
        self.assertIn("Puede que ya tenga legajo", aviso)
        self.assertNotIn("MF97CH-1", aviso)  # sin ciudadano.ver no se nombra a nadie
        caso = self._crear(otra_persona=True)
        self.assertEqual(caso.grupo.responsable.codigo_sin_documento, "MF97CH-2")

    def test_con_el_codigo_se_usa_el_mismo_legajo(self):
        existente = Ciudadano.objects.create(
            nombre="Matías", apellido="Fariña", codigo_sin_documento="MF97CH-1", dni=None
        )
        datos = self._datos(dni="mf97ch-1", nombre="", apellido="")
        caso = crear_caso(usuario=self.operador, origen="MESA", datos_formulario1=datos)
        self.assertEqual(caso.grupo.responsable_id, existente.pk)

    def test_un_codigo_que_no_existe(self):
        with self.assertRaises(ValidationError) as contexto:
            crear_caso(usuario=self.operador, origen="MESA", datos_formulario1=self._datos(dni="ZZ99CH-9"))
        self.assertIn("dni", contexto.exception.message_dict)


class IntegranteSinDocumentoTests(BaseSinDocumento):
    def _ficha(self, **cambios):
        datos = {"dni": "", "nombre": "Ana", "apellido": "Gómez", "sexo": "F", **SIN_DOC, **cambios}
        return ficha_minima("", datos_personales=datos)

    def _confirmar_sin_documento(self, caso, derivacion, orden, **cambios):
        return servicio.confirmar_integrante(
            caso=caso,
            orden=orden,
            usuario=self.guardia,
            ficha=self._ficha(**cambios),
            plaza=self._reservas(derivacion)[0].plaza,
        )

    def test_el_minimo_vale_sin_dni(self):
        ficha_minima_valida(self._ficha())

    def test_el_codigo_no_se_rompe_al_normalizar(self):
        ficha = normalizar_ficha({"datos_personales": {"dni": "mf97ch-1"}})
        self.assertEqual(ficha["datos_personales"]["dni"], "MF97CH-1")

    def test_confirma_con_cama_y_queda_el_codigo(self):
        caso, derivacion = self._aceptado()
        integrante = self._confirmar_sin_documento(caso, derivacion, 2)
        self.assertEqual(integrante.ciudadano.codigo_sin_documento, "AG06CH-1")
        self.assertEqual(integrante.ficha["datos_personales"]["dni"], "AG06CH-1")
        self.assertIsNotNone(integrante.estadia)

    def test_la_misma_persona_no_se_confirma_dos_veces(self):
        caso, derivacion = self._aceptado()
        self._confirmar_sin_documento(caso, derivacion, 2)
        with self.assertRaises(ValidationError):
            self._confirmar(caso, 3, "AG06CH-1", datos_personales={"nombre": "Ana", "apellido": "Gómez"})

    def test_la_guardia_busca_a_la_familia_por_codigo(self):
        caso, derivacion = self._aceptado()
        self._confirmar_sin_documento(caso, derivacion, 2)
        resultado = servicio.buscar_por_dni(dispositivo=self.club, dni="ag06ch-1", usuario=self.guardia)
        self.assertEqual(resultado.derivacion.pk, derivacion.pk)


class FormularioSinDocumentoTests(BaseSinDocumento):
    def test_el_formulario_no_exige_dni(self):
        form = NuevoCasoMesaForm(data={"sin_documento": "on"})
        self.assertNotIn("dni", form.errors)

    def test_sin_marcarlo_el_dni_es_obligatorio(self):
        self.assertIn("dni", NuevoCasoMesaForm(data={}).errors)

    def test_acepta_el_codigo(self):
        self.assertNotIn("dni", NuevoCasoMesaForm(data={"dni": "mf97ch-1"}).errors)


class CorreccionesDeLaRevisionTests(BaseSinDocumento):
    def test_provincia_y_pais_a_la_vez_no_crean_nada(self):
        with self.assertRaises(ValidationError) as contexto:
            self._crear(pais_nacimiento="Paraguay")
        self.assertIn("pais_nacimiento", contexto.exception.message_dict)

    def test_dni_y_la_marca_a_la_vez_no_crean_un_segundo_legajo(self):
        self.assertIn("dni", NuevoCasoMesaForm(data={"dni": "30111999", "sin_documento": "on"}).errors)
        with self.assertRaises(ValidationError) as contexto:
            self._crear(dni="30111999")
        self.assertIn("dni", contexto.exception.message_dict)

    def test_en_la_ficha_tambien(self):
        with self.assertRaises(ValidationError) as contexto:
            ficha_minima_valida(ficha_minima("30111999", datos_personales=SIN_DOC))
        self.assertIn("dni", contexto.exception.message_dict)

    def test_quien_tiene_dni_y_codigo_no_se_repite_en_la_familia(self):
        Ciudadano.objects.create(
            nombre="Juan", apellido="Pérez", dni="30999888", codigo_sin_documento="JP06CH-1", genero="M"
        )
        caso, _derivacion = self._aceptado()
        self._confirmar(caso, 2, "30999888")
        with self.assertRaisesMessage(ValidationError, "Ya confirmaste"):
            self._confirmar(caso, 3, "JP06CH-1")

    def test_buscar_persona_acepta_el_codigo(self):
        Ciudadano.objects.create(nombre="Ana", apellido="Gómez", codigo_sin_documento="AG06CH-1", dni=None, genero="F")
        self.client.force_login(self.operador)
        respuesta = self.client.post("/emergencia/casos/consultar-persona/", {"dni": "ag06ch-1"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["data"], {"nombre": "Ana", "apellido": "Gómez", "sexo": "F"})
