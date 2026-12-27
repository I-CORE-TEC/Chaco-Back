# Componente · Apariencia del link público

**Clasificación:** Canónico reutilizable. Las piezas con las que se elige, se edita y se mira la apariencia del link
de inscripción de Becas: paleta, campo de color, campo de imagen, vista previa y tarjetas de elección.
**Evidencia:** `templates/components/_paleta.html`, `templates/components/_vista_previa_link.html`,
`core/templates/core/widgets/color.html` e `imagen.html` (`ColorInput` e `ImagenInput`, `core/widgets.py`),
`programas/templates/programas/becas/apariencias/_opciones_widget.html` (`OpcionesAparienciaSelect`),
`static/custom/css/nodo-apariencia.css`, `static/custom/js/nodo-apariencia.js` y
`programas/tests/test_apariencia_backoffice.py`.
**Consumidores:** listado, editor y detalle de apariencias, «Cómo se ve el link» y los tres altas de relevamiento.
El CSS y el JS los carga la pantalla (`{% block page_css %}` y `{% block customJS %}`), no el shell.

## Paleta

```django
{% include "components/_paleta.html" with colores=apariencia.paleta only %}
```

Círculos superpuestos, decorativos (`aria-hidden`): el nombre va siempre al lado. Cada color entra por la propiedad
`--c`; `paleta` solo devuelve valores que ya son `#rrggbb`.

## Campo de color e imagen

Son widgets del form: la pantalla usa `components/_field.html` como con cualquier campo.

- `ColorInput(contraste=True)`: el valor es un `input` de texto (`#rrggbb`). Con JS aparecen la muestra y el chip
  «Contraste 7,5:1» (`badge-success`) o «No se lee: 3,1:1» (`badge-danger`). La regla vive en `core/colores.py` y la
  decide el servidor; el JS la anticipa. `contraste` va solo donde se escribe texto blanco encima.
- `ImagenInput`: miniatura sobre blanco, como el recuadro del logo en el link, archivo y «Quitar» si ya hay uno.
  El error de tipo, peso o medida es el del campo.
- La imagen que reemplaza el degradé tiene sección propia, «Fondo del panel», antes de «Colores».

## Vista previa

```django
{% include "components/_vista_previa_link.html" with vista=vista_previa form_id="form-apariencia" only %}
```

| Parámetro | Efecto |
|---|---|
| `vista.html` | La primera pantalla, completa: se ve sin JS |
| `vista.pantallas` | Pares (clave, texto) del selector |
| `vista.url` | Endpoint JSON `{"html": …}`: GET con `?pantalla=`, o POST si hay `form_id` |
| `form_id` | Opcional, id del form que se edita: se redibuja al escribir, sin mandar los archivos |

- Es la **página real** dentro de un `iframe srcdoc` con `sandbox="allow-same-origin"`: no ejecuta scripts, el `body` va
  `inert` y no lleva analítica. No se dibuja una maqueta aparte: divergiría.
- Escritorio (1120 px) y Celular (390 px) cambian el ancho real del iframe, a escala, para que manden los cortes
  responsivos de la página.
- Una imagen recién elegida la pone el navegador (`data-vista-imagen`, `data-vista-clase`): no se sube para previsualizar.
- Los dos selectores (`.nodo-segmentos`) son `role="group"` con botones `aria-pressed`; sin JS no se muestran.
- Si el pedido falla, queda lo último dibujado y un aviso `role="alert"`.
- Las imágenes salen de `/media/` (`url_con_sesion`) en el editor y en el detalle de una apariencia; en «Cómo se ve el link», de la
  ruta pública, que es la que usa ese link.
- El aviso del editor cuenta todos los links abiertos y nombra hasta cinco del alcance de quien edita.

## Elegir una apariencia

Radios reales dentro de `role="radiogroup"`, con miniatura, nombre y nota (Predeterminada, Activa, Sistema). La primera
opción es vacía: «La predeterminada del programa». Cada tarjeta lleva `data-programa` y el JS deja las de la
convocatoria elegida (`data-programa` de su `<option>`); el servidor lo vuelve a validar. En el detalle del
relevamiento, donde la columna es angosta, va un `select` común.

## Reglas

- La estructura, las preguntas y los botones del link no se personalizan: una apariencia son colores, imágenes, textos
  y contacto. Un pedido de tipografía o de posición es otra decisión, no una opción más acá.
- No copiar `.nodo-segmentos` para solapas ni filtros: son `tabs.md` y `chips_enlace.md`.
