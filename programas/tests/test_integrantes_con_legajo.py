"""Cada fila de la tabla es una persona con legajo (Cambio 703).

Los legajos y sus vínculos nacen cuando se valida a la persona titular, nunca al enviar el link.
"""

from datetime import date
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase
from django.urls import reverse

from core.models import Provincia
from legajos.models import Ciudadano, VinculoFamiliar
from portal.tests.test_inscripcion_envio import _BasePaso2Test
from programas.forms import ItemGrupoForm
from programas.models import Formulario, TracaFormulario
from programas.services.cupo import _escribir_estado
from programas.services.integrantes import crear_integrantes
from programas.services.validacion_manual import validar_identidad_a_mano

MAPA = {
    "nombre": "cp-nom",
    "apellido": "cp-ape",
    "genero": "cp-sex",
    "documento": "cp-doc",
    "fecha_nacimiento": "cp-fec",
    "provincia": "cp-pro",
    "parentesco": "cp-par",
}


def foto(mapa=MAPA):
    campos = [
        {"tipo_item": "campo", "clave": clave, "tipo": "STRING", "texto": nombre} for nombre, clave in MAPA.items()
    ]
    repetible = {"etiqueta_fila": "Integrante", "texto_boton": "Agregar", "maximo": 50}
    if mapa:
        repetible["legajos"] = mapa
    return {"items": [{"tipo": "grupo", "clave": "g-int", "titulo": "Integrantes", "repetible": repetible,
                       "items": campos}]}  # fmt: skip


def fila(nombre="Lucía", apellido="Ferreyra", genero="Femenino", documento="", fecha="2015-03-02",
         provincia="Chaco", parentesco="Hija"):  # fmt: skip
    valores = (nombre, apellido, genero, documento, fecha, provincia, parentesco)
    return {"_fila": f"f-{nombre}-{documento}", **{c: v for c, v in zip(MAPA.values(), valores, strict=True) if v}}


class _Base(_BasePaso2Test):
    def setUp(self):
        super().setUp()
        Provincia.objects.create(nombre="Chaco")
        self.titular = Ciudadano.objects.create(
            nombre="Mario", apellido="Ferreyra", genero="M", dni="30123456", fecha_nacimiento=date(1990, 1, 1)
        )
        self.usuario = get_user_model().objects.create_superuser("revisor", password="x")

    def caso(self, *filas, mapa=MAPA, **campos):
        return Formulario.objects.create(
            relevamiento=self.relevamiento,
            definicion=foto(mapa),
            respuestas={"g-int": list(filas)},
            **({"ciudadano": self.titular, "validado_renaper": True} | campos),
        )


class CrearIntegrantesTests(_Base):
    def test_con_dni_crea_el_legajo_y_el_vinculo(self):
        resultado = crear_integrantes(self.caso(fila(documento="50.111.222")), self.usuario)

        legajo = Ciudadano.objects.get(dni="50111222")
        self.assertEqual((legajo.nombre, legajo.genero, legajo.fecha_nacimiento), ("Lucía", "F", date(2015, 3, 2)))
        vinculo = VinculoFamiliar.objects.get()
        self.assertEqual((vinculo.ciudadano_principal, vinculo.ciudadano_vinculado), (self.titular, legajo))
        self.assertEqual((vinculo.tipo_vinculo, vinculo.convive), ("HIJO", True))
        self.assertEqual((resultado.vinculados, resultado.problemas), (1, []))
        self.assertTrue(TracaFormulario.objects.filter(campo="Legajo · Integrante 1").exists())

    def test_sin_dni_crea_el_legajo_con_codigo(self):
        crear_integrantes(self.caso(fila()), self.usuario)

        legajo = VinculoFamiliar.objects.get().ciudadano_vinculado
        self.assertEqual(legajo.codigo_sin_documento, "LF15CH-1")
        self.assertIsNone(legajo.dni)

    def test_repetirlo_no_duplica(self):
        caso = self.caso(fila(), fila(nombre="Juan", genero="M", documento="50111222", parentesco="Hijo"))

        crear_integrantes(caso, self.usuario)
        segundo = crear_integrantes(caso, self.usuario)

        self.assertEqual((Ciudadano.objects.count(), VinculoFamiliar.objects.count()), (3, 2))
        self.assertEqual((segundo.vinculados, segundo.problemas), (0, []))

    def test_un_legajo_que_ya_existe_se_vincula_sin_tocarlo(self):
        previo = Ciudadano.objects.create(nombre="Lucía B.", apellido="Ferreyra", dni="50111222")

        crear_integrantes(self.caso(fila(documento="50111222")), self.usuario)

        previo.refresh_from_db()
        self.assertEqual((previo.nombre, previo.genero), ("Lucía B.", ""))
        self.assertEqual(VinculoFamiliar.objects.get().ciudadano_vinculado, previo)

    def test_un_dni_de_otra_persona_no_se_vincula(self):
        Ciudadano.objects.create(nombre="Ana", apellido="Gómez", dni="50111222")

        resultado = crear_integrantes(self.caso(fila(documento="50111222")), self.usuario)

        self.assertFalse(VinculoFamiliar.objects.exists())
        self.assertIn("otro apellido", resultado.problemas[0])

    def test_sin_dni_con_un_legajo_parecido_no_se_crea_otro(self):
        Ciudadano.objects.create(nombre="Lucia", apellido="Ferreyra", dni="50111222", fecha_nacimiento=date(2015, 3, 2))

        resultado = crear_integrantes(self.caso(fila()), self.usuario)

        self.assertEqual(Ciudadano.objects.count(), 2)
        self.assertIn("parecido", resultado.problemas[0])

    def test_lo_que_falta_se_informa_y_las_demas_filas_siguen(self):
        caso = self.caso(
            fila(genero=""),
            fila(nombre="Sin", provincia=""),
            fila(nombre="Mal", documento="12"),
            fila(nombre="Juan", genero="M", documento="50111222"),
        )

        resultado = crear_integrantes(caso, self.usuario)

        self.assertEqual(resultado.vinculados, 1)
        self.assertEqual([p.split(":")[0] for p in resultado.problemas],
                         ["Integrante 1", "Integrante 2", "Integrante 3"])  # fmt: skip

    def test_un_documento_con_letras_no_se_convierte_en_otro(self):
        resultado = crear_integrantes(self.caso(fila(documento="AB1234567")), self.usuario)

        self.assertEqual(Ciudadano.objects.count(), 1)
        self.assertIn("documento", resultado.problemas[0])

    def test_un_homonimo_con_otro_dni_es_otra_persona(self):
        caso = self.caso(fila(nombre="Mario", genero="M", documento="50111222", fecha="", parentesco="Hijo"))

        resultado = crear_integrantes(caso, self.usuario)

        self.assertEqual((resultado.vinculados, resultado.problemas), (1, []))

    def test_una_fecha_futura_no_crea_el_legajo(self):
        resultado = crear_integrantes(self.caso(fila(documento="50111222", fecha="2099-01-01")), self.usuario)

        self.assertEqual(Ciudadano.objects.count(), 1)
        self.assertIn("futura", resultado.problemas[0])

    def test_si_el_documento_no_se_pregunto_no_se_toma_como_sin_documento(self):
        caso = self.caso(fila())
        grupo = caso.definicion["items"][0]
        grupo["items"] = [c for c in grupo["items"] if c["clave"] != "cp-doc"]
        caso.save(update_fields=["definicion"])

        resultado = crear_integrantes(caso, self.usuario)

        self.assertEqual(Ciudadano.objects.count(), 1)
        self.assertIn("no se preguntó", resultado.problemas[0])

    def test_la_persona_titular_en_la_tabla_no_se_vincula_consigo_misma(self):
        resultado = crear_integrantes(self.caso(fila(nombre="Mario", genero="M", documento="30123456")), self.usuario)

        self.assertFalse(VinculoFamiliar.objects.exists())
        self.assertEqual(resultado.problemas, [])

    def test_sin_la_marca_en_la_tabla_no_crea_nada(self):
        crear_integrantes(self.caso(fila(), mapa=None), self.usuario)

        self.assertEqual(Ciudadano.objects.count(), 1)

    def test_sin_validar_a_la_persona_titular_no_crea_nada(self):
        crear_integrantes(self.caso(fila(), validado_renaper=False), self.usuario)

        self.assertEqual(Ciudadano.objects.count(), 1)


