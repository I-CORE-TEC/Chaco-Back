"""La vivienda del legajo: quién vive en cada casa y cuánta gente hay por cuarto.

* una persona vive en **una** sola vivienda, aunque tenga varios grupos familiares;
* solo se mudan familiares registrados, y solo a casas de la propia familia o a una nueva;
* cargarla exige ``ciudadano.editar``.
"""

from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from core.models import Localidad, Municipio, Provincia
from legajos.models import Ciudadano, VinculoFamiliar, Vivienda
from legajos.services.viviendas import ocupacion
from programas.tests.test_solapa_dispositivos import _rol, _usuario


class OcupacionTest(TestCase):
    def test_mas_de_tres_por_cuarto_es_hacinamiento_critico(self):
        datos = ocupacion(11, 2)
        self.assertEqual((datos["por_cuarto"], datos["tono"]), ("5,5", "danger"))

    def test_tres_justos_no_es_critico(self):
        self.assertEqual(ocupacion(6, 2)["tono"], "warning")

    def test_dos_o_menos_tiene_lugar(self):
        datos = ocupacion(3, 2)
        self.assertEqual((datos["por_cuarto"], datos["tono"]), ("1,5", "success"))

    def test_sin_cuartos_cargados_no_hay_cifra(self):
        self.assertIsNone(ocupacion(3, None)["por_cuarto"])


