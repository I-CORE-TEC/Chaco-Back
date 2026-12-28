"""El contrato de lo que un programa muestra en el legajo del ciudadano."""

from core import rbac

#: Tope de hechos que cada aporte manda al Historial: la pantalla muestra los últimos, no la historia entera.
MAX_EVENTOS = 50


class AporteAlLegajo:
    """Una solapa del legajo. Se instancia por persona y por quien mira; ningún método consulta por fila.

    La ficha llama siempre a ``permitido`` y ``hay_registros``. ``filas_de_resumen``, ``contexto`` y ``eventos`` se
    llaman solo con las dos en verdadero y solo si la solapa abierta los necesita: lo que cuesta caro va ahí.
    """

    #: Clave de la solapa en ``?tab=``.
    id = ""
    nombre = ""
    #: Parcial con el contenido de la solapa.
    template = ""

    def __init__(self, ciudadano, user, aportes):
        self.ciudadano = ciudadano
        self.user = user
        #: Los aportes de la misma ficha, por id: Grupo familiar lee los casos que Becas ya trajo.
        self.aportes = aportes

    @classmethod
    def permitido(cls, user):
        """¿``user`` puede ver este aporte? El default falla cerrado sin usuario."""
        return user is not None and rbac.puede(user, "ciudadano.ver")

    def hay_registros(self):
        raise NotImplementedError

    @property
    def cantidad(self):
        """El número del badge de la solapa; ``0`` no dibuja badge."""
        return 0

    def filas_de_resumen(self):
        """Filas de «Programas y registros»: ``{"situacion", "tono", "detalle", "nota", "fecha"}``.

        En lugar de ``situacion`` y ``tono`` puede venir ``formulario``, un caso de Becas: su badge lo decide el
        parcial único de ese módulo.
        """
        return []

    def contexto(self, parametros):
        """Lo que necesita ``template``. ``parametros`` es el ``request.GET``."""
        return {}

    def eventos(self):
        """Hechos para el Historial: ``{"fecha": datetime, "titulo", "detalle", "tono"}``."""
        return []

    @classmethod
    def ids_con_registros(cls, ids, user):
        """De ``ids``, el conjunto de personas con registros en este programa. Solo para los programas."""
        raise NotImplementedError
