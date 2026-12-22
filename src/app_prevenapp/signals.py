# app_prevenapp/signals.py
import logging
import smtplib

from allauth.account.signals import user_logged_in
from django.contrib import messages
from django.dispatch import receiver
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.conf import settings


logger = logging.getLogger(__name__)


@receiver(user_logged_in)
def enviar_correo_login_google(sender, request, user, **kwargs):
    sociallogin = kwargs.get('sociallogin')
    if sociallogin and sociallogin.account.provider == 'google':
        recipient = user.email or user.correo
        if not recipient:
            logger.error(
                'No se envió la notificación de inicio de sesión Google: el usuario %s no tiene correo.',
                user.pk,
            )
            return

        asunto = 'Nuevo inicio de sesión en PrevenApp'
        mensaje = (
            f'Hola {user.nombres or user.username},\n\n'
            'Hemos detectado un nuevo inicio de sesión en tu cuenta de PrevenApp a través de Google.\n\n'
            'Si fuiste tú, puedes ignorar este mensaje. Si no reconoces esta actividad, '
            'te recomendamos cambiar tu contraseña de inmediato.\n\n'
            '¡Gracias por cuidar de tu bienestar!'
        )

        try:
            sent = send_mail(
                asunto,
                mensaje,
                settings.DEFAULT_FROM_EMAIL,
                [recipient],
                fail_silently=False,
            )
            if sent != 1:
                logger.error('No se envió la notificación de inicio de sesión Google para el usuario %s.', user.pk)
                messages.warning(
                    request,
                    'Iniciaste sesión, pero no pudimos enviar el correo de alerta. '
                    'Si no reconoces esta actividad, cambia tu contraseña.',
                )
        except (OSError, smtplib.SMTPException, ValueError, ImproperlyConfigured):
            logger.exception('Falló el correo de alerta de inicio de sesión Google para el usuario %s.', user.pk)
            messages.warning(
                request,
                'Iniciaste sesión, pero no pudimos enviar el correo de alerta. '
                'Si no reconoces esta actividad, cambia tu contraseña.',
            )