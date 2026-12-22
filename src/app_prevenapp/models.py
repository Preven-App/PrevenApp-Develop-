from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.conf import settings
from django.utils import timezone

from .storage import PrivateChatAttachmentStorage, PrivateProfessionalDocumentStorage
from .validators import validate_chat_attachment


PROFESSIONAL_SPECIALTIES = (
    ('Medicina general', 'Medicina general'),
    ('Enfermería', 'Enfermería'),
    ('Psicología', 'Psicología'),
    ('Ginecología y Obstetricia', 'Ginecología y Obstetricia'),
    ('Medicina Materno-Fetal', 'Medicina Materno-Fetal'),
    ('Perinatología', 'Perinatología'),
    ('Medicina Familiar', 'Medicina Familiar'),
    ('Neonatología', 'Neonatología'),
    ('Pediatría', 'Pediatría'),
    ('Medicina Reproductiva e Infertilidad', 'Medicina Reproductiva e Infertilidad'),
    ('Genética Médica', 'Genética Médica'),
    ('Enfermería Materno-Perinatal', 'Enfermería Materno-Perinatal'),
    ('Enfermería Neonatal', 'Enfermería Neonatal'),
    ('Odontología', 'Odontología'),
    ('Bacteriología', 'Bacteriología'),
    ('Fisioterapia', 'Fisioterapia'),
    ('Nutrición y Dietética', 'Nutrición y Dietética'),
    ('Terapia ocupacional', 'Terapia ocupacional'),
    ('Fonoaudiología', 'Fonoaudiología'),
    ('Optometría', 'Optometría'),
    ('Instrumentación quirúrgica', 'Instrumentación quirúrgica'),
    ('Terapia respiratoria', 'Terapia respiratoria'),
)

DOCUMENT_TYPES = (
    ('CC', 'Cédula de ciudadanía'),
    ('CE', 'Cédula de extranjería'),
    ('PA', 'Pasaporte'),
    ('PEP', 'Permiso especial de permanencia'),
    ('PPT', 'Permiso por protección temporal'),
)

# ==========================================
# 1. USUARIOS Y ROLES
# ==========================================

class Rol(models.Model):
    idRol = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=20, null=True, blank=True)

    def __str__(self):
        return self.nombre or f"Rol {self.idRol}"

class Usuario(AbstractUser):
    idUsuario = models.AutoField(primary_key=True)
    rol = models.ForeignKey(Rol, on_delete=models.PROTECT, db_column='Rol_idRol', null=True, blank=True)
    nombres = models.CharField(max_length=45, null=True, blank=True)
    apellidos = models.CharField(max_length=45, null=True, blank=True)
    correo = models.EmailField(max_length=100, null=True, blank=True)
    fecha_nacimiento = models.DateField(null=True, blank=True)
    telefono = models.CharField(max_length=20, null=True, blank=True)
    edad = models.IntegerField(null=True, blank=True)
    sexo = models.CharField(max_length=20, null=True, blank=True)
    eps = models.CharField(max_length=45, null=True, blank=True)
    rh = models.CharField(max_length=10, null=True, blank=True)
    foto_perfil = models.ImageField(upload_to='perfiles/', null=True, blank=True)

    ESTADOS_USUARIO = [
        ('Activo', 'Activo'),
        ('Inactivo', 'Inactivo'),
        ('Suspendido', 'Suspendido'),
    ]
    estado = models.CharField(max_length=20, choices=ESTADOS_USUARIO, default='Activo', null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.rol_id:
            try:
                rol_default = Rol.objects.get(nombre__iexact='Adolescente')
            except Rol.DoesNotExist:
                rol_default = Rol.objects.create(nombre='Adolescente')
            self.rol = rol_default
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.nombres} {self.apellidos} ({self.correo})"


class PasswordResetCode(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='password_reset_codes',
    )
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    is_used = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Código de recuperación para {self.user_id}"


class Especialidad(models.Model):
    idEspecialidad = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=50, null=True, blank=True)

    def __str__(self):
        return self.nombre or "Sin especialidad"

