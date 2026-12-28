"""Inscribirse por el link sin tener documento (Cambio 702).

El link no tiene sesión: el legajo con su código nace recién cuando alguien valida la
identidad (B-SEG-04), y nada de lo que se muestra dice si la persona ya tenía uno.
"""

from datetime import date
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase
from django.urls import reverse

from core.models import Localidad, Municipio, Provincia
from legajos.models import Ciudadano
from portal.services import inscripcion as servicio
from portal.tests.test_inscripcion_envio import _BasePaso2Test
from programas.forms import FormularioRevisionForm
from programas.models import Formulario, TracaFormulario
from programas.services.cupo import motivo_bloqueo_aprobacion
from programas.services.firma import normalizar_firmante, texto_del_firmante
from programas.services.padron import cargar_padron
from programas.services.resolucion_caso import resolver_duplicado
from programas.services.respuestas import sincronizar_desde_legacy
from programas.services.titular_sin_documento import marcar_si_se_repite
from programas.services.validacion_manual import validar_identidad_a_mano

PERSONA = {
    "sin_documento": "1",
    "nombre": "Mario",
    "apellido": "Ferreyra",
    "genero": "M",
    "fecha_nacimiento": "1997-05-10",
    "nacio_en": "argentina",
    "provincia": "Chaco",
    "localidad": "Resistencia",
    "captcha": "7",
}


class _Base(_BasePaso2Test):
    def setUp(self):
        super().setUp()
        self.provincia = Provincia.objects.create(nombre="Chaco")
        municipio = Municipio.objects.create(nombre="San Fernando", provincia=self.provincia)
        self.localidad = Localidad.objects.create(nombre="Resistencia", municipio=municipio)
        self.paso1 = reverse("portal:inscripcion_paso1", args=[self.relevamiento.token_publico])
        self.paso2 = reverse("portal:inscripcion_paso2", args=[self.relevamiento.token_publico])

    def _identificarse(self, **cambios):
        sesion = self.client.session
        sesion[servicio.SESSION_KEY_CAPTCHA] = 7
        sesion[servicio.SESSION_KEY_CAPTCHA_PREGUNTA] = "¿Cuánto es 3 + 4?"
        sesion.save()
        return self.client.post(self.paso1, PERSONA | cambios)

    def _inscribir(self, **cambios):
        self.assertRedirects(self._identificarse(**cambios), self.paso2)
        respuesta = self.client.post(self.paso2, self._data() | self._files())
        self.assertEqual(
            respuesta.status_code, 302, getattr(respuesta, "context", None) and respuesta.context["form"].errors
        )
        return Formulario.objects.latest("pk")


class PasoUnoTests(_Base):
    def test_el_paso_uno_ofrece_la_opcion(self):
        self.assertContains(self.client.get(self.paso1), "?sin_documento=1")

    def test_la_opcion_pide_los_datos_del_codigo_y_no_el_dni(self):
        respuesta = self.client.get(self.paso1, {"sin_documento": "1"})

        self.assertContains(respuesta, 'name="provincia"')
        self.assertContains(respuesta, 'id="catalogos-geo"')
        self.assertNotContains(respuesta, 'name="dni"')

    def test_con_padron_no_se_ofrece_ni_se_acepta(self):
        cargar_padron(self.convocatoria, None, [("30123456", "F")])

        self.assertNotContains(self.client.get(self.paso1), "sin_documento=1")
        self.assertContains(self._identificarse(), "solo para personas con DNI")
        self.assertNotIn(servicio.clave_sesion(self.relevamiento), self.client.session)

    def test_sin_captcha_no_avanza(self):
        self.assertContains(self._identificarse(captcha="1"), "La verificación no es correcta")

    def test_lo_que_falta_se_marca_en_su_campo(self):
        respuesta = self._identificarse(provincia="", localidad="")

        self.assertIn("provincia", respuesta.context["form"].errors)

    def test_no_dice_si_la_persona_ya_tiene_legajo(self):
        Ciudadano.objects.create(
            nombre="Mario", apellido="Ferreyra", fecha_nacimiento=date(1997, 5, 10), dni="30123456"
        )

        self.assertRedirects(self._identificarse(), self.paso2)

    def test_el_paso_dos_muestra_sus_datos_sin_pedirlos_de_nuevo(self):
        self._identificarse()
        respuesta = self.client.get(self.paso2)

        self.assertContains(respuesta, "Mario Ferreyra")
        self.assertContains(respuesta, "Sin documento")
        self.assertNotIn(self.k_nombre, respuesta.context["form"].fields)
        self.assertNotIn(self.k_nacimiento, respuesta.context["form"].fields)


