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
        // Viaja en el POST para que, si el servidor rechaza, se sepa qué cantidades ya salieron de los tildes.
        var estado = raiz.querySelector('[data-convivientes-estado]');
        if (!url || !dni || !lista || !form || !estado) return;
        var pedido = 0;
        var ultimo = '';

        function sumar(casillero, cuanto) {
            var campo = casillero && form.elements[casillero];
            if (!campo) return;
            campo.value = Math.max(0, (parseInt(campo.value, 10) || 0) + cuanto);
        }

        function guardar() {
            var tildes = Array.prototype.map.call(lista.querySelectorAll('input'), function (tilde) {
                return tilde.checked ? '1' : '0';
            });
            estado.value = tildes.length ? ultimo + '|' + tildes.join('') : '';
        }

        function vaciar() {
            lista.querySelectorAll('input:checked').forEach(function (tilde) {
                sumar(tilde.dataset.casillero, -1);
            });
            lista.textContent = '';
            raiz.hidden = true;
            guardar();
        }

        // `sumado`: el tilde que ya está contado en el formulario (re-dibujado tras un rechazo).
        function fila(persona, sumado) {
            var etiqueta = document.createElement('label');
            etiqueta.className = 'flex items-center gap-3 text-sm text-body cursor-pointer';
            var tilde = document.createElement('input');
            tilde.type = 'checkbox';
            tilde.checked = sumado !== false;
            tilde.dataset.casillero = persona.casillero;
            tilde.addEventListener('change', function () {
                sumar(persona.casillero, tilde.checked ? 1 : -1);
                guardar();
            });
            var texto = document.createElement('span');
            texto.className = 'min-w-0 break-words';
            texto.textContent = persona.nombre + (persona.edad === null ? '' : ' · ' + persona.edad + ' años') +
                (persona.casillero ? '' : ' · sin casillero por edad o sexo: sumala a mano');
            etiqueta.appendChild(tilde);
            etiqueta.appendChild(texto);
            if (sumado === undefined) sumar(persona.casillero, 1);
            return etiqueta;
        }

        function pedir(valor, tildes) {
            var turno = ++pedido;
            if (valor.length < 7) return;
            fetch(url + '?dni=' + encodeURIComponent(valor), { credentials: 'same-origin' })
                .then(function (respuesta) { return respuesta.ok ? respuesta.json() : null; })
                .then(function (datos) {
                    if (turno !== pedido || !datos || !datos.personas.length) return;
                    datos.personas.forEach(function (persona, i) {
                        lista.appendChild(fila(persona, tildes === undefined ? undefined : tildes[i] === '1'));
                    });
                    raiz.hidden = false;
                    guardar();
                })
                .catch(function () { ultimo = ''; });
        }

        function buscar() {
            var valor = dni.value.trim();
            if (valor === ultimo) return;
            vaciar();
            ultimo = valor;
            pedir(valor);
        }

        var previo = estado.value.split('|');
        if (previo.length === 2 && previo[0] === dni.value.trim()) {
            ultimo = previo[0];
            pedir(previo[0], previo[1]);
        }
        dni.addEventListener('change', buscar);
    }

    document.querySelectorAll('[data-convivientes]').forEach(montar);
})();
