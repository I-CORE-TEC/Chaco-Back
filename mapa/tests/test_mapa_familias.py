"""Las capas «Familias» y «Densidad poblacional» de `/mapa/`.

* los pines de familias los ve solo quien además de `mapa.ver` tiene `ciudadano.ver`;
* la densidad son totales por localidad: sin nombres, sin domicilios y sin el punto de ninguna casa;
* lo que no se puede dibujar (sin coordenadas, sin localidad) se cuenta y se dice.
"""

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Localidad
from legajos.models import Ciudadano, Vivienda
from mapa import services
from mapa.tests.test_mapa import usuario_con


class CapasDeFamiliasTest(TestCase):
    def setUp(self):
        cache.clear()
        self.localidad = Localidad.objects.create(nombre="Barranqueras")
        self.casa = self.vivienda("Los Hacheros 455", cuartos=2, personas=["Benítez"] * 6 + ["Ojeda"] * 2)
        self.ve_todo = usuario_con("mapa.ver", "ciudadano.ver", username="ve-todo")
        self.solo_mapa = usuario_con("mapa.ver", username="solo-mapa")

    def vivienda(self, domicilio, *, cuartos=None, personas=(), lat="-27.481234", lng="-58.941234", localidad=True):
        casa = Vivienda.objects.create(
            domicilio=domicilio,
            cuartos=cuartos,
            latitud=lat,
            longitud=lng,
            localidad=self.localidad if localidad else None,
        )
        for numero, apellido in enumerate(personas):
            Ciudadano.objects.create(
                dni=f"{casa.pk}{numero:07d}", nombre=f"P{numero}", apellido=apellido, vivienda=casa
            )
        return casa

    def datos(self, user):
        datos = services.capas_del_mapa(user)
        capas = {capa["id"]: capa for capa in datos["capas"]}
        puntos = {capa: [p for p in datos["puntos"] if p["capa"] == capa] for capa in ("familia", "densidad")}
        return capas, puntos

    def test_un_pin_por_vivienda_con_su_familia_y_hacinamiento(self):
        _, puntos = self.datos(self.ve_todo)
        [pin] = puntos["familia"]
        self.assertEqual(
            (pin["titulo"], pin["etiqueta"], pin["tono"], pin["grupo"], pin["meta"], pin["dato"]),
            ("Flia. Benítez y Ojeda", "Benítez · 8", "danger", "hacinada", "8 personas, 2 cuartos", "4"),
        )
        self.assertEqual(pin["subtitulo"], "Los Hacheros 455, Barranqueras")
        self.assertIn("/ciudadanos/", pin["url"])

    def test_sin_ciudadano_ver_no_hay_pines_ni_nombres(self):
        capas, puntos = self.datos(self.solo_mapa)
        self.assertNotIn("familia", capas)
        self.assertEqual(puntos["familia"], [])
        self.assertNotIn("Benítez", str(services.capas_del_mapa(self.solo_mapa)))
        self.assertNotIn("Hacheros", str(services.capas_del_mapa(self.solo_mapa)))

    def test_densidad_por_localidad_sin_marcar_una_casa(self):
        self.vivienda("Sin punto 1", cuartos=3, personas=["Gómez"], lat=None, lng=None)
        _, puntos = self.datos(self.solo_mapa)
        [zona] = puntos["densidad"]
        self.assertEqual(zona["titulo"], "Barranqueras")
        self.assertEqual(
            zona["datos"],
            [["Viviendas", "2"], ["Personas", "9"], ["Críticas", "1"], ["Sin ubicar", "1 vivienda"]],
        )
        # El centro va redondeado: con una sola casa no la señala.
        self.assertEqual((zona["lat"], zona["lng"]), (-27.48, -58.94))
        self.assertEqual((zona["forma"], zona["tono"], zona["acciones"]), ("circulo", "warning", []))

    def test_lo_que_no_se_puede_dibujar_se_cuenta(self):
        self.vivienda("Sin punto 1", personas=["Gómez"], lat=None, lng=None)
        self.vivienda("Sin localidad 2", personas=["Sosa"], localidad=False)
        self.vivienda("Vacía 3")
        capas, puntos = self.datos(self.ve_todo)
        self.assertEqual(len(puntos["familia"]), 2)
        self.assertEqual(capas["familia"]["fuera"], "1 sin ubicar")
        self.assertEqual(capas["densidad"]["fuera"], "1 sin localidad")

    def test_una_localidad_sin_nada_ubicado_se_avisa(self):
        Vivienda.objects.update(latitud=None, longitud=None)
        capas, puntos = self.datos(self.solo_mapa)
        self.assertEqual(puntos["densidad"], [])
        self.assertEqual(capas["densidad"]["fuera"], "1 sin ubicar")

    def test_quien_dejo_de_estar_activo_no_se_cuenta(self):
        Ciudadano.objects.filter(apellido="Ojeda").update(activo=False)
        _, puntos = self.datos(self.ve_todo)
        self.assertEqual(puntos["familia"][0]["etiqueta"], "Benítez · 6")

    def test_los_pines_se_ven_de_cerca_y_la_densidad_de_lejos(self):
        _, puntos = self.datos(self.ve_todo)
        self.assertEqual((puntos["familia"][0]["zoom_min"], puntos["densidad"][0]["zoom_max"]), (14, 13))
        self.assertEqual([a["accion"] for a in puntos["densidad"][0]["acciones"]], ["acercar"])

    def test_sin_viviendas_no_hay_capas(self):
        Ciudadano.objects.update(vivienda=None)
        capas, _ = self.datos(self.ve_todo)
        self.assertNotIn("familia", capas)
        self.assertNotIn("densidad", capas)

    def test_las_consultas_no_crecen_con_las_viviendas(self):
        with self.assertNumQueries(1):
            services.familias_y_densidad(ve_familias=True)
        for numero in range(6):
            self.vivienda(f"Calle {numero}", personas=["López"])
        with self.assertNumQueries(1):
            services.familias_y_densidad(ve_familias=True)

    @override_settings(GOOGLE_MAPS_API_KEY="AIza-prueba")
    def test_la_pantalla_ofrece_los_filtros_de_hacinamiento(self):
        self.client.force_login(self.ve_todo)
        html = self.client.get(reverse("mapa:inicio")).content.decode()
        self.assertIn('data-mapa-capa="familia"', html)
        self.assertIn('data-mapa-grupo="hacinada"', html)
        self.assertIn('data-mapa-capa="densidad"', html)
