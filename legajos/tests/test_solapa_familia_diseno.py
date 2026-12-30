"""La solapa «Grupo familiar» y «Cambiar de casa»: quién vive con la persona y cómo queda la casa."""

import json
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.tests.js_harness import NODE, requiere_node
from legajos.models import Ciudadano, VinculoFamiliar, Vivienda
from legajos.services.viviendas import AJUSTADO, CRITICO, ocupacion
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

    def test_no_da_por_cierto_un_padre_que_solo_es_probable(self):
        VinculoFamiliar.objects.all().delete()
        hermana = self.persona("40111222", "Sofía", "Fariña", self.casa)
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.matias, ciudadano_vinculado=hermana, tipo_vinculo="HERMANO"
        )
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.walter, ciudadano_vinculado=hermana, tipo_vinculo="HIJO"
        )
        self.assertNotIn("Walter", self.solapa().context["convivencia"])

    def test_nombra_al_familiar_registrado_que_comparte_la_casa_sin_estar_en_un_grupo(self):
        abuela = self.persona("10111222", "Ana", "Paz", self.casa)
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.matias, ciudadano_vinculado=abuela, tipo_vinculo="ABUELO"
        )
        self.assertIn("Ana (abuelo/a)", self.solapa().context["convivencia"])

    def test_no_nombra_a_vecinos_ni_amigos(self):
        vecino = self.persona("12111222", "Vito", "Ruiz", self.otra)
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.matias, ciudadano_vinculado=vecino, tipo_vinculo="VECINO"
        )
        self.assertNotIn("Vito", self.solapa().context["convivencia"])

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


@requiere_node
class OcupacionAnticipadaTest(SimpleTestCase):
    """La cuenta del modal (``nodo-mudanza.js``) da lo mismo que la que después muestra el legajo."""

    CASOS = [(personas, cuartos) for personas in range(1, 21) for cuartos in range(1, 13)]

    def calcular(self, casos, cuartos_del_campo=None):
        motor = (Path(settings.BASE_DIR) / "static/custom/js/nodo-mudanza.js").read_text(encoding="utf-8")
        programa = (
            motor
            + """
const salida = CASOS.map(([personas, cuartos]) => {
  const elegida = {value: '1', dataset: {habitantes: Array.from({length: personas - 1}, (_, i) => 100 + i).join(' '),
                                         cuartos: String(cuartos)}};
  const form = {
    dataset: {persona: '1', actual: '', critico: 'CRITICO', ajustado: 'AJUSTADO'},
    elements: {cuartos: {value: CAMPO === null ? String(cuartos) : CAMPO}},
    querySelector: () => elegida,
    querySelectorAll: () => [],
  };
  const estado = nodoMudanza('1');
  estado.calcular(form);
  return [estado.porCuarto, estado.tono];
});
console.log(JSON.stringify(salida));
""".replace("CASOS.map", f"{json.dumps(casos)}.map")
            .replace("'CRITICO'", f"'{CRITICO}'")
            .replace("'AJUSTADO'", f"'{AJUSTADO}'")
            .replace("CAMPO", json.dumps(cuartos_del_campo))
        )
        proceso = subprocess.run([NODE, "-"], input=programa, capture_output=True, text=True, timeout=30)
        self.assertEqual(proceso.returncode, 0, proceso.stderr)
        return [tuple(par) for par in json.loads(proceso.stdout)]

    def test_misma_cifra_y_mismo_nivel_que_el_servidor(self):
        servidor = [(ocupacion(*caso)["por_cuarto"], ocupacion(*caso)["tono"]) for caso in self.CASOS]
        self.assertEqual(self.calcular(self.CASOS), servidor)

    def test_con_el_campo_vacio_valen_los_cuartos_que_la_casa_ya_tiene(self):
        self.assertEqual(self.calcular([(3, 2)], cuartos_del_campo=""), [("1,5", "success")])