class EnvioTests(_Base):
    def test_el_caso_guarda_lo_declarado_y_no_crea_el_legajo(self):
        caso = self._inscribir()

        self.assertIsNone(caso.ciudadano)
        self.assertEqual(caso.dni_titular, "")
        self.assertFalse(caso.validado_renaper)
        self.assertFalse(Ciudadano.objects.exists())
        datos = caso.datos_identificacion
        self.assertTrue(datos["sin_documento"])
        self.assertEqual((datos["nombre"], datos["apellido"], datos["sexo"]), ("Mario", "Ferreyra", "M"))
        self.assertEqual(datos["nacimiento"], {"provincia": "Chaco", "localidad": "Resistencia", "pais": ""})
        self.assertEqual(caso.respuestas[self.k_nombre], "Mario")

    def test_la_misma_persona_dos_veces_queda_marcada_para_revisar(self):
        primero = self._inscribir()
        segundo = self._inscribir(nombre="MARIO", apellido="Ferreyrá")
        otra = self._inscribir(nombre="Lucía", genero="F")

        self.assertTrue(segundo.conflicto_duplicado)
        self.assertEqual(segundo.duplicado_de, primero)
        self.assertFalse(otra.conflicto_duplicado)

    def test_el_repetido_se_busca_sin_el_lock_de_la_convocatoria(self):
        """Dentro del insert haría esperar a los demás envíos de la convocatoria (Cambio 91)."""
        with mock.patch("programas.services.inscripcion_publica.marcar_si_se_repite") as marcar:
            niveles = []
            marcar.side_effect = lambda caso: niveles.append(len(connection.savepoint_ids))
            fuera = len(connection.savepoint_ids)
            self._inscribir()

        self.assertEqual(niveles, [fuera])

    def test_un_reintento_no_vuelve_a_marcar_un_conflicto_resuelto(self):
        self._inscribir()
        segundo = self._inscribir()
        Formulario.objects.filter(pk=segundo.pk).update(
            conflicto_resuelto=True, duplicado_de=None, conflicto_duplicado=False
        )
        segundo.refresh_from_db()

        marcar_si_se_repite(segundo)

        self.assertFalse(segundo.conflicto_duplicado)


