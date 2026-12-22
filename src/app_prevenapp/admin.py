from django.contrib import admin
from django.contrib.admin.helpers import ActionForm
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django import forms
from django.contrib import messages
from django.http import FileResponse, Http404
from django.urls import path, reverse
from django.utils.html import format_html

# IMPORTACIONES DE UNFOLD
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .professional_emails import notify_decision
from .models import *

# ==========================================
# 1. PERSONALIZACIÓN DEL USUARIO
# ==========================================
@admin.register(Usuario)
class UsuarioAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    
    list_display = ('username', 'nombres', 'apellidos', 'correo', 'rol', 'estado')
    list_filter = ('rol', 'estado', 'is_staff')
    search_fields = ('username', 'correo', 'nombres', 'apellidos')
    list_editable = ('rol', 'estado') 
    list_display_links = ('username',) 

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Información Adicional', {'fields': ('rol', 'nombres', 'apellidos', 'correo', 'fecha_nacimiento', 'telefono', 'edad', 'sexo', 'eps', 'rh', 'estado')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Información Adicional', {'fields': ('rol', 'nombres', 'apellidos', 'correo', 'estado')}),
    )

# ==========================================
# 2. PERSONALIZACIÓN DEL PROFESIONAL
# ==========================================
class ProfesionalActionForm(ActionForm):
    motivo_rechazo = forms.CharField(
        required=False,
        label='Motivo del rechazo (obligatorio para rechazar)',
        widget=forms.Textarea(
            attrs={
                'rows': 3,
                'placeholder': 'Explica por qué no se aprueba el registro.',
            }
        ),
    )


