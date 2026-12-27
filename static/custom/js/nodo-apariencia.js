/*
 * Apariencia del link público (piezas: ficha design/componentes/apariencia_link.md).
 *
 * Mejora progresiva sobre controles reales: sin JS el color se escribe a mano, la vista previa muestra la
 * primera pantalla y las tarjetas son radios. Con JS:
 *   - [data-nodo-color]: la muestra y el texto van juntos, y el chip dice si el blanco se lee encima.
 *   - [data-nodo-imagen]: miniatura del archivo elegido.
 *   - [data-vista-link]: cambia de pantalla y de dispositivo, y se vuelve a dibujar mientras se edita.
 *   - [data-opciones-apariencia]: ofrece solo las del programa de la convocatoria elegida.
 * La regla del contraste vive en core/colores.py: acá solo se anticipa; el que decide es el servidor.
 */
(function () {
  'use strict';

  var CONTRASTE_MINIMO = 4.5;
  var ESPERA_MS = 350;
  var ANCHOS = { escritorio: 1120, celular: 390 };
  var ALTOS = { escritorio: 700, celular: 720 };
  var HEX = /^#[0-9a-f]{6}$/i;

  // --- Color ---------------------------------------------------------------

  function contrasteConBlanco(hex) {
    var canales = [1, 3, 5].map(function (i) {
      var c = parseInt(hex.substr(i, 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 1.05 / (0.2126 * canales[0] + 0.7152 * canales[1] + 0.0722 * canales[2] + 0.05);
  }

  // Truncado, como en el servidor: 4,49 no se anuncia como 4,5.
  function legible(razon) {
    return (Math.floor(razon * 10 + 1e-9) / 10).toFixed(1).replace('.', ',') + ':1';
  }

  function montarColor(raiz) {
    var muestra = raiz.querySelector('[data-color-muestra]');
    var chip = raiz.querySelector('[data-color-contraste]');
    var texto = raiz.querySelector('input:not([type="color"])');
    if (!muestra || !texto) { return; }

    function pintar() {
      var valido = HEX.test(texto.value.trim());
      if (valido) { muestra.value = texto.value.trim().toLowerCase(); }
      if (!chip) { return; }
      chip.hidden = !valido;
      if (!valido) { return; }
      var razon = contrasteConBlanco(texto.value.trim());
      var alcanza = razon >= CONTRASTE_MINIMO;
      chip.classList.remove('badge-gray');
      chip.classList.toggle('badge-success', alcanza);
      chip.classList.toggle('badge-danger', !alcanza);
      chip.textContent = (alcanza ? 'Contraste ' : 'No se lee: ') + legible(razon);
    }

    muestra.addEventListener('input', function () {
      texto.value = muestra.value;
      texto.dispatchEvent(new Event('input', { bubbles: true }));
    });
    texto.addEventListener('input', pintar);
    muestra.hidden = false;
    pintar();
  }

  // --- Imagen --------------------------------------------------------------

  function montarImagen(raiz) {
    var archivo = raiz.querySelector('input[type="file"]');
    var miniatura = raiz.querySelector('[data-imagen-miniatura]');
    var vacia = raiz.querySelector('[data-imagen-vacia]');
    var quitar = raiz.querySelector('[data-imagen-quitar]');
    var guardada = miniatura.getAttribute('src');

    function actualizar() {
      if (raiz.dataset.elegida) { URL.revokeObjectURL(raiz.dataset.elegida); }
      var elegido = archivo.files && archivo.files[0];
      var esImagen = elegido && /^image\/(png|jpeg|webp)$/.test(elegido.type);
      if (esImagen) {
        raiz.dataset.elegida = URL.createObjectURL(elegido);
        // Elegir otra y quitar a la vez se contradicen: gana la que se eligió.
        if (quitar) { quitar.checked = false; }
      } else {
        delete raiz.dataset.elegida;
      }
      var fuente = raiz.dataset.elegida || (quitar && quitar.checked ? '' : guardada);
      miniatura.hidden = !fuente;
      vacia.hidden = Boolean(fuente);
      if (fuente) { miniatura.src = fuente; }
    }

    archivo.addEventListener('change', actualizar);
    if (quitar) {
      quitar.addEventListener('change', function () {
        if (quitar.checked) { archivo.value = ''; }
        actualizar();
      });
    }
  }

  // --- Vista previa ----------------------------------------------------------

  function montarVista(raiz) {
    var marco = raiz.querySelector('[data-vista-marco]');
    var iframe = raiz.querySelector('[data-vista-iframe]');
    var error = raiz.querySelector('[data-vista-error]');
    var form = raiz.dataset.form ? document.getElementById(raiz.dataset.form) : null;
    var primera = raiz.querySelector('[data-vista-pantalla]');
    var estado = { pantalla: primera.dataset.vistaPantalla, dispositivo: 'escritorio' };
    var pedido = null;
    var reloj = null;

    function acomodar() {
      var ancho = ANCHOS[estado.dispositivo];
      var disponible = marco.clientWidth;
      if (!disponible) { return; }
      var escala = Math.min(1, disponible / ancho);
      marco.classList.add('nodo-vista-link--a-escala');
      marco.classList.toggle('nodo-vista-link--celular', estado.dispositivo === 'celular');
      marco.style.setProperty('--ancho', ancho + 'px');
      marco.style.setProperty('--escala', escala);
      // Primero el alto de una pantalla: el fondo mide 100vh y, sin esto, la página nunca se achicaría.
      marco.style.setProperty('--alto', ALTOS[estado.dispositivo] + 'px');
      var doc = iframe.contentDocument;
      if (doc && doc.documentElement) {
        var alto = Math.max(ALTOS[estado.dispositivo], doc.documentElement.scrollHeight);
        marco.style.setProperty('--alto', alto + 'px');
      }
    }

    // Un archivo recién elegido no viaja en cada tecla: lo pinta el navegador sobre la página ya dibujada.
    function pintarElegidas() {
      var doc = iframe.contentDocument;
      if (!form || !doc) { return; }
      form.querySelectorAll('[data-nodo-imagen]').forEach(function (campo) {
        if (!campo.dataset.elegida) { return; }
        doc.querySelectorAll('[data-vista-imagen="' + campo.dataset.nodoImagen + '"]').forEach(function (lugar) {
          var img = lugar.tagName === 'IMG' ? lugar : lugar.querySelector('img');
          img.addEventListener('load', acomodar);
          img.src = campo.dataset.elegida;
          lugar.hidden = false;
          var panel = lugar.dataset.vistaClase && doc.querySelector('.di-panel-head');
          if (panel) { panel.classList.add(lugar.dataset.vistaClase); }
        });
      });
    }

    function pedir() {
      var url = raiz.dataset.url;
      var opciones = { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } };
      if (pedido) { pedido.abort(); }
      var propio = pedido = new AbortController();
      opciones.signal = propio.signal;
      if (form) {
        var datos = new FormData(form);
        form.querySelectorAll('input[type="file"]').forEach(function (campo) { datos.delete(campo.name); });
        datos.append('pantalla', estado.pantalla);
        opciones.method = 'POST';
        opciones.body = datos;
      } else {
        url += '?pantalla=' + encodeURIComponent(estado.pantalla);
      }
      marco.setAttribute('aria-busy', 'true');
      fetch(url, opciones).then(function (respuesta) {
        if (!respuesta.ok) { throw new Error(String(respuesta.status)); }
        return respuesta.json();
      }).then(function (cuerpo) {
        error.classList.add('hidden');
        iframe.srcdoc = cuerpo.html;
      }).catch(function (fallo) {
        if (fallo.name === 'AbortError') { return; }
        error.classList.remove('hidden');
      }).finally(function () {
        if (pedido === propio) { marco.removeAttribute('aria-busy'); }
      });
    }

    function alternar(botones, elegido) {
      botones.forEach(function (boton) { boton.setAttribute('aria-pressed', String(boton === elegido)); });
    }

    var pantallas = raiz.querySelectorAll('[data-vista-pantalla]');
    pantallas.forEach(function (boton) {
      boton.addEventListener('click', function () {
        estado.pantalla = boton.dataset.vistaPantalla;
        alternar(pantallas, boton);
        marco.scrollTop = 0;
        pedir();
      });
    });
    var dispositivos = raiz.querySelectorAll('[data-vista-dispositivo]');
    dispositivos.forEach(function (boton) {
      boton.addEventListener('click', function () {
        estado.dispositivo = boton.dataset.vistaDispositivo;
        alternar(dispositivos, boton);
        acomodar();
      });
    });

    if (form) {
      var programar = function () {
        clearTimeout(reloj);
        reloj = setTimeout(pedir, ESPERA_MS);
      };
      form.addEventListener('input', programar);
      form.addEventListener('change', programar);
    }

    iframe.addEventListener('load', function () { pintarElegidas(); acomodar(); });
    if (window.ResizeObserver) {
      var ultimo = 0;
      new ResizeObserver(function () {
        // Solo el ancho: el alto lo cambia `acomodar` y volvería a disparar.
        if (marco.clientWidth !== ultimo) { ultimo = marco.clientWidth; acomodar(); }
      }).observe(marco);
    }
    raiz.querySelector('[data-vista-controles]').hidden = false;
    acomodar();
  }

  // --- Elegir una apariencia ---------------------------------------------------

  function montarOpciones(raiz) {
    var form = raiz.closest('form');
    var convocatoria = form && form.querySelector('select[name="convocatoria"]');
    if (!convocatoria) { return; }

    function filtrar() {
      var elegida = convocatoria.options[convocatoria.selectedIndex];
      var programa = (elegida && elegida.dataset.programa) || '';
      raiz.querySelectorAll('[data-programa]').forEach(function (tarjeta) {
        var sirve = Boolean(programa) && tarjeta.dataset.programa === programa;
        var radio = tarjeta.querySelector('input');
        tarjeta.hidden = !sirve;
        if (!sirve && radio.checked) { raiz.querySelector('input[value=""]').checked = true; }
      });
    }

    convocatoria.addEventListener('change', filtrar);
    filtrar();
  }

  function montar(raiz) {
    raiz.querySelectorAll('[data-nodo-color]').forEach(montarColor);
    raiz.querySelectorAll('[data-nodo-imagen]').forEach(montarImagen);
    raiz.querySelectorAll('[data-vista-link]').forEach(montarVista);
    raiz.querySelectorAll('[data-opciones-apariencia]').forEach(montarOpciones);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { montar(document); });
  } else {
    montar(document);
  }
})();