class RevisionTests(_Base):
    def setUp(self):
        super().setUp()
        self.caso = self._inscribir()
        call_command("seed_becas", stdout=StringIO())
        admin = get_user_model().objects.create_superuser("revisor", password="x")
        self.client.force_login(admin)
        self.detalle = reverse("becas:formulario_detalle", args=[self.caso.pk])

    def _validar(self, **datos):
        respuesta = self.client.post(
            reverse("becas:formulario_forzar_identidad", args=[self.caso.pk]),
            {"motivo": "Se presentó en la oficina"} | datos,
            follow=True,
        )
        self.caso.refresh_from_db()
        return respuesta

    def test_el_detalle_dice_que_no_tiene_documento_y_solo_ofrece_validar_a_mano(self):
        respuesta = self.client.get(self.detalle)

        self.assertContains(respuesta, "Sin documento")
        self.assertContains(respuesta, 'id="btn-forzar-identidad"')
        self.assertNotContains(respuesta, reverse("becas:formulario_revalidar_renaper", args=[self.caso.pk]))

    def test_validar_a_mano_crea_el_legajo_con_su_codigo(self):
        self._validar()

        legajo = self.caso.ciudadano
        self.assertEqual(legajo.codigo_sin_documento, "MF97CH-1")
        self.assertIsNone(legajo.dni)
        self.assertEqual(legajo.localidad_nacimiento, self.localidad)
        self.assertTrue(self.caso.validado_renaper)
        self.assertIsNone(self.caso.datos_identificacion)

    def test_validar_dos_veces_no_crea_dos_legajos(self):
        self._validar()
        self._validar()

        self.assertEqual(Ciudadano.objects.count(), 1)

    def test_se_puede_vincular_el_legajo_que_ya_tenia(self):
        previo = Ciudadano.objects.create(
            nombre="Mario A.", apellido="Ferreyra", fecha_nacimiento=date(1997, 5, 10), codigo_sin_documento="MF97CH-1"
        )
        self.assertContains(self.client.get(self.detalle), "Mario A.")

        self._validar(legajo=previo.pk)

        self.assertEqual(self.caso.ciudadano, previo)
        self.assertEqual(Ciudadano.objects.count(), 1)
        self.assertTrue(TracaFormulario.objects.filter(formulario=self.caso, campo="Legajo").exists())

    def test_vincular_a_quien_ya_tiene_un_caso_lo_marca_como_duplicado(self):
        legajo = Ciudadano.objects.create(
            nombre="Mario", apellido="Ferreyra", fecha_nacimiento=date(1997, 5, 10), dni="30123456"
        )
        previo = Formulario.objects.create(relevamiento=self.relevamiento, ciudadano=legajo, validado_renaper=True)

        self._validar(legajo=legajo.pk)

        self.assertTrue(self.caso.conflicto_duplicado)
        self.assertEqual(self.caso.duplicado_de, previo)

    def _validar_primero_el_repetido(self):
        """El segundo caso, que el link marcó contra ``self.caso``, se valida antes y crea el legajo."""
        repetido = Formulario.objects.create(
            relevamiento=self.relevamiento, datos_identificacion=self.caso.datos_identificacion
        )
        marcar_si_se_repite(repetido)
        usuario = get_user_model().objects.get(username="revisor")
        validar_identidad_a_mano(repetido, usuario, "Se presentó en la oficina")
        repetido.refresh_from_db()
        self.assertEqual(repetido.duplicado_de, self.caso)
        return repetido, usuario

    def test_dos_casos_no_quedan_marcados_uno_contra_el_otro(self):
        repetido, _usuario = self._validar_primero_el_repetido()

        self._validar(legajo=repetido.ciudadano_id)

        self.assertEqual(self.caso.ciudadano, repetido.ciudadano)
        self.assertIsNone(self.caso.duplicado_de)

    def test_un_repetido_ya_descartado_no_vuelve_a_marcar(self):
        repetido, usuario = self._validar_primero_el_repetido()
        resolver_duplicado(repetido, "conservar_previo", usuario)

        self._validar(legajo=repetido.ciudadano_id)

        self.assertFalse(self.caso.conflicto_duplicado)

    def test_validar_con_el_caso_ya_validado_por_otro_no_pisa_el_legajo(self):
        previo = Ciudadano.objects.create(
            nombre="Mario A.", apellido="Ferreyra", fecha_nacimiento=date(1997, 5, 10), dni="30123456"
        )
        abierto = Formulario.objects.get(pk=self.caso.pk)
        usuario = get_user_model().objects.get(username="revisor")
        validar_identidad_a_mano(self.caso, usuario, "Se presentó en la oficina")

        with self.assertRaises(ValidationError):
            validar_identidad_a_mano(abierto, usuario, "Se presentó en la oficina", previo.pk)

        self.caso.refresh_from_db()
        self.assertEqual(self.caso.ciudadano.codigo_sin_documento, "MF97CH-1")

    def test_sin_permiso_para_ver_ciudadanos_no_se_muestra_quien_es_el_parecido(self):
        previo = Ciudadano.objects.create(
            nombre="Mario A.", apellido="Ferreyra", fecha_nacimiento=date(1997, 5, 10), dni="30123456"
        )
        operador = get_user_model().objects.create_user("becas", password="x")
        operador.groups.add(Group.objects.get(name="Becas — Administrador"))
        self.client.force_login(operador)

        respuesta = self.client.get(self.detalle)
        self.assertContains(respuesta, "Ya hay un legajo con el mismo apellido")
        self.assertNotContains(respuesta, "Mario A.")
        self.assertNotContains(respuesta, "30123456")

        self._validar(legajo=previo.pk)
        self.assertIsNone(self.caso.ciudadano)

    def test_no_se_vincula_un_legajo_que_no_se_parece(self):
        ajeno = Ciudadano.objects.create(nombre="Otra", apellido="Persona", dni="30123456")

        self._validar(legajo=ajeno.pk)

        self.assertIsNone(self.caso.ciudadano)
        self.assertFalse(self.caso.validado_renaper)

    def test_sin_dni_no_se_aprueba_y_se_dice_que_falta(self):
        self._validar()

        self.assertIn("cargale el DNI", motivo_bloqueo_aprobacion(self.caso))


