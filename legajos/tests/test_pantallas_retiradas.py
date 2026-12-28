"""Pantallas y APIs del legajo que se retiraron porque ninguna pantalla vigente carga sus datos.

Leían `InscripcionPrograma` y `LegajoAtencion`, que hoy no se crean desde el sistema: salían en cero
o vacías. Los modelos y sus datos siguen. El candado avisa si una ruta vuelve sin que se decida.
"""

from django.test import SimpleTestCase
from django.urls import NoReverseMatch, Resolver404, resolve, reverse

RUTAS_RETIRADAS = (
    ("programas", ()),
    ("programa_detalle", (1,)),
    ("dashboard_contactos", ()),
    ("historial_contactos", (1,)),
    ("red_contactos", (1,)),
    ("actividades_ciudadano", (1,)),
    ("timeline_ciudadano", (1,)),
    ("prediccion_riesgo", (1,)),
    ("evolucion_legajo", (1,)),
)


class PantallasRetiradasTests(SimpleTestCase):
    def test_las_rutas_ya_no_existen(self):
        for nombre, args in RUTAS_RETIRADAS:
            with self.subTest(ruta=nombre), self.assertRaises(NoReverseMatch):
                reverse(f"legajos:{nombre}", args=args)

    def test_la_baja_de_programa_sigue_sin_ruta(self):
        """LEG-06: el botón posteaba a una ruta que nunca existió, en una pantalla que tampoco está."""
        with self.assertRaises(Resolver404):
            resolve("/legajos/acompanamiento/1/dar-de-baja/")
