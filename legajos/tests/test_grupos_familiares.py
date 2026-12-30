"""Los grupos familiares se arman solos a partir de los vínculos registrados.

* quien se carga como hijo de alguien ve el grupo de esa persona entero, sin volver a cargar a nadie;
* padres separados dan dos grupos; padres en pareja o en la misma casa, uno solo;
* un hermano sin padre ni madre cargado entra «a confirmar»;
* agregar o quitar un familiar exige ``ciudadano.editar``.
"""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from legajos.models import Ciudadano, VinculoFamiliar, Vivienda
from legajos.services.grupos_familiares import grupos_de
from programas.tests.test_solapa_dispositivos import _rol, _usuario


def _persona(dni, nombre, apellido="Fariña", **datos):
    return Ciudadano.objects.create(dni=dni, nombre=nombre, apellido=apellido, **datos)


def _vinculo(principal, vinculado, tipo, **datos):
    """``vinculado`` es, para ``principal``, su ``tipo``."""
    return VinculoFamiliar.objects.create(
        ciudadano_principal=principal, ciudadano_vinculado=vinculado, tipo_vinculo=tipo, **datos
    )


class GruposTest(TestCase):
    def setUp(self):
        self.matias = _persona("30111222", "Matías", genero="M")
        self.rosa = _persona("20111222", "Rosa", "Gómez", genero="F")
        self.walter = _persona("18111222", "Walter", genero="M")
        self.laura = _persona("19111222", "Laura", "Sosa", genero="F")
        self.julian = _persona("40111222", "Julián", "Gómez", genero="M")

    def familia_separada(self):
        _vinculo(self.matias, self.walter, "PADRE")
        _vinculo(self.rosa, self.matias, "HIJO")
        _vinculo(self.rosa, self.julian, "HIJO")
        _vinculo(self.walter, self.laura, "PAREJA")

    def grupos(self, persona):
        return {
            grupo["titulo"]: {m["persona"].nombre: m["rotulo"] for m in grupo["miembros"]}
            for grupo in grupos_de(persona)
        }

    def test_sin_vinculos_no_hay_grupos(self):
        self.assertEqual(grupos_de(self.matias), [])

    def test_hijo_de_padres_separados_tiene_los_dos_grupos_completos(self):
        self.familia_separada()
        self.assertEqual(
            self.grupos(self.matias),
            {
                "Grupo familiar de Walter Fariña": {"Walter": "Padre", "Laura": "Pareja de Walter", "Matías": ""},
                "Grupo familiar de Rosa Gómez": {"Rosa": "Madre", "Matías": "", "Julián": "Hermano/a"},
            },
        )

    def test_padres_en_pareja_dan_un_solo_grupo(self):
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.rosa, self.matias, "HIJO")
        _vinculo(self.walter, self.rosa, "PAREJA")
        self.assertEqual(list(self.grupos(self.matias)), ["Grupo familiar de Walter Fariña y Rosa Gómez"])

    def test_padres_en_la_misma_casa_dan_un_solo_grupo(self):
        casa = Vivienda.objects.create(domicilio="Alberdi 850")
        Ciudadano.objects.filter(pk__in=[self.walter.pk, self.rosa.pk]).update(vivienda=casa)
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.rosa, self.matias, "HIJO")
        self.assertEqual(len(grupos_de(self.matias)), 1)

    def test_el_grupo_propio_tiene_pareja_e_hijos(self):
        _vinculo(self.walter, self.laura, "PAREJA")
        _vinculo(self.walter, self.matias, "HIJO")
        self.assertEqual(
            self.grupos(self.walter),
            {"Grupo familiar de Walter Fariña": {"Walter": "", "Laura": "Pareja", "Matías": "Hijo/a"}},
        )

    def test_un_vinculo_dado_de_baja_no_arma_grupo(self):
        _vinculo(self.walter, self.matias, "HIJO", activo=False)
        self.assertEqual(grupos_de(self.matias), [])

    def test_amigos_y_referentes_no_integran_aunque_convivan(self):
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.walter, self.julian, "AMIGO", convive=True)
        self.assertNotIn("Julián", self.grupos(self.matias)["Grupo familiar de Walter Fariña"])

    def test_un_conviviente_de_otro_tipo_integra_el_grupo(self):
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.walter, self.julian, "PRIMO", convive=True)
        self.assertEqual(self.grupos(self.matias)["Grupo familiar de Walter Fariña"]["Julián"], "Primo/a de Walter")

    def test_hermano_sin_padre_cargado_entra_a_confirmar(self):
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.matias, self.julian, "HERMANO")
        [grupo] = grupos_de(self.matias)
        confirmar = {m["persona"].nombre: m["confirmar"] for m in grupo["miembros"]}
        self.assertEqual(confirmar, {"Walter": False, "Matías": False, "Julián": True})
        # Y del otro lado, el hermano ve el mismo grupo, con él a confirmar.
        [del_hermano] = grupos_de(self.julian)
        self.assertEqual(
            {m["persona"].nombre: m["confirmar"] for m in del_hermano["miembros"]},
            {"Walter": False, "Matías": False, "Julián": True},
        )

    def test_el_hijo_solo_de_la_pareja_no_se_toma_como_propio(self):
        _vinculo(self.walter, self.laura, "PAREJA")
        _vinculo(self.laura, self.julian, "HIJO")
        self.assertEqual(self.grupos(self.walter)["Grupo familiar de Walter Fariña"]["Julián"], "Hijo/a de Laura")

    def test_la_pareja_se_nombra_con_el_padre_que_la_tiene(self):
        casa = Vivienda.objects.create(domicilio="Alberdi 850")
        Ciudadano.objects.filter(pk__in=[self.walter.pk, self.rosa.pk]).update(vivienda=casa)
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.rosa, self.matias, "HIJO")
        _vinculo(self.rosa, self.laura, "PAREJA")
        [grupo] = grupos_de(self.matias)
        rotulos = {m["persona"].nombre: m["rotulo"] for m in grupo["miembros"]}
        self.assertEqual(rotulos["Laura"], "Pareja de Rosa")

    def test_en_el_grupo_de_un_tutor_cada_uno_conserva_su_vinculo(self):
        _vinculo(self.matias, self.rosa, "TUTOR", convive=True)
        _vinculo(self.rosa, self.walter, "HIJO")
        rotulos = {
            m["persona"].nombre: m["rotulo"] for m in grupos_de(self.matias, {self.walter.pk: "Padre"})[0]["miembros"]
        }
        self.assertEqual(rotulos["Walter"], "Padre")

    def test_el_hermano_a_confirmar_ve_el_mismo_grupo_completo(self):
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.walter, self.laura, "PAREJA")
        _vinculo(self.laura, self.rosa, "HIJO")
        _vinculo(self.matias, self.julian, "HERMANO")
        sofia = _persona("46111222", "Sofía")
        _vinculo(self.julian, sofia, "HERMANO")
        [grupo] = grupos_de(self.julian)
        self.assertEqual(
            {m["persona"].nombre for m in grupo["miembros"]},
            {"Walter", "Laura", "Matías", "Rosa", "Julián", "Sofía"},
        )

    def test_con_padres_en_casas_distintas_va_la_casa_de_la_persona(self):
        de_walter = Vivienda.objects.create(domicilio="San Martín 1234")
        de_rosa = Vivienda.objects.create(domicilio="Alberdi 850")
        Ciudadano.objects.filter(pk__in=[self.rosa.pk, self.matias.pk]).update(vivienda=de_rosa)
        Ciudadano.objects.filter(pk=self.walter.pk).update(vivienda=de_walter)
        self.matias.refresh_from_db()
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.rosa, self.matias, "HIJO")
        _vinculo(self.walter, self.rosa, "PAREJA")
        [grupo] = grupos_de(self.matias)
        self.assertEqual((grupo["casa"], grupo["vive_aca"]), (de_rosa, True))

    def test_un_hermano_conviviente_con_otro_vinculo_sigue_a_confirmar(self):
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.matias, self.julian, "HERMANO")
        _vinculo(self.walter, self.julian, "OTRO", convive=True)
        [grupo] = grupos_de(self.matias)
        self.assertTrue({m["persona"].nombre: m["confirmar"] for m in grupo["miembros"]}["Julián"])

    def test_la_casa_del_grupo_y_quien_vive_en_otra(self):
        self.familia_separada()
        de_rosa = Vivienda.objects.create(domicilio="Alberdi 850", cuartos=2)
        de_walter = Vivienda.objects.create(domicilio="San Martín 1234", cuartos=2)
        Ciudadano.objects.filter(pk__in=[self.rosa.pk, self.matias.pk, self.julian.pk]).update(vivienda=de_rosa)
        Ciudadano.objects.filter(pk=self.walter.pk).update(vivienda=de_walter)
        self.matias.refresh_from_db()
        primero, segundo = grupos_de(self.matias)
        # La casa donde vive va primero.
        self.assertEqual((primero["casa"], primero["vive_aca"]), (de_rosa, True))
        self.assertEqual((segundo["casa"], segundo["vive_aca"]), (de_walter, False))
        donde = {m["persona"].nombre: m["residencia"] for m in segundo["miembros"]}
        self.assertEqual(donde, {"Walter": "", "Laura": "Sin casa cargada", "Matías": "Vive en otra casa"})

    def test_las_consultas_no_crecen_con_la_familia(self):
        _vinculo(self.walter, self.matias, "HIJO")
        _vinculo(self.walter, self.laura, "PAREJA")
        with self.assertNumQueries(3) as chica:
            grupos_de(self.matias)
        for numero in range(8):
            _vinculo(self.walter, _persona(f"5000000{numero}", f"Hijo{numero}"), "HIJO")
        with self.assertNumQueries(len(chica.captured_queries)):
            grupos_de(self.matias)


