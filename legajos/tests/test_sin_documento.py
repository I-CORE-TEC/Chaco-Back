"""Personas sin documento: el legajo sin DNI y su código (Cambio 699)."""

from datetime import date
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.exceptions import IrreversibleError
from django.test import SimpleTestCase, TestCase

from core.models import Localidad, Municipio, Provincia
from core.provincias import SIGLA_EXTERIOR, SIGLAS, sigla_de_provincia
from legajos.models import Ciudadano
from legajos.services import sin_documento
from legajos.services.sin_documento import base_del_codigo, crear_sin_documento


class SiglasTests(SimpleTestCase):
    def test_hay_una_por_provincia_y_no_se_repiten(self):
        self.assertEqual(len(SIGLAS), 24)
        self.assertEqual(len(set(SIGLAS.values()) | {SIGLA_EXTERIOR}), 25)

    def test_no_dependen_de_tildes_ni_mayusculas(self):
        self.assertEqual(sigla_de_provincia("CÓRDOBA"), "CO")
        self.assertEqual(sigla_de_provincia(" cordoba "), "CO")

    def test_chaco_y_chubut_son_distintas(self):
        self.assertEqual((sigla_de_provincia("Chaco"), sigla_de_provincia("Chubut")), ("CH", "CU"))

    def test_una_provincia_desconocida_no_inventa_sigla(self):
        self.assertIsNone(sigla_de_provincia("Chaco PERF"))


class BaseDelCodigoTests(SimpleTestCase):
    def test_iniciales_anio_y_sigla(self):
        self.assertEqual(base_del_codigo("Matías", "Fariña", date(1997, 5, 3), "BA"), "MF97BA")

    def test_saca_tildes_y_la_enie(self):
        self.assertEqual(base_del_codigo("Ángel", "Ñáñez", date(2005, 1, 1), "CH"), "AN05CH")

    def test_usa_la_primera_letra_y_no_el_primer_caracter(self):
        self.assertEqual(base_del_codigo("  (Juan)", "'Osorio", date(1980, 1, 1), "SF"), "JO80SF")