class DisparadoresTests(_Base):
    def setUp(self):
        super().setUp()
        call_command("seed_becas", stdout=StringIO())

    def test_validar_a_mano_crea_los_integrantes(self):
        caso = self.caso(fila(), validado_renaper=False)

        validar_identidad_a_mano(caso, self.usuario, "Se presentó en la oficina")

        self.assertEqual(VinculoFamiliar.objects.count(), 1)

    def test_el_boton_crea_los_de_un_caso_ya_validado(self):
        caso = self.caso(fila())
        self.client.force_login(self.usuario)
        url = reverse("becas:formulario_crear_integrantes", args=[caso.pk])

        self.assertContains(self.client.get(reverse("becas:formulario_detalle", args=[caso.pk])), url)
        self.client.post(url)

        self.assertEqual(VinculoFamiliar.objects.count(), 1)

    def test_al_aprobar_queda_quien_aprobo_y_lo_que_no_se_pudo_pasar(self):
        caso = self.caso(fila(), fila(nombre="Sin", provincia=""), estado=Formulario.Estado.ENVIADO)
        caso.created_by = None
        caso.save(update_fields=["created_by"])

        with mock.patch("programas.services.cupo.carga_anonima_sin_aprobar", return_value=True):
            _escribir_estado(caso, Formulario.Estado.APROBADO, Formulario.Estado.ENVIADO, self.usuario)

        trazas = TracaFormulario.objects.filter(campo__startswith="Legajo · ").order_by("campo")
        self.assertEqual([t.editado_por for t in trazas], [self.usuario, self.usuario])
        self.assertIn("provincia", trazas[1].valor_nuevo)

    def test_sin_la_marca_no_hay_boton(self):
        caso = self.caso(fila(), mapa=None)
        self.client.force_login(self.usuario)

        self.assertNotContains(
            self.client.get(reverse("becas:formulario_detalle", args=[caso.pk])),
            reverse("becas:formulario_crear_integrantes", args=[caso.pk]),
        )


class ConfiguracionTests(SimpleTestCase):
    def datos(self, **cambios):
        base = {"etiqueta": "Integrantes", "canal": "ambos", "repetible": "on", "con_legajo": "on"}
        return base | {f"legajo_{dato}": clave for dato, clave in MAPA.items()} | cambios

    def test_la_marca_guarda_que_pregunta_es_cada_dato(self):
        form = ItemGrupoForm(self.datos())

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["repeticion"]["legajos"], MAPA)

    def test_los_cuatro_datos_basicos_son_obligatorios(self):
        form = ItemGrupoForm(self.datos(legajo_nombre="", legajo_apellido="", legajo_genero="", legajo_documento=""))

        self.assertFalse(form.is_valid())
        self.assertEqual(set(form.errors), {"legajo_nombre", "legajo_apellido", "legajo_genero", "legajo_documento"})

    def test_una_pregunta_no_sirve_para_dos_datos(self):
        form = ItemGrupoForm(self.datos(legajo_apellido="cp-nom"))

        self.assertFalse(form.is_valid())
        self.assertIn("legajo_apellido", form.errors)