class PantallaTest(TestCase):
    def setUp(self):
        cache.clear()
        self.matias = _persona("30111222", "Matías", genero="M")
        self.walter = _persona("18111222", "Walter", genero="M")
        self.editor = _usuario("edita-familia", _rol("Edita familia", ["ciudadano.ver", "ciudadano.editar"]))
        self.lector = _usuario("lee-familia", _rol("Lee familia", ["ciudadano.ver"]))
        self.client.force_login(self.editor)

    def detalle(self, persona=None):
        url = reverse("legajos:ciudadano_detalle", args=[(persona or self.matias).pk])
        return self.client.get(url, {"tab": "familia"})

    def agregar(self, **datos):
        url = reverse("legajos:ciudadano_familiar_agregar", args=[self.matias.pk])
        return self.client.post(url, {"documento": "18.111.222", "tipo_vinculo": "PADRE", **datos}, follow=True)

    def test_agregar_un_familiar_lo_suma_al_grupo(self):
        self.agregar()
        vinculo = VinculoFamiliar.objects.get()
        self.assertEqual(
            (vinculo.ciudadano_principal, vinculo.ciudadano_vinculado, vinculo.tipo_vinculo, vinculo.convive),
            (self.matias, self.walter, "PADRE", False),
        )
        self.assertContains(self.detalle(), "Grupo familiar de Walter Fariña")

    def test_quien_fue_cargado_como_hijo_se_ve_como_padre_o_madre_segun_su_legajo(self):
        _vinculo(self.walter, self.matias, "HIJO")
        [grupo] = self.detalle().context["grupos"]
        self.assertEqual(grupo["miembros"][0]["rotulo"], "Padre")

    def test_por_codigo_de_persona_sin_documento(self):
        bebe = Ciudadano.objects.create(nombre="Ana", apellido="Fariña", codigo_sin_documento="AF20CH-1")
        self.agregar(documento="af20ch-1", tipo_vinculo="HIJO")
        self.assertEqual(VinculoFamiliar.objects.get().ciudadano_vinculado, bebe)

    def test_el_documento_se_acepta_como_en_el_resto_del_sistema(self):
        self.agregar(documento="18-111-222")
        self.assertEqual(VinculoFamiliar.objects.get().ciudadano_vinculado, self.walter)

    def test_no_se_agrega_a_si_mismo_ni_a_quien_no_existe_ni_dos_veces(self):
        self.agregar(documento="30111222")
        self.agregar(documento="99999999")
        self.assertEqual(VinculoFamiliar.objects.count(), 0)
        self.agregar()
        # Ya está relacionado: tampoco con otro vínculo ni desde la otra punta.
        respuesta = self.agregar(tipo_vinculo="TIO")
        self.assertEqual(VinculoFamiliar.objects.count(), 1)
        self.assertContains(respuesta, "ya figura como familiar")

    def test_quitar_da_de_baja_sin_borrar_y_volver_a_agregar_reactiva(self):
        self.agregar()
        url = reverse("legajos:ciudadano_familiar_quitar", args=[self.matias.pk, self.walter.pk])
        self.client.post(url)
        self.assertFalse(VinculoFamiliar.objects.get().activo)
        self.agregar(convive="on")
        vinculo = VinculoFamiliar.objects.get()
        self.assertEqual((vinculo.activo, vinculo.convive), (True, True))

    def test_sin_editar_no_agrega_ni_quita_ni_ve_los_botones(self):
        _vinculo(self.walter, self.matias, "HIJO")
        self.client.force_login(self.lector)
        self.agregar()
        self.client.post(reverse("legajos:ciudadano_familiar_quitar", args=[self.matias.pk, self.walter.pk]))
        vinculo = VinculoFamiliar.objects.get()
        self.assertEqual((vinculo.tipo_vinculo, vinculo.activo), ("HIJO", True))
        pagina = self.detalle()
        self.assertContains(pagina, "Grupo familiar de Walter Fariña")
        self.assertNotContains(pagina, "Agregar familiar")
        self.assertNotContains(pagina, "Quitar a")

    def test_quien_no_tiene_familia_igual_puede_agregarla(self):
        url = reverse("legajos:ciudadano_detalle", args=[self.matias.pk])
        self.assertContains(self.client.get(url), "Agregar familiar")
