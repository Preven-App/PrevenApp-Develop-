from .models import Notificacion

def notificaciones_context(request):
    if request.user.is_authenticated:
        # Contar las no leídas
        no_leidas = Notificacion.objects.filter(usuario=request.user, leida=False).count()
        # Obtener las últimas 5 para el menú
        recientes = Notificacion.objects.filter(usuario=request.user).order_by('-fecha_creacion')[:5]
        return {
            'notificaciones_no_leidas': no_leidas,
            'notificaciones_recientes': recientes
        }
    return {}