class Profesional(models.Model):
    idProfesional = models.AutoField(primary_key=True)
    usuario = models.OneToOneField(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')
    especialidad = models.ForeignKey(Especialidad, on_delete=models.PROTECT, db_column='Especialidad_idEspecialidad')
    tipo_documento = models.CharField(max_length=3, choices=DOCUMENT_TYPES, default='CC')
    documento_identidad = models.CharField(max_length=20)
    documento_frente = models.FileField(
        upload_to='identidad/',
        storage=PrivateProfessionalDocumentStorage(),
        null=True,
        blank=True,
    )
    documento_reverso = models.FileField(
        upload_to='identidad/',
        storage=PrivateProfessionalDocumentStorage(),
        null=True,
        blank=True,
    )
    documento_pdf = models.FileField(
        upload_to='identidad/',
        storage=PrivateProfessionalDocumentStorage(),
        null=True,
        blank=True,
    )
    credencial_profesional = models.CharField(max_length=50, blank=True)
    archivo_credencial = models.FileField(
        upload_to='credenciales/',
        storage=PrivateProfessionalDocumentStorage(),
        null=True,
        blank=True,
    )
    declaracion_aceptada = models.BooleanField(default=False)
    fecha_declaracion = models.DateTimeField(null=True, blank=True)

    ESTADOS = [
        ('Pendiente', 'Pendiente'),
        ('Activo', 'Activo'),
        ('Inactivo', 'Inactivo'),
        ('Rechazado', 'Rechazado'),
    ]
    estado = models.CharField(max_length=20, choices=ESTADOS, default='Pendiente', null=True, blank=True)
    motivo_rechazo = models.TextField(blank=True, default='')

    def __str__(self):
        return f"Profesional: {self.usuario.nombres} {self.usuario.apellidos}"

# ==========================================
# 2. CATEGORÍAS Y CONTENIDO
# ==========================================

class Categoria(models.Model):
    idCategoria = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=45, null=True, blank=True)

    def __str__(self):
        return self.nombre or "Sin categoría"

class Actividad(models.Model):
    idActividad = models.AutoField(primary_key=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, db_column='Categoria_idCategoria')
    nombre = models.CharField(max_length=100, null=True, blank=True)
    descripcion = models.TextField(null=True, blank=True)
    objetivos = models.TextField(null=True, blank=True)
    instrucciones = models.TextField(null=True, blank=True)
    nivel_dificultad = models.CharField(max_length=20, null=True, blank=True)
    recursos_multimedia = models.CharField(max_length=255, null=True, blank=True)
    frecuencia = models.CharField(max_length=45, null=True, blank=True)
    duracion = models.CharField(max_length=20, null=True, blank=True)
    fecha = models.DateField(null=True, blank=True)
    creado_por = models.IntegerField(null=True, blank=True)

class ParticipacionActividad(models.Model):
    idParticipacion_actividad = models.AutoField(primary_key=True)
    actividad = models.ForeignKey(Actividad, on_delete=models.CASCADE, db_column='Actividad_idActividad')
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')
    resultado = models.CharField(max_length=255, null=True, blank=True)
    fecha = models.DateTimeField(null=True, blank=True)

class Recurso(models.Model):
    idRecurso = models.AutoField(primary_key=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, db_column='Categoria_idCategoria')
    titulo = models.CharField(max_length=100, null=True, blank=True)
    descripcion = models.TextField(null=True, blank=True)
    tipo = models.CharField(max_length=45, null=True, blank=True)
    fecha = models.DateField(null=True, blank=True)
    creado_por = models.IntegerField(null=True, blank=True)

class RecursoFavorito(models.Model):
    idRecurso_Favorito = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')
    recurso = models.ForeignKey(Recurso, on_delete=models.CASCADE, db_column='Recurso_idRecurso')
    fecha_guardado = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('usuario', 'recurso')

class Tip(models.Model):
    ESTADOS = [
        ('Pendiente', 'Pendiente de aprobación'),
        ('Aprobado', 'Aprobado'),
        ('Rechazado', 'Rechazado'),
    ]

    idTip = models.AutoField(primary_key=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, db_column='Categoria_idCategoria', null=True, blank=True)
    autor = models.ForeignKey(Usuario, on_delete=models.CASCADE, null=True, blank=True)
    titulo = models.CharField(max_length=200)
    contenido = models.TextField() 
    archivo = models.FileField(upload_to='tips/', null=True, blank=True)
    fuente = models.CharField(max_length=100, null=True, blank=True)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='Pendiente')
    fecha_creacion = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    fecha = models.DateField(null=True, blank=True)
    def save(self, *args, **kwargs):
        # 1. Verificamos si el Tip ya existe en la base de datos
        is_new = self.pk is None
        estado_anterior = None
        
        if not is_new:
            # Buscamos cómo estaba el estado antes de guardar
            try:
                estado_anterior = Tip.objects.get(pk=self.pk).estado
            except Tip.DoesNotExist:
                pass

        # 2. Guardamos el Tip normalmente
        super().save(*args, **kwargs)

        # 3. Si el estado cambió a 'Aprobado', creamos las notificaciones
        if not is_new and estado_anterior != 'Aprobado' and self.estado == 'Aprobado':
            from .models import Usuario, Notificacion # Importación local para evitar ciclos
            
            adolescentes = Usuario.objects.filter(rol__nombre__iexact='Adolescente')
            notificaciones = [
                Notificacion(
                    usuario=adol,
                    titulo="Nuevo Consejo Disponible",
                    mensaje=f"El profesional {self.autor.nombres} ha publicado un nuevo tip: '{self.titulo}'.",
                    tipo='recurso',
                    url_destino='/recursos/'
                ) for adol in adolescentes
            ]
            Notificacion.objects.bulk_create(notificaciones)

            if self.autor_id and Profesional.objects.filter(usuario_id=self.autor_id).exists():
                Notificacion.objects.create(
                    usuario_id=self.autor_id,
                    titulo="Tip aprobado",
                    mensaje=f"Tu tip '{self.titulo}' fue aprobado y ya está disponible.",
                    tipo='recurso',
                    url_destino='/dashboard/profesional/tips/'
                )

    def __str__(self):
        return f"{self.titulo} ({self.estado})"
    def __str__(self):
        return f"{self.titulo} ({self.estado})"

