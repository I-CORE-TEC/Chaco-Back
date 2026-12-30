"""El panel «Su casa» del caso de Becas (Cambio 716)."""

from django.urls import reverse

from legajos.models import Ciudadano, Vivienda
from legajos.models.contactos import TipoVinculo, VinculoFamiliar
from programas.models import Formulario

from .test_becas_revision import _BaseRevisionTest
from .test_solapa_dispositivos import _rol


class SuCasaTest(_BaseRevisionTest):
    def setUp(self):
        super().setUp()
        casa = Vivienda.objects.create(domicilio="Av. Alberdi 850", cuartos=2)
        self.titular = Ciudadano.objects.create(dni="30111222", nombre="Matías", apellido="Fariña", vivienda=casa)
        self.rosa = Ciudadano.objects.create(dni="20333444", nombre="Rosa", apellido="Gómez", vivienda=casa)
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.rosa, ciudadano_vinculado=self.titular, tipo_vinculo=TipoVinculo.HIJO
        )
        Formulario.objects.filter(pk=self.form_a.pk).update(ciudadano=self.titular)
        self.url = reverse("becas:formulario_detalle", args=[self.form_a.pk])
        self.admin.groups.add(_rol("Ve legajos", ["ciudadano.ver"]))

    def ver(self, usuario):
        self.client.force_login(usuario)
        return self.client.get(self.url).content.decode()

    def test_muestra_la_casa_y_quienes_viven(self):
        html = self.ver(self.admin)
        self.assertIn("Su casa", html)
        self.assertIn("2 personas en 2 cuartos", html)
        self.assertIn("Rosa Gómez", html)
        self.assertIn(reverse("legajos:ciudadano_detalle", args=[self.rosa.pk]), html)
        self.assertIn(reverse("legajos:ciudadano_detalle", args=[self.titular.pk]) + "?tab=familia", html)
        self.assertNotIn("Otro caso en la casa", html)

    def test_avisa_otro_caso_de_un_conviviente(self):
        Formulario.objects.filter(pk=self.form_b.pk).update(ciudadano=self.rosa)
        self.assertIn("Otro caso en la casa", self.ver(self.admin))

    def test_sin_ver_ciudadanos_no_sale(self):
        self.assertNotIn("Su casa", self.ver(self.coord_a))

    def test_sin_vivienda_no_sale(self):
        Ciudadano.objects.filter(pk=self.titular.pk).update(vivienda=None)
        self.assertNotIn("Su casa", self.ver(self.admin))

    def test_el_aviso_no_nombra_casos_fuera_del_alcance(self):
        self.coord_a.groups.add(_rol("Ve legajos acotado", ["ciudadano.ver"]))
        Formulario.objects.filter(pk=self.form_b.pk).update(ciudadano=self.rosa)
        self.assertNotIn("Otro caso en la casa", self.ver(self.coord_a))

    def test_casos_ajenos_mas_nuevos_no_tapan_el_visible(self):
        self.coord_a.groups.add(_rol("Ve legajos acotado", ["ciudadano.ver"]))
        Formulario.objects.create(relevamiento=self.rel_a, ciudadano=self.rosa, celular="3624000000")
        for _ in range(5):
            Formulario.objects.create(relevamiento=self.rel_b, ciudadano=self.rosa, celular="3624000000")
        self.assertIn("Otro caso en la casa", self.ver(self.coord_a))
