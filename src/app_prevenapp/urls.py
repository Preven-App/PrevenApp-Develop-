from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from . import views

urlpatterns = [
    # Rutas Principales y Autenticación
    path('', views.landing_page, name='landing'),
    path('login/', views.login_view, name='login'),
    path('password-reset/', views.password_reset_request_view, name='password_reset_request'),
    path('password-reset/verify/', views.password_reset_verify_view, name='password_reset_verify'),
    path('password-reset/resend/', views.password_reset_resend_view, name='password_reset_resend'),
    path('password-reset/new-password/', views.password_reset_confirm_view, name='password_reset_confirm'),
    path('register/', views.register_view, name='register'),
    path('accounts/', include('allauth.urls')),
    path('explorar-anonimo/', views.explorar_anonimo, name='explorar_anonimo'),

    # Rutas de la Aplicación (Adolescentes y Público)
    path('servicios/', views.servicios_view, name='servicios'),
    path('estadisticas/', views.estadisticas, name='estadisticas'),
    path('registrar-tip/', views.registrar_tip, name='registrar_tip'),
    path('tips/', views.listar_tips_view, name='listar_tips'),
    path('citas/', views.citas_view, name='citas'),
    path('recursos/', views.recursos_view, name='recursos'),
    path('ajustes/', views.ajustes_view, name='ajustes'),
    path('salas/', views.salas_chat, name='salas_chat'),
    path('salas/<int:sala_id>/', views.salas_chat, name='detalle_sala_chat'),
    path('salas/<int:sala_id>/poll/', views.sala_chat_poll, name='sala_chat_poll'),
    path('salas/<int:sala_id>/adjunto/<int:mensaje_id>/', views.sala_chat_adjunto, name='sala_chat_adjunto'),
    path('usuario/salas/', views.salas_chat_usuario, name='salas_chat_usuario'),
    path('usuario/salas/<int:sala_id>/', views.salas_chat_usuario, name='detalle_sala_chat_usuario'),
    path('dashboard/usuario/', views.dashboard_usuario, name='dashboard_usuario'),
    path('chatbot/', views.chatbot_view, name='chatbot'),
    path('api/chatbot/', views.chatbot_api_view, name='chatbot_api'),
    path('dashboard/anonimo/', views.dashboard_anonimo, name='dashboard_anonimo'),

    # Rutas del Profesional (Dashboard)
    path('dashboard/profesional/', views.dashboard_profesional, name='dashboard_profesional'),
    path('dashboard/profesional/perfil/', views.perfil_profesional, name='perfil_profesional'),
    path('dashboard/profesional/reportes/', views.reportes_profesional, name='reportes_profesional'),
    path('dashboard/profesional/reportes/nuevo/', views.crear_reporte, name='crear_reporte'),
    path('dashboard/profesional/reportes/historial/<int:paciente_id>/', views.historial_paciente, name='historial_paciente'),
    path('dashboard/profesional/reportes/agendar/<int:paciente_id>/', views.agendar_cita_paciente, name='agendar_cita_paciente'),
    path('dashboard/profesional/recursos/', views.recursos_profesional, name='recursos_profesional'),

    # Horarios
    path('dashboard/profesional/horario/', views.configurar_horario, name='configurar_horario'),
    path('dashboard/profesional/mis-horarios/', views.ver_horarios, name='ver_horarios'),
    path('dashboard/profesional/horario/eliminar/<int:id>/', views.eliminar_horario, name='eliminar_horario'),

    # Rutas para administrar Tips (Profesional)
    path('dashboard/profesional/tips/', views.lista_tips, name='lista_tips'),
    path('dashboard/profesional/tips/crear/', views.crear_tip, name='crear_tip'),
    path('dashboard/profesional/tips/editar/<int:id>/', views.editar_tip, name='editar_tip'),
    path('dashboard/profesional/tips/eliminar/<int:id>/', views.eliminar_tip, name='eliminar_tip'),
    path('dashboard/profesional/citas/', views.citas_profesional, name='citas_profesional'),
    path('favorito/<int:recurso_id>/', views.toggle_favorito, name='toggle_favorito'),
    path('favorito-tip/<int:tip_id>/', views.toggle_favorito_tip, name='toggle_favorito_tip'),
    path('mis-favoritos/', views.mis_favoritos_view, name='mis_favoritos'),
    path('notificaciones/marcar-leidas/', views.marcar_notificaciones_leidas, name='marcar_notificaciones_leidas'),
    path('notificaciones/limpiar/', views.limpiar_notificaciones, name='limpiar_notificaciones'),
]

# Servir archivos multimedia en desarrollo
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)