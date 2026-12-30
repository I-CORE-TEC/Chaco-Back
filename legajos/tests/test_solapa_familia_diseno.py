"""La solapa «Grupo familiar» y «Cambiar de casa»: quién vive con la persona y cómo queda la casa."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from legajos.models import Ciudadano, VinculoFamiliar, Vivienda
from programas.tests.test_solapa_dispositivos import _rol, _usuario


class SolapaFamiliaDisenoTest(TestCase):
    def setUp(self):
        cache.clear()
        self.casa = Vivienda.objects.create(domicilio="Alberdi 850", cuartos=2)
        self.otra = Vivienda.objects.create(domicilio="San Martín 1234", cuartos=2)
        self.matias = self.persona("30111222", "Matías", "Fariña", self.casa)
        self.rosa = self.persona("20111222", "Rosa", "Gómez", self.casa, genero="F")
        self.walter = self.persona("18111222", "Walter", "Fariña", self.otra, genero="M")
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.rosa, ciudadano_vinculado=self.matias, tipo_vinculo="HIJO", convive=True
        )
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.walter, ciudadano_vinculado=self.matias, tipo_vinculo="HIJO"
        )
        self.editor = _usuario("edita-familia", _rol("Edita familia", ["ciudadano.ver", "ciudadano.editar"]))
        self.lector = _usuario("lee-familia", _rol("Lee familia", ["ciudadano.ver"]))

    def persona(self, dni, nombre, apellido, casa, **datos):
        return Ciudadano.objects.create(dni=dni, nombre=nombre, apellido=apellido, vivienda=casa, **datos)

    def solapa(self, usuario=None):
        self.client.force_login(usuario or self.editor)
        url = reverse("legajos:ciudadano_detalle", args=[self.matias.pk])
        return self.client.get(url + "?tab=familia")

    def test_dice_con_quien_vive_y_quien_vive_en_otra_casa(self):
        respuesta = self.solapa()
        self.assertEqual(respuesta.context["convivencia"], "Vive con Rosa (madre). Walter (padre) vive en otra casa.")
        self.assertContains(respuesta, "Vive con Rosa (madre).")

    def test_sin_casa_cargada_no_afirma_con_quien_vive(self):
        Ciudadano.objects.filter(pk=self.matias.pk).update(vivienda=None)
        self.assertEqual(self.solapa().context["convivencia"], "")

    def test_cambiar_de_casa_y_agregar_familiar_estan_en_la_solapa(self):
        html = self.solapa().content.decode()
        panel = html[html.index('id="panel-familia"') : html.index("modal-casa-titulo")]
        self.assertIn("Cambiar de casa", panel)
        self.assertEqual(panel.count("Agregar familiar"), 1)
        self.assertEqual(html.count('@click="modalFamiliar=true"'), 1)

    def test_quien_no_edita_no_ve_las_acciones(self):
        html = self.solapa(self.lector).content.decode()
        self.assertNotIn("Cambiar de casa", html)
        self.assertNotIn("Agregar familiar", html)

    def test_el_modal_sabe_cuantos_viven_en_cada_casa(self):
        html = self.solapa().content.decode()
        self.assertIn(f'data-habitantes="{self.walter.pk} "', html)
        self.assertIn("Si guardás, en esa casa", html)
        self.assertIn("Mudar a Matías", html)
