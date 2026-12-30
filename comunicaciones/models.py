import uuid

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse


class Medio(models.Model):
    """Medio de difusión que usa el portal (los otros medios de la matriz quedan fuera)."""

    LANDING = "LANDING"
    CORREO = "CORREO"
    WHATSAPP = "WHATSAPP"
    TEAMS = "TEAMS"
    CODIGOS = [
        (LANDING, "Landing page (SharePoint)"),
        (CORREO, "Correo electrónico"),
        (WHATSAPP, "WhatsApp corporativo"),
        (TEAMS, "Microsoft Teams"),
    ]

    codigo = models.CharField(max_length=20, choices=CODIGOS, unique=True)
    nombre = models.CharField(max_length=60)
    nombre_corto = models.CharField(max_length=20)
    descripcion = models.CharField(max_length=160)
    automatico = models.BooleanField(default=True, help_text="Sale solo al lanzar o requiere un clic de la persona")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden"]
        verbose_name_plural = "medios"

    def __str__(self):
        return self.nombre


class Audiencia(models.TextChoices):
    GERENCIA = "GERENCIA", "Toda la gerencia"
    JEFATURAS = "JEFATURAS", "Solo jefaturas"
    GRUPO = "GRUPO", "Grupo de destinatarios"
    INDIVIDUAL = "INDIVIDUAL", "Individual"


class TipoComunicacion(models.Model):
    """Una fila de la Matriz de Comunicación GFAC-MAT-003."""

    ORGANIZACION = "ORG"
    SGC = "SGC"
    COLABORADORES = "COL"
    PROVEEDORES = "PRV"
    CLIENTES = "CLI"
    CATEGORIAS = [
        (ORGANIZACION, "Organización"),
        (SGC, "Sistema de Gestión de Calidad"),
        (COLABORADORES, "Colaboradores"),
        (PROVEEDORES, "Proveedores"),
        (CLIENTES, "Clientes"),
    ]
    ETIQUETA_CORTA = {ORGANIZACION: "Organización", SGC: "SGC", COLABORADORES: "Colaboradores",
                      PROVEEDORES: "Proveedores", CLIENTES: "Clientes"}

    clave = models.SlugField(max_length=40, blank=True, db_index=True,
                             help_text="Identificador fijo para actualizar la fila al importar la matriz")
    categoria = models.CharField(max_length=3, choices=CATEGORIAS)
    tema = models.CharField(max_length=100, unique=True, help_text="Nombre corto que usa el portal")
    tema_oficial = models.TextField(blank=True, help_text="Texto exacto de «Tema de comunicación» en la matriz")
    medios_matriz = models.CharField(max_length=60, blank=True,
                                     help_text="Números de los medios en la matriz, p. ej. 1, 3, 4, 6, 8 y 9")
    nombre_corto = models.CharField(max_length=60, help_text="Texto del botón en «Comunicar»")
    norma = models.CharField(max_length=40, blank=True)
    quien_comunica = models.CharField("¿Quién comunica?", max_length=200)
    cuando = models.CharField("¿Cuándo?", max_length=200)
    a_quien = models.CharField("¿A quién?", max_length=200)
    audiencia_sugerida = models.CharField(max_length=10, choices=Audiencia.choices, default=Audiencia.GERENCIA)
    medios = models.ManyToManyField(Medio, related_name="tipos", blank=True,
                                    help_text="Medios de la matriz que usa el portal. Sin medios = no va por el portal")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden"]
        verbose_name = "tipo de comunicación"
        verbose_name_plural = "matriz de comunicación"

    def __str__(self):
        return self.tema

    @property
    def etiqueta_categoria(self):
        return self.ETIQUETA_CORTA.get(self.categoria, self.categoria)

    @property
    def va_por_portal(self):
        return self.audiencia_sugerida != Audiencia.INDIVIDUAL and self.medios.exists()


class DatosMatriz(models.Model):
    """Cabecera de la matriz importada: código, versión, fecha, nota y el Excel original."""

    codigo = models.CharField(max_length=30, default="GFAC-MAT-003")
    version = models.CharField(max_length=20)
    fecha = models.DateField(null=True, blank=True)
    proceso = models.CharField(max_length=80, default="Facturación a Clientes")
    nota = models.TextField(blank=True)
    medios = models.JSONField(default=dict, help_text="Leyenda de medios: {número: nombre}")
    archivo = models.FileField(upload_to="matriz/", blank=True)
    importado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "datos de la matriz"
        verbose_name_plural = "datos de la matriz"

    def __str__(self):
        return f"{self.codigo} · versión {self.version}"

    @classmethod
    def vigente(cls):
        return cls.objects.order_by("-importado_en").first()


