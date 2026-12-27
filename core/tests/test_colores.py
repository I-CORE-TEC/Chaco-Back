"""Colores e imágenes de marca que elige una persona: qué se acepta y cuándo se lee el texto encima."""

from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from core.colores import (
    CONTRASTE_MINIMO,
    contraste_con_blanco,
    contraste_legible,
    es_color,
    opacidad_de_capa,
    validar_color,
    validar_contraste,
)
from core.validators import validar_imagen_marca


def imagen(nombre="logo.png", formato="PNG", lado=20):
    buffer = BytesIO()
    Image.new("RGB", (lado, 10), "navy").save(buffer, formato)
    return SimpleUploadedFile(nombre, buffer.getvalue())


class ColoresTests(SimpleTestCase):
    def test_solo_pasa_el_hexadecimal_de_seis(self):
        self.assertTrue(es_color("#5059BC"))
        for valor in ("", None, "#fff", "red", "5059bc", "#5059bg", "#5059bc;}", "#5059bc\n", "var(--x)"):
            with self.subTest(valor=valor):
                self.assertFalse(es_color(valor))
                if valor:
                    with self.assertRaises(ValidationError):
                        validar_color(valor)

    def test_el_contraste_es_el_de_wcag(self):
        self.assertAlmostEqual(contraste_con_blanco("#000000"), 21, places=2)
        self.assertAlmostEqual(contraste_con_blanco("#ffffff"), 1, places=2)
        self.assertAlmostEqual(contraste_con_blanco("#767676"), 4.54, places=2)
        self.assertAlmostEqual(contraste_con_blanco("#777777"), 4.48, places=2)

    def test_el_minimo_corta_entre_los_dos_grises_vecinos_y_dice_la_medida(self):
        validar_contraste("#767676")
        with self.assertRaises(ValidationError) as caso:
            validar_contraste("#777777")
        # Truncado: redondeado diría «4,5:1; mínimo 4,5:1».
        self.assertIn("4,4:1", caso.exception.messages[0])
        self.assertEqual(contraste_legible(4.49), "4,4")

    def test_la_capa_alcanza_para_leer_sobre_un_pixel_blanco(self):
        for color in ("#000000", "#5059bc", "#1e6e46", "#767676"):
            with self.subTest(color=color):
                opacidad = opacidad_de_capa(color)
                self.assertGreaterEqual(opacidad, 0.70)
                self.assertLessEqual(opacidad, 1)
                mezcla = [round(int(color[i : i + 2], 16) * opacidad + 255 * (1 - opacidad)) for i in (1, 3, 5)]
                resultado = contraste_con_blanco("#{:02x}{:02x}{:02x}".format(*mezcla))
                self.assertGreaterEqual(resultado, CONTRASTE_MINIMO - 0.05)


class ImagenDeMarcaTests(SimpleTestCase):
    def test_acepta_los_tres_formatos_y_deja_el_archivo_al_principio(self):
        for nombre, formato in (("a.png", "PNG"), ("a.JPG", "JPEG"), ("a.webp", "WEBP")):
            with self.subTest(nombre=nombre):
                archivo = validar_imagen_marca(imagen(nombre, formato))
                self.assertEqual(archivo.tell(), 0)

    def test_rechaza_lo_que_no_es_la_imagen_que_dice(self):
        svg = SimpleUploadedFile("a.svg", b"<svg onload=alert(1)></svg>")
        falso = SimpleUploadedFile("a.png", b"%PDF-1.4")
        cambiado = imagen("a.png", "JPEG")
        cortada = SimpleUploadedFile("a.png", imagen().read()[:40])
        for archivo in (svg, falso, cambiado, cortada):
            with self.subTest(archivo=archivo.name), self.assertRaises(ValidationError) as caso:
                validar_imagen_marca(archivo)
            self.assertEqual(caso.exception.messages, ["El archivo no es una imagen PNG, JPG o WebP."])

    def test_topes_de_peso_y_de_lado(self):
        pesada = SimpleUploadedFile("a.png", imagen().read() + b"0" * (1024 * 1024))
        with self.assertRaisesMessage(ValidationError, "no puede superar 1 MB"):
            validar_imagen_marca(pesada)
        validar_imagen_marca(imagen(lado=2000))
        with self.assertRaisesMessage(ValidationError, "más de 2000 px"):
            validar_imagen_marca(imagen(lado=2001))
