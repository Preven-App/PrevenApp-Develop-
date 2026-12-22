import logging
import smtplib

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.urls import reverse

from .models import Usuario


logger = logging.getLogger(__name__)


def _send(subject, message, recipients):
    recipients = sorted({recipient.strip() for recipient in recipients if recipient and recipient.strip()})
    if not recipients:
        logger.error('No se envió el correo "%s": la lista de destinatarios está vacía.', subject)
        return False
    try:
        sent = send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            recipients,
            fail_silently=False,
        )
    except (OSError, smtplib.SMTPException, ValueError, ImproperlyConfigured):
        logger.exception('No se pudo enviar el correo: %s', subject)
        return False
    if sent != len(recipients):
        logger.error(
            'Envío incompleto del correo "%s": se enviaron %s de %s mensajes.',
            subject,
            sent,
            len(recipients),
        )
        return False
    return True


def notify_registration(professional, request):
    user = professional.usuario
    identity_files = [
        file.name.rsplit('/', 1)[-1]
        for file in (
            professional.documento_pdf,
            professional.documento_frente,
            professional.documento_reverso,
        )
        if file
    ]
    credential_file = (
        professional.archivo_credencial.name.rsplit('/', 1)[-1]
        if professional.archivo_credencial
        else 'No adjunto'
    )
    admin_url = request.build_absolute_uri(
        reverse('admin:app_prevenapp_profesional_change', args=[professional.pk])
    )
    summary = (
        f'Nombres: {user.nombres}\n'
        f'Apellidos: {user.apellidos}\n'
        f'Tipo de documento: {professional.get_tipo_documento_display()}\n'
        f'Número de documento: {professional.documento_identidad}\n'
        f'Fecha de nacimiento: {user.fecha_nacimiento or "No indicada"}\n'
        f'Correo: {user.email}\n'
        f'Especialidad: {professional.especialidad.nombre}\n'
        f'Tarjeta profesional / ReTHUS: {professional.credencial_profesional or "No aplica"}\n'
        f'Documentos de identidad: {", ".join(identity_files)}\n'
        f'Credencial adjunta: {credential_file}\n'
        f'Declaración y términos aceptados: {"Sí" if professional.declaracion_aceptada else "No"}\n'
    )
    user_email = user.email or user.correo
    user_sent = _send(
        'PrevenApp: registro profesional recibido',
        (
            f'Hola {user.nombres},\n\n'
            'Recibimos tu registro profesional correctamente. Está pendiente de '
            'revisión por un administrador. Te enviaremos otro correo cuando se '
            'apruebe o si se rechaza.\n'
        ),
        [user_email],
    )
    admin_recipients = {
        email for _, email in settings.ADMINS if email
    }
    staff_emails = Usuario.objects.filter(
        is_active=True,
        is_staff=True,
    ).values_list('email', 'correo')
    admin_recipients.update(email or alternate_email for email, alternate_email in staff_emails if email or alternate_email)
    admin_recipients.discard(user_email)
    admin_sent = _send(
        'PrevenApp: nuevo registro profesional pendiente',
        f'Se recibió una solicitud de registro profesional:\n\n{summary}\nRevisar en: {admin_url}',
        sorted(admin_recipients),
    )
    return user_sent, admin_sent


def notify_decision(professional):
    user = professional.usuario
    recipient = user.email or user.correo
    if professional.estado == 'Activo':
        subject = 'PrevenApp: registro profesional aprobado'
        body = (
            f'Hola {user.nombres},\n\n'
            'Tu registro profesional fue aprobado. Ya puedes iniciar sesión como profesional.'
        )
    else:
        subject = 'PrevenApp: registro profesional rechazado'
        body = (
            f'Hola {user.nombres},\n\n'
            'Tu registro profesional no fue aprobado.\n'
            f'Motivo: {professional.motivo_rechazo}'
        )
    return _send(subject, body, [recipient])