class Servicio(models.Model):
    idServicio = models.AutoField(primary_key=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, db_column='Categoria_idCategoria')
    nombre = models.CharField(max_length=100, null=True, blank=True)
    descripcion = models.TextField(null=True, blank=True)
    tipo = models.CharField(max_length=45, null=True, blank=True)
    ubicacion = models.CharField(max_length=255, null=True, blank=True)
    horario = models.CharField(max_length=100, null=True, blank=True)
    contacto = models.CharField(max_length=100, null=True, blank=True)

# ==========================================
# 3. CHATS Y COMUNICACIÓN
# ==========================================

class Chat(models.Model):
    idChat = models.AutoField(primary_key=True)
    titulo = models.CharField(max_length=150, null=True, blank=True)
    tipo = models.CharField(max_length=20, null=True, blank=True)
    creado_por = models.IntegerField(null=True, blank=True)
    fecha = models.DateTimeField(null=True, blank=True)

class UsuarioChat(models.Model):
    idUsuario_chat = models.AutoField(primary_key=True)
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, db_column='Chat_idChat')
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')


class Mensaje(models.Model):
    idMensaje = models.AutoField(primary_key=True)
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, db_column='Chat_idChat')
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, db_column='Usuario_idUsuario')
    mensaje = models.TextField(null=True, blank=True)
    fecha = models.DateTimeField(null=True, blank=True)
    sala = models.ForeignKey(
        'SalaChat',
        on_delete=models.CASCADE,
        related_name='mensajes',
        null=True,
        blank=True,
    )
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='mensajes_sala_chat',
        null=True,
        blank=True,
    )
    contenido = models.TextField(blank=True, default='')
    archivo = models.FileField(
        upload_to='salas/',
        storage=PrivateChatAttachmentStorage(),
        validators=[validate_chat_attachment],
        null=True,
        blank=True,
    )
    fijado = models.BooleanField(default=False)
    eliminado = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

class SalaChat(models.Model):
    TEMAS = [
        ('sexualidad', 'Sexualidad'),
        ('cuidado', 'Cuidado'),
        ('embarazo', 'Embarazo'),
        ('nutricion', 'Nutrición'),
        ('salud_mental', 'Salud mental'),
        ('otro', 'Otro'),
    ]
    ESTADOS = [
        ('activa', 'Activa'),
        ('pausada', 'Pausada'),
        ('cerrada', 'Cerrada'),
    ]

    idSala_chat = models.AutoField(primary_key=True)
    profesional = models.ForeignKey(Profesional, on_delete=models.CASCADE, db_column='Profesional_idProfesional')
    creador = models.ForeignKey(
        Profesional,
        on_delete=models.CASCADE,
        related_name='salas_creadas',
    )
    nombre = models.CharField(max_length=100, blank=True, default='')
    tema = models.CharField(max_length=20, choices=TEMAS, default='otro')
    descripcion = models.TextField(null=True, blank=True)
    estado = models.CharField(max_length=10, choices=ESTADOS, default='activa')
    max_participantes = models.PositiveSmallIntegerField(
        default=25,
        validators=[MinValueValidator(2), MaxValueValidator(100)],
    )
    fecha = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    def save(self, *args, **kwargs):
        if not self.creador_id:
            self.creador_id = self.profesional_id
        valid_topics = {value for value, _ in self.TEMAS}
        if self.tema not in valid_topics:
            self.nombre = self.nombre or self.tema or 'Sala temática'
            self.tema = 'otro'
        self.estado = (self.estado or 'activa').lower()
        if self.estado not in {value for value, _ in self.ESTADOS}:
            self.estado = 'activa'
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre or self.get_tema_display()


