/* NODO — «¿Quiénes se evacúan?» en «Nuevo caso» de Emergencia (Cambio 714)
 *
 * Mejora progresiva sobre `[data-convivientes]`. Al dejar el DNI del responsable pide quiénes viven en su casa y los
 * lista tildados; cada tilde suma uno en el campo de cantidad que dice el servidor (`menores_f` … `mayores_m`).
 * Solo suma y resta lo suyo: lo que se cargó a mano queda. Los textos del servidor se escriben con textContent.
 */
(function () {
    'use strict';

    function montar(raiz) {
        var url = raiz.getAttribute('data-convivientes-url');
        var dni = document.getElementById(raiz.getAttribute('data-convivientes-dni'));
        var lista = raiz.querySelector('[data-convivientes-lista]');
        var form = raiz.closest('form');
        if (!url || !dni || !lista || !form) return;
        var pedido = 0;
        var ultimo = '';

        function sumar(casillero, cuanto) {
            var campo = casillero && form.elements[casillero];
            if (!campo) return;
            campo.value = Math.max(0, (parseInt(campo.value, 10) || 0) + cuanto);
        }

        function vaciar() {
            lista.querySelectorAll('input:checked').forEach(function (tilde) {
                sumar(tilde.dataset.casillero, -1);
            });
            lista.textContent = '';
            raiz.hidden = true;
        }

        function fila(persona) {
            var etiqueta = document.createElement('label');
            etiqueta.className = 'flex items-center gap-3 text-sm text-body cursor-pointer';
            var tilde = document.createElement('input');
            tilde.type = 'checkbox';
            tilde.checked = true;
            tilde.dataset.casillero = persona.casillero;
            tilde.addEventListener('change', function () {
                sumar(persona.casillero, tilde.checked ? 1 : -1);
            });
            var texto = document.createElement('span');
            texto.className = 'min-w-0 break-words';
            texto.textContent = persona.nombre + (persona.edad === null ? '' : ' · ' + persona.edad + ' años') +
                (persona.casillero ? '' : ' · falta edad o sexo: sumala a mano');
            etiqueta.appendChild(tilde);
            etiqueta.appendChild(texto);
            sumar(persona.casillero, 1);
            return etiqueta;
        }

        function buscar() {
            var valor = dni.value.trim();
            if (valor === ultimo) return;
            ultimo = valor;
            var turno = ++pedido;
            vaciar();
            if (valor.length < 7) return;
            fetch(url + '?dni=' + encodeURIComponent(valor), { credentials: 'same-origin' })
                .then(function (respuesta) { return respuesta.ok ? respuesta.json() : null; })
                .then(function (datos) {
                    if (turno !== pedido || !datos || !datos.personas.length) return;
                    datos.personas.forEach(function (persona) { lista.appendChild(fila(persona)); });
                    raiz.hidden = false;
                })
                .catch(function () { ultimo = ''; });
        }

        dni.addEventListener('change', buscar);
    }

    document.querySelectorAll('[data-convivientes]').forEach(montar);
})();