@admin.register(Profesional)
class ProfesionalAdmin(ModelAdmin):
    action_form = ProfesionalActionForm
    actions = ('aprobar_registros', 'rechazar_registros')
    list_display = ('usuario', 'especialidad', 'documento_identidad', 'estado')
    search_fields = ('usuario__nombres', 'usuario__apellidos', 'usuario__email', 'documento_identidad')
    list_filter = ('especialidad', 'estado')
    list_display_links = ('usuario',)
    readonly_fields = (
        'usuario_nombre',
        'usuario_correo',
        'usuario_fecha_nacimiento',
        'documento_frente_link',
        'documento_reverso_link',
        'documento_pdf_link',
        'archivo_credencial_link',
        'declaracion_aceptada',
        'fecha_declaracion',
        'estado',
        'motivo_rechazo',
    )
    fieldsets = (
        ('Datos personales', {
            'fields': (
                'usuario_nombre',
                'usuario_correo',
                'usuario_fecha_nacimiento',
                'tipo_documento',
                'documento_identidad',
                'documento_frente_link',
                'documento_reverso_link',
                'documento_pdf_link',
            ),
        }),
        ('Registro profesional', {
            'fields': (
                'especialidad',
                'credencial_profesional',
                'archivo_credencial_link',
                'declaracion_aceptada',
                'fecha_declaracion',
                'estado',
                'motivo_rechazo',
            ),
        }),
    )

    def get_urls(self):
        custom_urls = [
            path(
                '<path:object_id>/professional-document/<str:document_field>/',
                self.admin_site.admin_view(self.document_view),
                name='app_prevenapp_profesional_document',
            ),
        ]
        return custom_urls + super().get_urls()

    def document_view(self, request, object_id, document_field):
        document_fields = {
            'documento_frente',
            'documento_reverso',
            'documento_pdf',
            'archivo_credencial',
        }
        if document_field not in document_fields:
            raise Http404
        professional = self.get_object(request, object_id)
        document = getattr(professional, document_field, None) if professional else None
        if not document:
            raise Http404
        return FileResponse(document.open('rb'), as_attachment=True, filename=document.name.rsplit('/', 1)[-1])

    def _document_link(self, obj, document_field, label):
        if not getattr(obj, document_field):
            return 'No adjunto'
        url = reverse(
            'admin:app_prevenapp_profesional_document',
            args=(obj.pk, document_field),
        )
        return format_html('<a href="{}">{}</a>', url, label)

    @admin.display(description='Nombres y apellidos')
    def usuario_nombre(self, obj):
        return f'{obj.usuario.nombres} {obj.usuario.apellidos}'

    @admin.display(description='Correo electrónico')
    def usuario_correo(self, obj):
        return obj.usuario.email or obj.usuario.correo

    @admin.display(description='Fecha de nacimiento')
    def usuario_fecha_nacimiento(self, obj):
        return obj.usuario.fecha_nacimiento or 'No indicada'

    @admin.display(description='Frente de documento')
    def documento_frente_link(self, obj):
        return self._document_link(obj, 'documento_frente', 'Descargar frente')

    @admin.display(description='Reverso de documento')
    def documento_reverso_link(self, obj):
        return self._document_link(obj, 'documento_reverso', 'Descargar reverso')

    @admin.display(description='Documento PDF')
    def documento_pdf_link(self, obj):
        return self._document_link(obj, 'documento_pdf', 'Descargar documento')

    @admin.display(description='Credencial / certificado / diploma')
    def archivo_credencial_link(self, obj):
        return self._document_link(obj, 'archivo_credencial', 'Descargar credencial')

    @admin.action(description='Aprobar registros profesionales seleccionados')
    def aprobar_registros(self, request, queryset):
        pending = queryset.filter(estado='Pendiente').select_related('usuario')
        updated = 0
        mail_failures = 0
        for professional in pending:
            professional.estado = 'Activo'
            professional.motivo_rechazo = ''
            professional.save(update_fields=('estado', 'motivo_rechazo'))
            updated += 1
            mail_failures += not notify_decision(professional)
        self.message_user(request, f'{updated} registro(s) profesional(es) aprobado(s).', messages.SUCCESS)
        if mail_failures:
            self.message_user(
                request,
                f'No se pudo enviar el correo de aprobación a {mail_failures} profesional(es). '
                'Verifica EMAIL_HOST_USER, EMAIL_HOST_PASSWORD y la configuración SMTP del servidor.',
                messages.WARNING,
            )
        if not updated:
            self.message_user(request, 'No hay registros pendientes entre los seleccionados.', messages.WARNING)

    @admin.action(description='Rechazar registros profesionales seleccionados (indica el motivo abajo)')
    def rechazar_registros(self, request, queryset):
        reason = request.POST.get('motivo_rechazo', '').strip()
        if not reason:
            self.message_user(request, 'Escribe el motivo del rechazo en el campo del formulario de acciones.', messages.ERROR)
            return
        pending = queryset.filter(estado='Pendiente').select_related('usuario')
        updated = 0
        mail_failures = 0
        for professional in pending:
            professional.estado = 'Rechazado'
            professional.motivo_rechazo = reason
            professional.save(update_fields=('estado', 'motivo_rechazo'))
            updated += 1
            mail_failures += not notify_decision(professional)
        self.message_user(request, f'{updated} registro(s) profesional(es) rechazado(s).', messages.SUCCESS)
        if mail_failures:
            self.message_user(
                request,
                f'No se pudo enviar el correo de rechazo a {mail_failures} profesional(es). '
                'Verifica EMAIL_HOST_USER, EMAIL_HOST_PASSWORD y la configuración SMTP del servidor.',
                messages.WARNING,
            )
        if not updated:
            self.message_user(request, 'No hay registros pendientes entre los seleccionados.', messages.WARNING)

# ==========================================
# 3. PERSONALIZACIÓN DE TIPS (MODERACIÓN)
# ==========================================
@admin.register(Tip)
class TipAdmin(ModelAdmin):
    # Mostramos los datos clave para revisar el tip
    list_display = ('titulo', 'autor', 'categoria', 'estado', 'fecha_creacion')
    list_filter = ('estado', 'categoria')
    search_fields = ('titulo', 'contenido', 'autor__nombres', 'autor__apellidos')
    # 🔴 ESTO ES CLAVE: Permite cambiar el estado a "Aprobado" directamente desde la tabla
    list_editable = ('estado',) 
    list_display_links = ('titulo',)

# ==========================================
# 4. REGISTRO DEL RESTO DE MODELOS CON UNFOLD
# ==========================================
modelos_a_registrar = [
    Rol, Especialidad, Categoria, Actividad, ParticipacionActividad,
    Recurso, RecursoFavorito, Servicio, Chat, UsuarioChat,
    Mensaje, SalaChat, SalaParticipante, HistorialChatbot, ContactoEmergencia,
    HorarioProfesional, Inquietud, Reporte
    # (Tip ya está registrado arriba con su propia clase)
]

for modelo in modelos_a_registrar:
    admin.site.register(modelo, ModelAdmin)