class PlantillaWhatsApp(models.Model):
    """Texto sugerido para difundir por WhatsApp. Un tipo puede tener varias (p. ej. auditorías)."""

    tipo = models.ForeignKey(TipoComunicacion, on_delete=models.CASCADE, related_name="plantillas")
    nombre = models.CharField(max_length=80)
    texto = models.TextField(help_text="Usa *texto* para negrita. Lo que va entre [corchetes] lo completa quien comunica.")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["tipo__orden", "orden"]
        verbose_name = "plantilla de WhatsApp"
        verbose_name_plural = "plantillas de WhatsApp"

    def __str__(self):
        return self.nombre


class Area(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    nombre_corto = models.CharField(max_length=40)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "área"

    def __str__(self):
        return self.nombre


class Destinatario(models.Model):
    """Persona de la gerencia que recibe las comunicaciones."""

    codigo = models.CharField("código (CC)", max_length=20, unique=True, null=True, blank=True,
                              help_text="Código de colaborador, p. ej. C28134. Se usa para reconocer su cuenta")
    nombre = models.CharField(max_length=120)
    cargo = models.CharField(max_length=120, blank=True)
    area = models.ForeignKey(Area, on_delete=models.PROTECT, related_name="personas")
    gerencia = models.CharField(max_length=120, default="Facturación a Clientes")
    direccion = models.CharField("dirección", max_length=120, default="Operaciones Comerciales")
    jefe = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="equipo",
                             verbose_name="jefatura", help_text="A quién reporta")
    correo = models.EmailField(unique=True, null=True, blank=True)
    es_jefatura = models.BooleanField(default=False, help_text="Recibe lo marcado como «Solo jefaturas»")
    ip = models.GenericIPAddressField("IP de su laptop", null=True, blank=True, unique=True,
                                      help_text="IP fija de su equipo: con ella el portal sabe quién abre cada comunicado")
    administra_portal = models.BooleanField(default=False,
                                            help_text="Desde su IP puede entrar a «Administrar matriz y personas»")
    activo = models.BooleanField(default=True)
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="destinatario", help_text="Para marcar «Lo vio» cuando entra al portal")

    class Meta:
        ordering = ["-es_jefatura", "nombre"]

    def __str__(self):
        return self.nombre

    @property
    def nombre_corto(self):
        """Primer nombre y primer apellido: «Alessandra Michelle Lopez Hernandez» -> «Alessandra Lopez»."""
        from .usuarios import partes_del_nombre
        nombre, apellido, _ = partes_del_nombre(self.nombre)
        return f"{nombre} {apellido}".strip()

    @property
    def rol_corto(self):
        """Puesto general a partir de la posición: Practicante, Analista, Coordinador, Jefe, Gerente…"""
        from .usuarios import puesto_general
        return puesto_general(self.cargo)

    def save(self, *args, **kwargs):
        # Vacío se guarda como nulo para que varias personas puedan no tener correo o código
        self.correo = self.correo or None
        self.ip = self.ip or None
        self.codigo = (self.codigo or "").strip().upper() or None
        super().save(*args, **kwargs)


