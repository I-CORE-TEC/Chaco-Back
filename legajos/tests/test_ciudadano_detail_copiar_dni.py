"""El legajo no interpola el DNI en un handler ni en un script (Cambio 95).

Dentro de ``onclick="copiarDni('...')"`` una comilla en el valor cerraba el literal
JS. El botón «Copiar DNI» se fue con la ficha nueva; la regla vale para lo que quede.

Desde G1c-08 (Cambio 168) `Ciudadano.save()` **normaliza** el DNI a dígitos, así que
por el alta ese valor ya no entra. La defensa sigue haciendo falta igual y por eso el
test sigue acá: la columna guarda lo que haya —un `update()` masivo, un restore, o
las filas que ya estaban cargadas antes de la normalización—, y la pantalla tiene que
poder renderizar cualquiera de ellas sin ejecutar nada. Lo único que cambia es cómo se
escribe el valor hostil: por `update()`, que es el único camino que queda.
"""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape

from core.tests.js_harness import atributos_de
from legajos.models import Ciudadano

DNI_QUE_CIERRA_EL_LITERAL = "1',window.__x=1,'"


class DniFueraDeLosHandlersTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin-dni-xss", password="x")
        self.ciudadano = Ciudadano.objects.create(
            dni="30123456", nombre="Ana", apellido="Paz", fecha_nacimiento=date(1990, 1, 1), genero="F"
        )
        # Sin pasar por `save()`, que normaliza: así es como el valor puede estar
        # hoy en la columna (filas viejas, un `update()` masivo o un restore).
        Ciudadano.objects.filter(pk=self.ciudadano.pk).update(dni=DNI_QUE_CIERRA_EL_LITERAL)

    def test_el_dni_no_llega_a_ningun_handler_on(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("legajos:ciudadano_detalle", args=[self.ciudadano.pk]))
        self.assertEqual(response.status_code, 200)

        html = response.content.decode()
        self.assertIn(escape(DNI_QUE_CIERRA_EL_LITERAL), html)
        self.assertNotIn(DNI_QUE_CIERRA_EL_LITERAL, html)
        for tag, attrs in atributos_de(html):
            for nombre_attr, valor in attrs.items():
                if nombre_attr.startswith("on"):
                    self.assertNotIn(DNI_QUE_CIERRA_EL_LITERAL, valor, f"<{tag} {nombre_attr}> interpola el DNI")