class ApoderadoTests(_Base):
    def _form_sin_dni(self, **extra):
        return self._form(data=self._data(**{self.k_apo_dni: "", f"{self.k_apo_dni}__sin_documento": "on", **extra}))

    def test_el_apoderado_puede_no_tener_documento(self):
        form = self._form_sin_dni()

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.respuestas()[self.k_apo_dni], "Sin documento")

    def test_sin_la_marca_el_dni_sigue_siendo_obligatorio(self):
        self.assertIn(self.k_apo_dni, self._form(data=self._data(**{self.k_apo_dni: ""})).errors)

    def test_con_dni_y_la_marca_a_la_vez_se_avisa(self):
        self.assertIn(self.k_apo_dni, self._form_sin_dni(**{self.k_apo_dni: "20111222"}).errors)

    def test_el_caso_guarda_al_apoderado_por_su_nombre(self):
        self._identificarse()
        data = self._data(**{self.k_apo_dni: "", f"{self.k_apo_dni}__sin_documento": "on"})
        self.client.post(self.paso2, data | self._files())
        caso = Formulario.objects.get()

        self.assertEqual((caso.apoderado_nombre, caso.apoderado_dni), ("Ana", ""))
        self.assertEqual(caso.respuestas[self.k_apo_dni], "Sin documento")

    def test_corregir_el_contacto_no_pide_el_dni_ni_pierde_la_respuesta(self):
        self._identificarse(fecha_nacimiento="2015-05-10")
        data = self._data(**{self.k_apo_dni: "", f"{self.k_apo_dni}__sin_documento": "on"})
        self.client.post(self.paso2, data | self._files())
        caso = Formulario.objects.get()
        valores = {campo: getattr(caso, campo) for campo in FormularioRevisionForm.LABELS}

        form = FormularioRevisionForm(valores | {"celular": "3624000000"}, instance=caso)
        self.assertTrue(form.is_valid(), form.errors)
        sincronizar_desde_legacy(form.save())

        self.assertEqual(caso.respuestas[self.k_apo_dni], "Sin documento")
        self.assertEqual(caso.respuestas[self.k_telefono], "3624000000")

    def test_escribir_el_texto_en_el_dni_no_vale_como_marca(self):
        self.assertIn(self.k_apo_dni, self._form(data=self._data(**{self.k_apo_dni: "Sin documento"})).errors)


class FirmaTests(SimpleTestCase):
    def test_firma_quien_no_tiene_documento(self):
        firmante = normalizar_firmante({"nombre": "Ana Gómez", "dni": "", "sin_documento": True})

        self.assertTrue(texto_del_firmante(firmante).startswith("Ana Gómez · Sin documento · "))

    def test_no_se_firma_con_dni_y_sin_documento(self):
        with self.assertRaises(ValidationError):
            normalizar_firmante({"nombre": "Ana Gómez", "dni": "20111222", "sin_documento": True})

    def test_la_firma_con_dni_guarda_lo_de_siempre(self):
        firmante = normalizar_firmante({"nombre": "Ana Gómez", "dni": "20.111.222"})

        self.assertEqual(set(firmante), {"nombre", "dni", "firmado"})