class GrupoDestinatarios(models.Model):
    """Grupo reutilizable de colaboradores definido manualmente por una administradora."""

    nombre = models.CharField(max_length=80, unique=True)
    miembros = models.ManyToManyField(Destinatario, related_name="grupos_destinatarios")
    activo = models.BooleanField(default=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="grupos_creados"
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "grupo de destinatarios"
        verbose_name_plural = "grupos de destinatarios"

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        self.nombre = " ".join((self.nombre or "").split())
        super().save(*args, **kwargs)


class ComunicacionQuerySet(models.QuerySet):
    def vigentes(self):
        return self.filter(borrada_en__isnull=True)


class Comunicacion(models.Model):
    tipo = models.ForeignKey(TipoComunicacion, on_delete=models.PROTECT, related_name="comunicaciones")
    audiencia = models.CharField("para", max_length=10, choices=Audiencia.choices, default=Audiencia.GERENCIA)
    grupo_destinatarios = models.ForeignKey(
        GrupoDestinatarios, on_delete=models.PROTECT, related_name="comunicaciones", null=True, blank=True,
        verbose_name="grupo de destinatarios",
    )
    area = models.ForeignKey(Area, on_delete=models.PROTECT, related_name="comunicaciones", verbose_name="área que comunica")
    titulo = models.CharField("título", max_length=140)
    subtitulo = models.CharField("subtítulo", max_length=120, blank=True)
    mensaje = models.TextField()
    frase_motivadora = models.CharField(max_length=80, blank=True, help_text="Va en la franja roja del flyer")
    mensaje_whatsapp = models.TextField(blank=True, help_text="Texto que se deja listo para WhatsApp")
    flyer = models.FileField(upload_to="flyers/%Y/%m/", blank=True,
                             validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp", "gif"])])
    urgente = models.BooleanField(default=False)
    lanzado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    lanzado_por_nombre = models.CharField(max_length=120)
    visitante_autor = models.CharField(max_length=36, blank=True, help_text="Navegador de quien la lanzó: no suma vistas")
    fecha = models.DateTimeField("fecha de lanzamiento", auto_now_add=True)
    borrada_en = models.DateTimeField("borrada el", null=True, blank=True)
    borrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="borrada por",
    )

    objects = ComunicacionQuerySet.as_manager()

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "comunicación"
        verbose_name_plural = "comunicaciones"

    def __str__(self):
        return self.titulo

    def get_absolute_url(self):
        return reverse("comunicaciones:detalle", args=[self.pk])

    @property
    def solo_jefaturas(self):
        return self.audiencia == Audiencia.JEFATURAS

    @property
    def audiencia_texto(self):
        return self.grupo_destinatarios.nombre if self.grupo_destinatarios_id else self.get_audiencia_display()

    @property
    def medios_usados(self):
        return [e.medio for e in self.envios.all()]

    @property
    def medios_texto(self):
        return " y ".join(m.nombre_corto for m in self.medios_usados) if len(self.medios_usados) <= 2 \
            else ", ".join(m.nombre_corto for m in self.medios_usados[:-1]) + " y " + self.medios_usados[-1].nombre_corto

    @property
    def completa(self):
        envios = list(self.envios.all())
        return bool(envios) and all(e.estado == Envio.ENVIADO for e in envios)


class Envio(models.Model):
    """Un registro por medio: por dónde salió y cuándo."""

    PENDIENTE = "PENDIENTE"
    ENVIADO = "ENVIADO"
    ERROR = "ERROR"
    ESTADOS = [(PENDIENTE, "Pendiente"), (ENVIADO, "Enviado"), (ERROR, "Error")]

    comunicacion = models.ForeignKey(Comunicacion, on_delete=models.CASCADE, related_name="envios")
    medio = models.ForeignKey(Medio, on_delete=models.PROTECT)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE)
    fecha_envio = models.DateTimeField(null=True, blank=True)
    detalle = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["medio__orden"]
        unique_together = [("comunicacion", "medio")]
        verbose_name = "envío"

    def __str__(self):
        return f"{self.comunicacion} por {self.medio}"


class Recepcion(models.Model):
    """Quién la recibió y quién la vio. «Lo vio» se marca al abrir el comunicado en el portal."""

    comunicacion = models.ForeignKey(Comunicacion, on_delete=models.CASCADE, related_name="recepciones")
    destinatario = models.ForeignKey(Destinatario, on_delete=models.PROTECT, related_name="recepciones")
    recibio_por = models.CharField(max_length=20)
    recibido = models.BooleanField(default=False)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    visto_en = models.DateTimeField(null=True, blank=True)
    recordatorios = models.PositiveSmallIntegerField(default=0)
    ultimo_recordatorio = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-destinatario__es_jefatura", "destinatario__nombre"]
        unique_together = [("comunicacion", "destinatario")]
        verbose_name = "recepción"
        verbose_name_plural = "recepciones"

    def __str__(self):
        return f"{self.destinatario} · {self.comunicacion}"

    def get_enlace_seguimiento(self):
        return reverse("comunicaciones:abrir", args=[self.token])


class Visualizacion(models.Model):
    """Una fila por persona (navegador) que abrió el comunicado. Funciona sin inicio de sesión."""

    PORTAL = "PORTAL"
    CORREO = "CORREO"
    WHATSAPP = "WHATSAPP"
    LANDING = "LANDING"
    TEAMS = "TEAMS"
    ORIGENES = [(PORTAL, "Portal"), (CORREO, "Correo"), (WHATSAPP, "WhatsApp"), (LANDING, "Landing"),
                (TEAMS, "Teams")]

    comunicacion = models.ForeignKey(Comunicacion, on_delete=models.CASCADE, related_name="visualizaciones")
    visitante = models.CharField(max_length=36, help_text="Identificador anónimo del navegador (cookie)")
    ip = models.GenericIPAddressField(null=True, blank=True, help_text="IP desde la que se abrió")
    nombre = models.CharField(max_length=120, blank=True)
    destinatario = models.ForeignKey(Destinatario, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    origen = models.CharField(max_length=10, choices=ORIGENES, default=PORTAL, help_text="Por dónde llegó la primera vez")
    veces = models.PositiveIntegerField(default=1)
    abrio_flyer = models.BooleanField(default=False)
    primera = models.DateTimeField(auto_now_add=True)
    ultima = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-ultima"]
        unique_together = [("comunicacion", "visitante")]
        verbose_name = "visualización"
        verbose_name_plural = "visualizaciones"

    def __str__(self):
        return f"{self.nombre or 'Sin nombre'} · {self.comunicacion}"