class CiudadanoSinDniTests(TestCase):
    def test_dos_legajos_sin_dni_conviven(self):
        for nombre in ("Ana", "Luz"):
            Ciudadano.objects.create(dni=None, nombre=nombre, apellido="Paz")
        self.assertEqual(Ciudadano.objects.filter(dni__isnull=True).count(), 2)

    def test_el_dni_vacio_se_guarda_como_null(self):
        for nombre in ("Ana", "Luz"):
            Ciudadano.objects.create(dni="", nombre=nombre, apellido="Paz")
        self.assertEqual(Ciudadano.objects.filter(dni__isnull=True).count(), 2)

    def test_vaciar_el_dni_con_update_fields_no_agrega_columnas(self):
        persona = Ciudadano.objects.create(dni="30111222", nombre="Ana", apellido="Paz")
        persona.dni = ""
        persona.save(update_fields=["dni"])
        persona.refresh_from_db()
        self.assertIsNone(persona.dni)

    def test_el_codigo_no_se_repite(self):
        Ciudadano.objects.create(nombre="Ana", apellido="Paz", codigo_sin_documento="AP80CH-1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ciudadano.objects.create(nombre="Alba", apellido="Paz", codigo_sin_documento="AP80CH-1")

    def test_el_documento_que_se_muestra(self):
        con_dni = Ciudadano(dni="30111222", codigo_sin_documento="AP80CH-1", nombre="Ana", apellido="Paz")
        sin_dni = Ciudadano(codigo_sin_documento="AP80CH-1", nombre="Ana", apellido="Paz")
        self.assertEqual((con_dni.documento, con_dni.documento_rotulado), ("30111222", "DNI 30111222"))
        self.assertEqual((sin_dni.documento, sin_dni.documento_rotulado), ("AP80CH-1", "Sin documento · AP80CH-1"))
        self.assertEqual(Ciudadano().documento_rotulado, "Sin documento")
        self.assertEqual(str(sin_dni), "Paz, Ana (AP80CH-1)")
        self.assertEqual(sin_dni.dni_o_vacio, "")


class CrearSinDocumentoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.provincia = Provincia.objects.create(nombre="Buenos Aires")
        municipio = Municipio.objects.create(nombre="La Plata", provincia=cls.provincia)
        cls.localidad = Localidad.objects.create(nombre="La Plata", municipio=municipio)
        cls.otra = Provincia.objects.create(nombre="Chaco")

    def datos(self, **cambios):
        return {
            "nombre": "Matías",
            "apellido": "Fariña",
            "genero": "M",
            "fecha_nacimiento": date(1997, 5, 3),
            "provincia": self.provincia,
            "localidad": self.localidad,
            **cambios,
        }

    def errores(self, **cambios):
        with self.assertRaises(ValidationError) as contexto:
            crear_sin_documento(self.datos(**cambios))
        self.assertFalse(Ciudadano.objects.exists())
        return set(contexto.exception.message_dict)

    def test_crea_el_legajo_con_su_codigo(self):
        persona = crear_sin_documento(self.datos())
        persona.refresh_from_db()
        self.assertEqual(persona.codigo_sin_documento, "MF97BA-1")
        self.assertIsNone(persona.dni)
        self.assertEqual(persona.dni_fisico, Ciudadano.DniFisico.NO_TIENE)
        self.assertEqual((persona.provincia_nacimiento, persona.localidad_nacimiento), (self.provincia, self.localidad))
        self.assertIsNone(persona.provincia_id)  # el domicilio no es el lugar de nacimiento

    def test_numera_sin_repetir_y_ordena_como_numero(self):
        for numero in (2, 10):
            Ciudadano.objects.create(nombre="M", apellido="F", codigo_sin_documento=f"MF97BA-{numero}")
        self.assertEqual(crear_sin_documento(self.datos()).codigo_sin_documento, "MF97BA-11")

    def test_si_otro_gano_el_numero_toma_el_siguiente(self):
        Ciudadano.objects.create(nombre="M", apellido="F", codigo_sin_documento="MF97BA-1")
        with mock.patch.object(sin_documento, "_ultimo_numero", return_value=0):
            self.assertEqual(crear_sin_documento(self.datos()).codigo_sin_documento, "MF97BA-2")

    def test_nacido_en_otro_pais(self):
        persona = crear_sin_documento(self.datos(provincia=None, localidad=None, pais="Paraguay"))
        self.assertEqual((persona.codigo_sin_documento, persona.pais_nacimiento), ("MF97EX-1", "Paraguay"))

    def test_todos_los_datos_son_obligatorios_menos_la_localidad(self):
        self.assertEqual(
            self.errores(nombre=" ", apellido="", genero="", fecha_nacimiento=None, provincia=None, localidad=None),
            {"nombre", "apellido", "genero", "fecha_nacimiento", "provincia"},
        )

    def test_un_nombre_sin_letras_no_sirve(self):
        self.assertEqual(self.errores(nombre="123"), {"nombre"})

    def test_la_fecha_no_puede_ser_futura(self):
        self.assertEqual(self.errores(fecha_nacimiento=date(2999, 1, 1)), {"fecha_nacimiento"})

    def test_la_localidad_es_de_la_provincia(self):
        self.assertEqual(self.errores(provincia=self.otra), {"localidad"})

    def test_provincia_y_pais_no_van_juntos(self):
        self.assertEqual(self.errores(pais="Paraguay"), {"pais"})

    def test_un_nombre_demasiado_largo_se_rechaza_con_su_campo(self):
        self.assertEqual(self.errores(nombre="M" * 121), {"nombre"})

    def test_un_pais_demasiado_largo_se_rechaza_con_su_campo(self):
        self.assertEqual(self.errores(provincia=None, localidad=None, pais="P" * 81), {"pais"})


class BarreraDeReversaTests(TestCase):
    """Volver atrás con personas sin DNI borraría sus códigos: tiene que frenar antes del DDL."""

    def setUp(self):
        self.operaciones = import_module("legajos.migrations.0014_legajo_sin_documento").Migration.operations

    def volver(self):
        # La última operación es la primera que corre al desaplicar.
        self.operaciones[-1].reverse_code(apps, mock.Mock(connection=connection))

    def test_sin_personas_sin_dni_se_puede_volver(self):
        Ciudadano.objects.create(nombre="Ana", apellido="Paz", dni="30111222")
        self.volver()

    def test_con_una_persona_sin_dni_se_frena(self):
        Ciudadano.objects.create(nombre="M", apellido="F", codigo_sin_documento="MF97BA-1")
        with self.assertRaises(IrreversibleError):
            self.volver()