class SalaParticipante(models.Model):
    ROLES = [
        ('profesional', 'Profesional'),
        ('moderador', 'Moderador'),
        ('miembro', 'Miembro'),
        ('solo_lectura', 'Solo lectura'),
    ]

    sala = models.ForeignKey(SalaChat, on_delete=models.CASCADE, related_name='participantes')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='participaciones_sala',
    )
    rol_en_sala = models.CharField(max_length=20, choices=ROLES, default='miembro')
    silenciado_hasta = models.DateTimeField(null=True, blank=True)
    expulsado = models.BooleanField(default=False)
    joined_at = models.DateTimeField(default=timezone.now)
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('sala', 'usuario'), name='unique_sala_participante'),
        ]

class HistorialChatbot(models.Model):
    idHistorial_chat = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')
    pregunta = models.TextField(null=True, blank=True)
    respuesta = models.TextField(null=True, blank=True)
    fecha = models.DateTimeField(null=True, blank=True)

# ==========================================
# 4. GESTIÓN DE CITAS, HORARIOS Y EMERGENCIAS
# ==========================================

class ContactoEmergencia(models.Model):
    idContacto_Emergencia = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')
    nombre = models.CharField(max_length=45, null=True, blank=True)
    telefono = models.CharField(max_length=20, null=True, blank=True)
    correo = models.EmailField(max_length=100, null=True, blank=True)

class Cita(models.Model):
    ESTADOS = [
        ('Pendiente', 'Pendiente'),
        ('Confirmada', 'Confirmada'),
        ('Cancelada', 'Cancelada'),
    ]

    idCita = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, db_column='Usuario_idUsuario', related_name='citas')
    profesional = models.ForeignKey(Profesional, on_delete=models.CASCADE, db_column='Profesional_idProfesional', null=True, blank=True)
    motivo = models.CharField(max_length=150, default='Consulta preventiva')
    fecha = models.DateField()
    hora = models.TimeField()
    notas = models.TextField(blank=True, null=True)
    motivo_cancelacion = models.CharField(max_length=500, blank=True, default='')
    estado = models.CharField(max_length=20, choices=ESTADOS, default='Pendiente')
    creada_en = models.DateTimeField(auto_now_add=True, null=True, blank=True)

    class Meta:
        ordering = ['fecha', 'hora']

    def __str__(self):
        return f"{self.motivo} - {self.fecha} {self.hora}"

class HorarioProfesional(models.Model):
    idHorario_Profesional = models.AutoField(primary_key=True)
    profesional = models.ForeignKey(Profesional, on_delete=models.CASCADE, db_column='Profesional_idProfesional')
    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_fin = models.DateField(null=True, blank=True)
    dias_semana = models.CharField(max_length=100, null=True, blank=True)
    hora_inicio = models.TimeField(null=True, blank=True)
    hora_fin = models.TimeField(null=True, blank=True)
    num_citas = models.IntegerField(null=True, blank=True)
    notificaciones_activas = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.dias_semana} - {self.profesional.usuario.nombres}"

# ==========================================
# 5. INQUIETUDES Y REPORTES
# ==========================================

class Inquietud(models.Model):
    idInquietud = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, db_column='Categoria_idCategoria')
    titulo = models.CharField(max_length=100, null=True, blank=True)
    descripcion = models.TextField(null=True, blank=True)
    fecha = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=20, default='Pendiente', null=True, blank=True)

class Reporte(models.Model):
    idReporte = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, db_column='Usuario_idUsuario')
    profesional = models.ForeignKey(Profesional, on_delete=models.PROTECT, db_column='Profesional_idProfesional')
    observaciones = models.TextField(null=True, blank=True)
    nivel_riesgo = models.CharField(max_length=45, null=True, blank=True)
    indicadores_seguimiento = models.TextField(null=True, blank=True)
    fecha = models.DateTimeField(null=True, blank=True)

class TipFavorito(models.Model):
    idTip_Favorito = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, db_column='Usuario_idUsuario')
    tip = models.ForeignKey(Tip, on_delete=models.CASCADE, db_column='Tip_idTip')
    fecha_guardado = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('usuario', 'tip') # Evita que un usuario guarde el mismo tip dos veces

    def __str__(self):
        return f"{self.usuario.username} - {self.tip.titulo}"
    
class Notificacion(models.Model):
    TIPOS = [
        ('cita', 'Cita'),
        ('chat', 'Chat'),
        ('recurso', 'Recurso'),
    ]
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='notificaciones')
    titulo = models.CharField(max_length=100)
    mensaje = models.TextField()
    tipo = models.CharField(max_length=20, choices=TIPOS)
    leida = models.BooleanField(default=False)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    url_destino = models.CharField(max_length=200, null=True, blank=True) # Para saber a dónde ir al hacer clic

    def __str__(self):
        return f"{self.usuario.username} - {self.titulo}"