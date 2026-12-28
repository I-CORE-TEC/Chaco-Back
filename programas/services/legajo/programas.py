"""Los programas que aportan al legajo y la columna «Programas» del listado de ciudadanos."""

from .becas import AporteBecas
from .dispositivos import AporteDispositivos
from .emergencia import AporteEmergencia

PROGRAMAS = (AporteDispositivos, AporteBecas, AporteEmergencia)


def programas_por_ciudadano(ids, user):
    """``{ciudadano_id: ["Dispositivos", "Becas"]}``: una cantidad fija de consultas, sin importar cuántos ids haya."""

    ids = list(ids)
    programas = {pk: [] for pk in ids}
    if not ids:
        return programas
    for clase in PROGRAMAS:
        if clase.permitido(user):
            for pk in clase.ids_con_registros(ids, user):
                programas[pk].append(clase.nombre)
    return programas
