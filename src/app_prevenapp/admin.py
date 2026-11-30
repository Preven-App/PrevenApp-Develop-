from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

# IMPORTACIONES DE UNFOLD
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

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
        ('Información Adicional', {'fields': ('rol', 'nombres', 'apellidos', 'correo', 'telefono', 'edad', 'sexo', 'eps', 'rh', 'estado')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Información Adicional', {'fields': ('rol', 'nombres', 'apellidos', 'correo', 'estado')}),
    )

# ==========================================
# 2. PERSONALIZACIÓN DEL PROFESIONAL
# ==========================================
@admin.register(Profesional)
class ProfesionalAdmin(ModelAdmin): 
    list_display = ('usuario', 'especialidad', 'documento_identidad', 'estado')
    search_fields = ('usuario__nombres', 'usuario__apellidos', 'documento_identidad')
    list_filter = ('especialidad', 'estado')
    list_editable = ('estado',) 
    list_display_links = ('usuario',) 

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
    Mensaje, SalaChat, HistorialChatbot, ContactoEmergencia,
    HorarioProfesional, Inquietud, Reporte
    # (Tip ya está registrado arriba con su propia clase)
]

for modelo in modelos_a_registrar:
    admin.site.register(modelo, ModelAdmin)