class CargarViviendaTest(TestCase):
    def setUp(self):
        cache.clear()
        self.matias = Ciudadano.objects.create(
            dni="30111222", nombre="Matías", apellido="Fariña", domicilio="Alberdi 850"
        )
        self.rosa = Ciudadano.objects.create(dni="20111222", nombre="Rosa", apellido="Gómez")
        self.walter = Ciudadano.objects.create(dni="18111222", nombre="Walter", apellido="Fariña")
        self.ajeno = Ciudadano.objects.create(dni="17111222", nombre="Otro", apellido="Vecino")
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.rosa, ciudadano_vinculado=self.matias, tipo_vinculo="HIJO", convive=True
        )
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.walter, ciudadano_vinculado=self.matias, tipo_vinculo="HIJO"
        )
        self.editor = _usuario("edita-vivienda", _rol("Edita vivienda", ["ciudadano.ver", "ciudadano.editar"]))
        self.lector = _usuario("lee-vivienda", _rol("Lee vivienda", ["ciudadano.ver"]))
        self.client.force_login(self.editor)

    def cargar(self, persona=None, **datos):
        url = reverse("legajos:ciudadano_vivienda", args=[(persona or self.matias).pk])
        return self.client.post(url, {"destino": "nueva", "domicilio": "Alberdi 850", "cuartos": "2", **datos})

    def vivienda_de(self, persona):
        persona.refresh_from_db()
        return persona.vivienda

    def test_casa_nueva_con_los_convivientes_marcados(self):
        respuesta = self.cargar(convivientes=[self.rosa.pk])
        self.assertRedirects(
            respuesta,
            reverse("legajos:ciudadano_detalle", args=[self.matias.pk]) + "?tab=familia",
            fetch_redirect_response=False,
        )
        casa = self.vivienda_de(self.matias)
        self.assertEqual((casa.domicilio, casa.cuartos), ("Alberdi 850", 2))
        self.assertEqual(self.vivienda_de(self.rosa), casa)
        self.assertIsNone(self.vivienda_de(self.walter))

    def test_mudarse_a_la_casa_de_un_familiar_cuenta_una_sola_vez(self):
        self.cargar(convivientes=[self.rosa.pk])
        de_rosa = self.vivienda_de(self.matias)
        self.cargar(persona=self.walter, domicilio="San Martín 1234")
        de_walter = self.vivienda_de(self.walter)
        self.cargar(destino=str(de_walter.pk), domicilio="", cuartos="")
        self.assertEqual(self.vivienda_de(self.matias), de_walter)
        self.assertEqual(de_rosa.habitantes.count(), 1)
        self.assertEqual(de_walter.habitantes.count(), 2)
        self.matias.refresh_from_db()
        self.assertEqual(self.matias.domicilio, "San Martín 1234")

    def test_no_se_muda_a_quien_no_es_familiar(self):
        self.cargar(convivientes=[self.ajeno.pk])
        self.assertIsNone(self.vivienda_de(self.ajeno))
        self.assertEqual(Vivienda.objects.count(), 0)

    def test_no_se_elige_una_casa_ajena_a_la_familia(self):
        ajena = Vivienda.objects.create(domicilio="Otra 1")
        self.cargar(destino=str(ajena.pk))
        self.assertIsNone(self.vivienda_de(self.matias))

    def test_casa_nueva_sin_domicilio_no_se_crea(self):
        self.cargar(domicilio="")
        self.assertEqual(Vivienda.objects.count(), 0)

    def test_sin_permiso_de_edicion_no_se_carga(self):
        self.client.force_login(self.lector)
        self.assertNotIn("tab=familia", self.cargar().headers.get("Location", ""))
        self.assertEqual(Vivienda.objects.count(), 0)

    def test_la_solapa_muestra_la_casa_y_su_ocupacion(self):
        self.cargar(convivientes=[self.rosa.pk])
        respuesta = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.matias.pk]), {"tab": "familia"})
        self.assertContains(respuesta, "Alberdi 850")
        self.assertContains(respuesta, "2 personas en 2 cuartos")

    def test_quien_vive_solo_igual_tiene_solapa(self):
        solo = Ciudadano.objects.create(dni="16111222", nombre="Ana", apellido="Sola")
        self.cargar(persona=solo, domicilio="Mitre 1")
        respuesta = self.client.get(reverse("legajos:ciudadano_detalle", args=[solo.pk]), {"tab": "familia"})
        self.assertEqual(respuesta.context["tab"], "familia")

    def test_quien_no_edita_no_ve_el_boton(self):
        self.client.force_login(self.lector)
        respuesta = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.matias.pk]))
        self.assertNotContains(respuesta, "Cargar vivienda")

    def test_cada_casa_ofrece_sus_propios_cuartos(self):
        self.cargar(persona=self.walter, domicilio="San Martín 1234", cuartos="5")
        self.cargar(cuartos="2")
        respuesta = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.matias.pk]))
        self.assertContains(respuesta, 'data-cuartos="5"')
        self.assertContains(respuesta, 'data-cuartos="2"')

    def test_guardar_los_cuartos_no_revierte_un_domicilio_corregido(self):
        self.cargar(convivientes=[self.rosa.pk])
        casa = self.vivienda_de(self.matias)
        Ciudadano.objects.filter(pk=self.rosa.pk).update(domicilio="Corregido 1")
        self.cargar(destino=str(casa.pk), domicilio="", cuartos="3", convivientes=[self.rosa.pk])
        self.rosa.refresh_from_db()
        self.assertEqual(self.rosa.domicilio, "Corregido 1")

    def test_desmarcar_a_quien_vive_en_la_casa_actual_lo_saca(self):
        self.cargar(convivientes=[self.rosa.pk])
        casa = self.vivienda_de(self.matias)
        self.cargar(destino=str(casa.pk), domicilio="", cuartos="2")
        self.assertIsNone(self.vivienda_de(self.rosa))
        self.assertEqual(self.vivienda_de(self.matias), casa)

    def test_mudarse_no_saca_a_quien_ya_vivia_en_la_casa_de_destino(self):
        self.cargar(persona=self.walter, domicilio="San Martín 1234")
        de_walter = self.vivienda_de(self.walter)
        self.cargar(destino=str(de_walter.pk), domicilio="", cuartos="")
        self.assertEqual(self.vivienda_de(self.walter), de_walter)

    def test_una_direccion_nueva_no_conserva_el_punto_de_la_anterior(self):
        Ciudadano.objects.filter(pk=self.matias.pk).update(latitud="-27.450000", longitud="-58.980000")
        self.cargar(domicilio="Otra 999")
        self.matias.refresh_from_db()
        self.assertEqual((self.matias.latitud, self.matias.longitud), (None, None))

    def test_la_tenencia_es_de_cada_persona(self):
        Ciudadano.objects.filter(pk=self.rosa.pk).update(tenencia_vivienda="CONYUGE")
        self.cargar(convivientes=[self.rosa.pk], tenencia_vivienda="TITULAR")
        self.rosa.refresh_from_db()
        self.matias.refresh_from_db()
        self.assertEqual((self.matias.tenencia_vivienda, self.rosa.tenencia_vivienda), ("TITULAR", "CONYUGE"))

    def test_una_localidad_sin_municipio_no_rompe_la_carga(self):
        localidad = Localidad.objects.create(nombre="Paraje suelto")
        Ciudadano.objects.filter(pk=self.matias.pk).update(localidad=localidad)
        self.cargar(convivientes=[self.rosa.pk])
        self.rosa.refresh_from_db()
        self.assertEqual(self.rosa.localidad, localidad)

    def test_el_punto_de_la_casa_llega_a_quien_ya_tenia_la_misma_direccion(self):
        Ciudadano.objects.filter(pk=self.matias.pk).update(latitud="-27.450000", longitud="-58.980000")
        Ciudadano.objects.filter(pk=self.rosa.pk).update(domicilio="Alberdi 850")
        self.cargar(convivientes=[self.rosa.pk])
        self.rosa.refresh_from_db()
        self.assertEqual(str(self.rosa.latitud), "-27.450000")


