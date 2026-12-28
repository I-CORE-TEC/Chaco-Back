/* NODO — páginas de 15 filas en las tablas que la vista entrega completas.
   Las listas grandes paginan en el servidor (components/_paginacion.html) y nunca llegan
   con más de 15 filas, así que este script no las toca. Sin JS la tabla se ve entera.
   Quedan afuera las tablas de carga (tienen campos), las que se reordenan arrastrando y
   las marcadas con `data-sin-paginar`. Una fila con `data-paginador-fijo` (totales) se ve
   en todas las páginas. */
(function () {
    'use strict';

    var POR_PAGINA = 15;
    var CAMPOS = 'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), select, textarea';
    var estados = new WeakMap();

    function excluida(tabla) {
        if (tabla.closest('[data-sin-paginar]')) return true;
        return Array.prototype.some.call(tabla.tBodies, function (cuerpo) {
            var arrastrable = Array.prototype.some.call(cuerpo.attributes, function (a) {
                return a.name.indexOf('data-sortable') === 0;
            });
            return arrastrable || cuerpo.querySelector(CAMPOS) !== null;
        });
    }

    function filasDe(tabla) {
        var filas = [];
        Array.prototype.forEach.call(tabla.tBodies, function (cuerpo) {
            Array.prototype.forEach.call(cuerpo.rows, function (fila) {
                if (!fila.hidden && !fila.classList.contains('hidden') && !fila.hasAttribute('data-paginador-fijo')) filas.push(fila);
            });
        });
        return filas;
    }

    /* La actual, sus vecinas y los extremos; `null` es un salto («…»). */
    function visibles(actual, total) {
        var lista = [];
        for (var n = 1; n <= total; n++) {
            if (n === 1 || n === total || Math.abs(n - actual) <= 1) lista.push(n);
            else if (lista[lista.length - 1] !== null) lista.push(null);
        }
        return lista;
    }

    function boton(contenido, etiqueta, clase, alTocar) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn-nodo ' + clase + ' btn-sm';
        b.innerHTML = contenido;
        if (etiqueta) b.setAttribute('aria-label', etiqueta);
        if (alTocar) b.addEventListener('click', alTocar);
        return b;
    }

    /* Sin `aria-label`: nodo-tooltips.js pondría un globo sobre un botón que ya muestra su número. */
    function rotulo(n) {
        return '<span class="sr-only">Página </span>' + n;
    }

    function cajaDe(tabla) {
        return tabla.closest('.overflow-x-auto') || tabla;
    }

    function quitarPie(estado) {
        if (estado.pie) { estado.pie.remove(); estado.pie = null; }
    }

    function crearPie(tabla) {
        var pie = document.createElement('nav');
        pie.className = 'nodo-paginador flex items-center justify-between gap-3 flex-wrap px-4 py-3 border-t border-light bg-secondary';
        pie.setAttribute('aria-label', 'Páginas de la tabla');
        var caja = cajaDe(tabla);
        caja.parentNode.insertBefore(pie, caja.nextSibling);
        return pie;
    }

    function dibujar(tabla) {
        var estado = estados.get(tabla);
        var filas = filasDe(tabla);
        var total = Math.max(1, Math.ceil(filas.length / POR_PAGINA));
        estado.pagina = Math.min(estado.pagina, total);
        var desde = (estado.pagina - 1) * POR_PAGINA;
        filas.forEach(function (fila, i) {
            var fuera = i < desde || i >= desde + POR_PAGINA;
            if (fila.classList.contains('nodo-fila-fuera') !== fuera) fila.classList.toggle('nodo-fila-fuera', fuera);
        });

        if (total === 1) {
            quitarPie(estado);
            return;
        }
        if (!estado.pie || !estado.pie.isConnected) estado.pie = crearPie(tabla);

        var cuenta = document.createElement('span');
        cuenta.className = 'text-xs text-body-subtle';
        cuenta.textContent = 'Página ' + estado.pagina + ' de ' + total + ' · ' + filas.length + ' registros';

        var botones = document.createElement('div');
        botones.className = 'flex items-center gap-2 flex-wrap';
        function ir(n) {
            return function () {
                estado.pagina = n;
                dibujar(tabla);
                var actual = estado.pie && estado.pie.querySelector('[aria-current]');
                if (actual) actual.focus();
            };
        }
        if (estado.pagina > 1) {
            botones.appendChild(boton('<i class="fas fa-chevron-left" aria-hidden="true"></i> Anterior',
                'Página anterior', 'btn-tertiary', ir(estado.pagina - 1)));
        }
        visibles(estado.pagina, total).forEach(function (n) {
            if (n === null) {
                var salto = document.createElement('span');
                salto.className = 'text-xs text-body-subtle';
                salto.setAttribute('aria-hidden', 'true');
                salto.textContent = '…';
                botones.appendChild(salto);
            } else if (n === estado.pagina) {
                var actual = boton(rotulo(n), '', 'btn-brand', null);
                actual.setAttribute('aria-current', 'page');
                botones.appendChild(actual);
            } else {
                botones.appendChild(boton(rotulo(n), '', 'btn-tertiary', ir(n)));
            }
        });
        if (estado.pagina < total) {
            botones.appendChild(boton('Siguiente <i class="fas fa-chevron-right" aria-hidden="true"></i>',
                'Página siguiente', 'btn-tertiary', ir(estado.pagina + 1)));
        }
        estado.pie.replaceChildren(cuenta, botones);
        /* La caja puede estar oculta por sí sola (gráfico/tabla, tarjetas en el celular). */
        estado.pie.hidden = window.getComputedStyle(cajaDe(tabla)).display === 'none';
    }

    function paginaInicial(tabla) {
        var i = filasDe(tabla).findIndex(function (fila) { return fila.hasAttribute('data-paginador-inicial'); });
        return i < 0 ? 1 : Math.floor(i / POR_PAGINA) + 1;
    }

    var seguidas = new Set();

    function barrer() {
        var raiz = document.querySelector('main') || document.body;
        /* Una tabla reemplazada (AJAX) se lleva su pie. */
        seguidas.forEach(function (tabla) {
            if (tabla.isConnected) return;
            quitarPie(estados.get(tabla));
            seguidas.delete(tabla);
        });
        raiz.querySelectorAll('table').forEach(function (tabla) {
            if (!estados.has(tabla)) {
                if (excluida(tabla) || filasDe(tabla).length <= POR_PAGINA) return;
                estados.set(tabla, { pagina: paginaInicial(tabla), pie: null });
            }
            seguidas.add(tabla);
            dibujar(tabla);
        });
    }

    var pendiente = false;
    function agendar() {
        if (pendiente) return;
        pendiente = true;
        window.requestAnimationFrame(function () {
            pendiente = false;
            barrer();
        });
    }

    function tieneTabla(nodo) {
        return nodo.nodeType === 1 && (nodo.nodeName === 'TABLE' || nodo.querySelector('table') !== null);
    }

    /* Solo lo que toca una tabla. Cualquier otro cambio (globos de ayuda, avisos, el propio
       pie) no redibuja: rehacer los botones bajo el puntero se comía el clic. */
    function tocaUnaTabla(cambio) {
        var nodo = cambio.target.nodeType === 1 ? cambio.target : cambio.target.parentElement;
        if (!nodo || nodo.closest('.nodo-paginador')) return false;
        if (nodo.closest('table')) return true;
        if (cambio.type === 'attributes') return tieneTabla(nodo);
        return Array.prototype.some.call(cambio.addedNodes, tieneTabla) ||
            Array.prototype.some.call(cambio.removedNodes, tieneTabla);
    }

    /* Filas que llegan o se ocultan después (AJAX, filtros en el cliente, Alpine). */
    function observar() {
        new MutationObserver(function (cambios) {
            if (cambios.some(tocaUnaTabla)) agendar();
        }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'class'] });
        window.addEventListener('resize', agendar);
        barrer();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', observar);
    } else {
        observar();
    }
})();
