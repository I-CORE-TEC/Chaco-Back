/* «¿Dónde vive?»: cuántas personas quedan en la casa elegida y con qué ocupación, antes de guardar.
   Repite la cuenta de `legajos.services.viviendas`; los umbrales llegan del servidor en el <form>. */
function nodoMudanza(destino) {
  return {
    destino,
    quedan: 1,
    porCuarto: '',
    tono: '',
    avance: 0,
    seMuda: false,
    calcular(form) {
      const elegida = form.querySelector('input[name="destino"]:checked');
      if (!elegida) return;
      const { persona, actual, critico, ajustado } = form.dataset;
      const marcados = [...form.querySelectorAll('input[name="convivientes"]')];
      const habitantes = new Set((elegida.dataset.habitantes || '').split(' ').filter(Boolean));
      // En la casa donde ya vive, el familiar desmarcado se va.
      if (elegida.value === actual) marcados.filter((c) => !c.checked).forEach((c) => habitantes.delete(c.value));
      marcados.filter((c) => c.checked).forEach((c) => habitantes.add(c.value));
      habitantes.add(persona);
      this.quedan = habitantes.size;
      this.seMuda = elegida.value !== actual && actual !== '';
      const cuartos = parseInt(form.elements.cuartos.value, 10);
      if (!(cuartos > 0)) {
        this.porCuarto = '';
        this.tono = '';
        return;
      }
      const razon = this.quedan / cuartos;
      this.tono = razon > Number(critico) ? 'danger' : razon > Number(ajustado) ? 'warning' : 'success';
      this.porCuarto = razon.toFixed(1).replace(/\.0$/, '').replace('.', ',');
      this.avance = Math.min(100, Math.round((razon / Number(critico)) * 100));
    },
  };
}