class UbicacionDeCasaNuevaTest(TestCase):
    """La casa nueva pide localidad y punto en el mapa: sin eso no aparece en el Mapa ni cuenta en la densidad."""

    def setUp(self):
        cache.clear()
        chaco = Provincia.objects.create(nombre="Chaco")
        municipio = Municipio.objects.create(nombre="Resistencia", provincia=chaco)
        self.resistencia = Localidad.objects.create(nombre="Resistencia", municipio=municipio)
        self.barranqueras = Localidad.objects.create(nombre="Barranqueras", municipio=municipio)
        self.persona = Ciudadano.objects.create(
            dni="30555666",
            nombre="Ana",
            apellido="Ruiz",
            domicilio="Alberdi 850",
            localidad=self.resistencia,
            latitud=Decimal("-27.450000"),
            longitud=Decimal("-58.980000"),
        )
        self.client.force_login(_usuario("ubica-casa", _rol("Ubica casa", ["ciudadano.ver", "ciudadano.editar"])))
        self.url = reverse("legajos:ciudadano_vivienda", args=[self.persona.pk])

    def cargar(self, **datos):
        self.client.post(self.url, {"destino": "nueva", "domicilio": "Sarmiento 100", **datos})
        self.persona.refresh_from_db()
        return self.persona.vivienda

    def test_guarda_la_localidad_y_el_punto_elegidos(self):
        casa = self.cargar(localidad=self.barranqueras.pk, latitud="-27.480000", longitud="-58.930000")
        self.assertEqual(casa.localidad, self.barranqueras)
        self.assertEqual((casa.latitud, casa.longitud), (Decimal("-27.480000"), Decimal("-58.930000")))
        self.assertEqual(self.persona.localidad, self.barranqueras)

    def test_sin_localidad_elegida_toma_la_de_la_persona(self):
        self.assertEqual(self.cargar().localidad, self.resistencia)

    def test_un_punto_a_medias_no_se_guarda(self):
        self.assertIsNone(self.cargar(latitud="-27.480000"))

    def test_completar_la_localidad_que_faltaba_conserva_el_punto(self):
        Ciudadano.objects.filter(pk=self.persona.pk).update(localidad=None)
        casa = self.cargar(domicilio="Alberdi 850", localidad=self.resistencia.pk)
        self.assertEqual((casa.latitud, casa.longitud), (Decimal("-27.450000"), Decimal("-58.980000")))
        self.assertEqual(self.persona.latitud, Decimal("-27.450000"))

    def test_un_punto_confirmado_se_guarda_aunque_coincida_con_el_anterior(self):
        casa = self.cargar(latitud="-27.450000", longitud="-58.980000")
        self.assertEqual(casa.latitud, Decimal("-27.450000"))

    def test_otra_direccion_sin_ubicar_no_hereda_el_punto(self):
        self.assertIsNone(self.cargar().latitud)

    def test_la_ficha_no_precarga_el_punto_anterior(self):
        html = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.persona.pk])).content.decode()
        self.assertNotRegex(html, r'name="latitud"[^>]*value="-27')

    def test_las_localidades_homonimas_dicen_su_municipio(self):
        chaco = Provincia.objects.get(nombre="Chaco")
        for nombre in ("Corzuela", "Las Breñas"):
            municipio = Municipio.objects.create(nombre=nombre, provincia=chaco)
            Localidad.objects.create(nombre="San Antonio", municipio=municipio)
        html = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.persona.pk])).content.decode()
        self.assertIn("San Antonio (Corzuela)", html)
        self.assertIn("San Antonio (Las Breñas)", html)

    def test_la_ficha_ofrece_localidad_y_mapa(self):
        html = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.persona.pk])).content.decode()
        self.assertIn('name="localidad"', html)
        self.assertIn("data-nodo-ubicacion", html)
        self.assertIn("nodo-ubicacion.js", html)
