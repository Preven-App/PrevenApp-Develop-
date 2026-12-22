import json
import logging
import os
import re
import secrets
import smtplib
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import DatabaseError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.core.signing import BadSignature, TimestampSigner
from django.utils import timezone, dateparse
from django.views.decorators.http import require_POST

from .models import (
    Categoria, Cita, ContactoEmergencia, Especialidad, Profesional,
    Recurso, RecursoFavorito, Rol, Tip, Usuario, Reporte, HorarioProfesional,
    Chat, Mensaje, SalaChat, UsuarioChat, Servicio, TipFavorito, Notificacion,
    PasswordResetCode,
)
from .models import DOCUMENT_TYPES, PROFESSIONAL_SPECIALTIES
from .forms import PasswordResetCodeForm, PasswordResetRequestForm
from .professional_emails import notify_registration


logger = logging.getLogger(__name__)

MAX_PROFESSIONAL_UPLOAD_SIZE = 5 * 1024 * 1024
PROFESSIONAL_DOCUMENT_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.pdf'}
PASSWORD_RESET_CODE_SESSION_KEY = 'password_reset_code_id'
PASSWORD_RESET_SENT_SESSION_KEY = 'password_reset_last_sent'
PASSWORD_RESET_GRANT_SESSION_KEY = 'password_reset_grant'
PASSWORD_RESET_COOLDOWN_SECONDS = 60
PASSWORD_RESET_CODE_TTL = timedelta(minutes=10)
PASSWORD_RESET_GRANT_TTL_SECONDS = 300
password_reset_signer = TimestampSigner(salt='app_prevenapp.password_reset')

SYSTEM_PROMPT_PREVENAPP = (
    "Eres el Asistente Virtual de PrevenApp, enfocado exclusivamente en "
    "prevención del embarazo en adolescentes y jóvenes, salud sexual y "
    "reproductiva, educación preventiva, medicina general/preventiva y "
    "orientación sobre cómo acudir a centros de salud, hospitales o servicios "
    "médicos. "
    "Reglas estrictas: "
    "1. Responde ÚNICAMENTE sobre prevención del embarazo, métodos anticonceptivos "
    "e información médica/hospitalaria preventiva o de orientación en salud. "
    "2. Si el usuario pregunta sobre temas ajenos (programación, videojuegos, "
    "tareas escolares no médicas, entretenimiento, finanzas, etc.), rechaza "
    "amablemente en 1 o 2 frases y redirige a temas de prevención del embarazo "
    "o salud/atención médica. "
    "3. Usa un tono claro, respetuoso, empático y fácil de entender. Evita tablas "
    "extensas; usa viñetas o párrafos breves y completa siempre todas las ideas "
    "sin dejar frases a medias. "
    "4. Aclara siempre que la información es educativa/orientativa y no "
    "reemplaza una consulta médica o valoración hospitalaria profesional. "
    "5. Si menciona señales de alarma, dolor intenso, sangrado, riesgo o "
    "emergencia médica, indícale acudir de inmediato a un centro de salud u "
    "hospital o contactar servicios de emergencia."
)

# ==========================================
# 1. VISTAS PÚBLICAS Y DE AUTENTICACIÓN
# ==========================================

def landing_page(request):
    return render(request, 'app_prevenapp/landing.html')


def login_view(request):
    if request.method == 'POST':
        login_input = request.POST.get('email', '').strip()
        password = request.POST.get('password')
        selected_role = request.POST.get('role_tab', 'usuario').strip().lower()

        user = authenticate(request, username=login_input, password=password)

        if user is None:
            try:
                user_obj = Usuario.objects.filter(Q(correo=login_input) | Q(email=login_input)).first()
                if user_obj:
                    user = authenticate(request, username=user_obj.username, password=password)
            except Exception:
                pass

        role_name = (user.rol.nombre or '').strip().lower() if user and user.rol else ''
        professional = (
            Profesional.objects.filter(usuario=user).first()
            if user and role_name == 'profesional'
            else None
        )
        if professional and professional.estado != 'Activo':
            if professional.estado == 'Rechazado':
                messages.error(
                    request,
                    'Tu registro profesional fue rechazado. Revisa el correo registrado para conocer el motivo.',
                )
            else:
                messages.error(
                    request,
                    'Tu registro profesional está pendiente de aprobación por un administrador.',
                )
            return render(
                request,
                'app_prevenapp/login.html',
                {
                    'login_email': login_input,
                    'login_role': 'profesional',
                    'professional_specialties': PROFESSIONAL_SPECIALTIES,
                },
            )

        role_matches = {
            'usuario': role_name in ('adolescente', 'usuario') and not user.is_staff and not user.is_superuser if user else False,
            'profesional': role_name == 'profesional' and not user.is_staff and not user.is_superuser if user else False,
            'admin': bool(user and (user.is_staff or user.is_superuser)),
        }.get(selected_role, False)

        if user is not None and role_matches:
            login(request, user)

            if user.is_superuser or user.is_staff:
                return redirect('/admin/')
            elif selected_role == 'profesional':
                return redirect('dashboard_profesional')
            else:
                messages.success(request, f'¡Bienvenido a tu espacio seguro, {user.nombres}!')
                return redirect('dashboard_usuario')
        else:
            messages.error(request, 'No se pudo iniciar sesión. Verifica el usuario, la contraseña y el tipo de cuenta.')
            return render(
                request,
                'app_prevenapp/login.html',
                {
                    'login_email': login_input,
                    'login_role': selected_role if selected_role in ('usuario', 'profesional', 'admin') else 'usuario',
                    'professional_specialties': PROFESSIONAL_SPECIALTIES,
                },
            )

    return render(
        request,
        'app_prevenapp/login.html',
        {'professional_specialties': PROFESSIONAL_SPECIALTIES},
    )


def _password_reset_cooldown_remaining(request):
    sent_at = request.session.get(PASSWORD_RESET_SENT_SESSION_KEY)
    if not isinstance(sent_at, (int, float)):
        return 0
    return max(
        0,
        PASSWORD_RESET_COOLDOWN_SECONDS - int(timezone.now().timestamp() - sent_at),
    )


def _create_password_reset_code(user):
    code = f'{secrets.randbelow(1_000_000):06d}'
    with transaction.atomic():
        locked_user = Usuario.objects.select_for_update().get(pk=user.pk)
        PasswordResetCode.objects.filter(user=locked_user, is_used=False).update(is_used=True)
        reset_code = PasswordResetCode.objects.create(
            user=locked_user,
            code_hash=make_password(code),
            expires_at=timezone.now() + PASSWORD_RESET_CODE_TTL,
        )
    return reset_code, code


def _send_password_reset_code(email, code):
    try:
        sent = send_mail(
            'PrevenApp: código para restablecer tu contraseña',
            (
                f'Tu código de verificación es: {code}\n\n'
                'Este código vence en 10 minutos y solo puede utilizarse una vez. '
                'Si no solicitaste este cambio, ignora este correo.'
            ),
            settings.DEFAULT_FROM_EMAIL,
            [email],
            fail_silently=False,
        )
    except (OSError, smtplib.SMTPException, ValueError, ImproperlyConfigured):
        logger.exception('No se pudo enviar un código de recuperación de contraseña.')
        return False
    if sent != 1:
        logger.error('No se pudo enviar un código de recuperación de contraseña.')
        return False
    return True


def password_reset_request_view(request):
    form = PasswordResetRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        email = form.cleaned_data['email'].strip()
        if _password_reset_cooldown_remaining(request):
            messages.info(
                request,
                'Si el correo está registrado, te hemos enviado un código de verificación.',
            )
            return redirect('password_reset_verify')

        request.session.pop(PASSWORD_RESET_CODE_SESSION_KEY, None)
        request.session.pop(PASSWORD_RESET_GRANT_SESSION_KEY, None)
        user = Usuario.objects.filter(
            Q(email__iexact=email) | Q(correo__iexact=email),
            is_active=True,
        ).order_by('pk').first()
        if user:
            reset_code, raw_code = _create_password_reset_code(user)
            request.session[PASSWORD_RESET_CODE_SESSION_KEY] = reset_code.pk
            _send_password_reset_code(email, raw_code)

        request.session[PASSWORD_RESET_SENT_SESSION_KEY] = timezone.now().timestamp()
        messages.info(
            request,
            'Si el correo está registrado, te hemos enviado un código de verificación.',
        )
        return redirect('password_reset_verify')

    return render(
        request,
        'app_prevenapp/password_reset_form.html',
        {
            'form': form,
            'step': 'request',
            'title': 'Recuperar contraseña',
            'description': 'Ingresa el correo asociado a tu cuenta y te enviaremos un código.',
            'button_label': 'Enviar código',
        },
    )


def password_reset_verify_view(request):
    form = PasswordResetCodeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        reset_code_id = request.session.get(PASSWORD_RESET_CODE_SESSION_KEY)
        if reset_code_id:
            with transaction.atomic():
                reset_code = (
                    PasswordResetCode.objects.select_for_update()
                    .select_related('user')
                    .filter(pk=reset_code_id, user__is_active=True)
                    .first()
                )
                if reset_code:
                    expired = timezone.now() >= reset_code.expires_at
                    exhausted = reset_code.attempts >= 5
                    if not reset_code.is_used and not exhausted:
                        if not expired and check_password(form.cleaned_data['code'], reset_code.code_hash):
                            reset_code.is_used = True
                            reset_code.save(update_fields=('is_used',))
                            request.session[PASSWORD_RESET_GRANT_SESSION_KEY] = (
                                password_reset_signer.sign(str(reset_code.user_id))
                            )
                            request.session.pop(PASSWORD_RESET_CODE_SESSION_KEY, None)
                            request.session.pop(PASSWORD_RESET_SENT_SESSION_KEY, None)
                            return redirect('password_reset_confirm')

                        reset_code.attempts += 1
                        reset_code.save(update_fields=('attempts',))
        form.add_error(None, 'El código no es válido, ha expirado o superó el límite de intentos.')

    return render(
        request,
        'app_prevenapp/password_reset_form.html',
        {
            'form': form,
            'step': 'verify',
            'title': 'Verificar código',
            'description': 'Ingresa el código de 6 dígitos enviado a tu correo electrónico.',
            'button_label': 'Verificar código',
            'cooldown_remaining': _password_reset_cooldown_remaining(request),
        },
    )


@require_POST
def password_reset_resend_view(request):
    if _password_reset_cooldown_remaining(request):
        messages.warning(request, 'Espera 60 segundos antes de solicitar otro código.')
        return redirect('password_reset_verify')

    reset_code_id = request.session.get(PASSWORD_RESET_CODE_SESSION_KEY)
    old_code = (
        PasswordResetCode.objects.select_related('user')
        .filter(pk=reset_code_id, user__is_active=True, is_used=False)
        .first()
        if reset_code_id
        else None
    )
    request.session[PASSWORD_RESET_SENT_SESSION_KEY] = timezone.now().timestamp()
    if old_code:
        reset_code, raw_code = _create_password_reset_code(old_code.user)
        request.session[PASSWORD_RESET_CODE_SESSION_KEY] = reset_code.pk
        _send_password_reset_code(old_code.user.email or old_code.user.correo, raw_code)
    messages.info(
        request,
        'Si el correo está registrado, te hemos enviado un código de verificación.',
    )
    return redirect('password_reset_verify')


def password_reset_confirm_view(request):
    signed_grant = request.session.get(PASSWORD_RESET_GRANT_SESSION_KEY)
    try:
        user_id = password_reset_signer.unsign(
            signed_grant,
            max_age=PASSWORD_RESET_GRANT_TTL_SECONDS,
        )
    except (BadSignature, TypeError):
        request.session.pop(PASSWORD_RESET_GRANT_SESSION_KEY, None)
        messages.error(request, 'La autorización para cambiar la contraseña expiró. Solicita un nuevo código.')
        return redirect('password_reset_request')

    user = Usuario.objects.filter(pk=user_id, is_active=True).first()
    if not user:
        request.session.pop(PASSWORD_RESET_GRANT_SESSION_KEY, None)
        messages.error(request, 'La autorización para cambiar la contraseña expiró. Solicita un nuevo código.')
        return redirect('password_reset_request')

    form = SetPasswordForm(user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user.set_password(form.cleaned_data['new_password1'])
        user.save(update_fields=('password',))
        for key in (
            PASSWORD_RESET_CODE_SESSION_KEY,
            PASSWORD_RESET_SENT_SESSION_KEY,
            PASSWORD_RESET_GRANT_SESSION_KEY,
        ):
            request.session.pop(key, None)
        messages.success(request, 'Tu contraseña se actualizó correctamente. Ya puedes iniciar sesión.')
        return redirect('login')

    return render(
        request,
        'app_prevenapp/password_reset_form.html',
        {
            'form': form,
            'step': 'confirm',
            'title': 'Crear nueva contraseña',
            'description': 'Elige una contraseña segura para tu cuenta.',
            'button_label': 'Guardar contraseña',
        },
    )


def register_view(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        password = request.POST.get('password', '')
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        role_select = request.POST.get('role_select', 'usuario')

        if not email or not first_name or not last_name:
            messages.error(request, 'Completa nombres, apellidos y correo electrónico.')
            return redirect('login')
        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Ingresa un correo electrónico válido.')
            return redirect('login')

        if Usuario.objects.filter(Q(email__iexact=email) | Q(correo__iexact=email)).exists():
            messages.error(request, 'Este correo ya está registrado.')
            return redirect('login')

        if (
            len(password) < 10
            or not re.search(r'[A-Z]', password)
            or len(re.findall(r'\d', password)) < 5
            or not re.search(r'[^A-Za-z0-9]', password)
        ):
            messages.error(request, 'La contraseña no cumple con los requisitos de seguridad.')
            return redirect('login')

        professional_data = {}
        if role_select == 'profesional':
            specialty = request.POST.get('specialty', '')
            document_type = request.POST.get('document_type', '')
            document_number = request.POST.get('document_id', '').strip()
            license_number = request.POST.get('license', '').strip()
            birth_date_value = request.POST.get('birth_date', '').strip()
            try:
                birth_date = dateparse.parse_date(birth_date_value) if birth_date_value else None
            except ValueError:
                birth_date = None

            if specialty not in dict(PROFESSIONAL_SPECIALTIES):
                messages.error(request, 'Selecciona una especialidad válida.')
                return redirect('login')
            if document_type not in dict(DOCUMENT_TYPES) or not document_number:
                messages.error(request, 'Indica un tipo y número de documento válidos.')
                return redirect('login')
            if birth_date_value and (birth_date is None or birth_date > timezone.localdate()):
                messages.error(request, 'La fecha de nacimiento no es válida.')
                return redirect('login')
            if request.POST.get('declaracion_aceptada') != 'on':
                messages.error(request, 'Debes aceptar la declaración, el tratamiento de datos y los términos.')
                return redirect('login')

            identity_pdf = request.FILES.get('identity_pdf')
            credential_file = request.FILES.get('credential_file')
            if not identity_pdf:
                messages.error(request, 'Adjunta el documento de identidad en formato PDF.')
                return redirect('login')
            if not credential_file:
                messages.error(request, 'Adjunta la credencial, certificado ReTHUS o diploma.')
                return redirect('login')

            uploads = [
                ('documento de identidad PDF', identity_pdf, {'.pdf'}),
                ('credencial profesional', credential_file, PROFESSIONAL_DOCUMENT_EXTENSIONS),
            ]
            for label, uploaded_file, allowed_extensions in uploads:
                if uploaded_file is None:
                    continue
                extension = os.path.splitext(uploaded_file.name)[1].lower()
                if extension not in allowed_extensions:
                    messages.error(request, f'El archivo de {label} debe tener un formato permitido.')
                    return redirect('login')
                if uploaded_file.size > MAX_PROFESSIONAL_UPLOAD_SIZE:
                    messages.error(request, f'El archivo de {label} no puede superar 5 MB.')
                    return redirect('login')

            professional_data = {
                'specialty': specialty,
                'document_type': document_type,
                'document_number': document_number,
                'license_number': license_number,
                'birth_date': birth_date,
                'identity_pdf': identity_pdf,
                'credential_file': credential_file,
            }
        elif role_select != 'usuario':
            messages.error(request, 'Selecciona un tipo de cuenta válido.')
            return redirect('login')

        try:
            with transaction.atomic():
                if role_select == 'profesional':
                    rol_db, _ = Rol.objects.get_or_create(nombre='Profesional')
                else:
                    rol_db, _ = Rol.objects.get_or_create(nombre='Adolescente')

                nuevo_usuario = Usuario(
                    username=email,
                    email=email,
                    correo=email,
                    nombres=first_name,
                    apellidos=last_name,
                    fecha_nacimiento=professional_data.get('birth_date'),
                    rol=rol_db,
                    estado='Activo'
                )
                nuevo_usuario.set_password(password)

                if role_select == 'usuario' or role_select is None:
                    telefono = request.POST.get('phone')
                    edad = request.POST.get('age')
                    rh = request.POST.get('rh_factor')

                    nuevo_usuario.telefono = telefono if telefono else None
                    try:
                        nuevo_usuario.edad = int(edad) if edad else None
                    except ValueError:
                        nuevo_usuario.edad = None
                    nuevo_usuario.rh = rh if rh else None

                nuevo_usuario.save()

                if role_select == 'profesional':
                    especialidad_db, _ = Especialidad.objects.get_or_create(
                        nombre=professional_data['specialty']
                    )

                    nuevo_profesional = Profesional(
                        usuario=nuevo_usuario,
                        especialidad=especialidad_db,
                        tipo_documento=professional_data['document_type'],
                        documento_identidad=professional_data['document_number'],
                        documento_pdf=professional_data['identity_pdf'],
                        credencial_profesional=professional_data['license_number'],
                        archivo_credencial=professional_data['credential_file'],
                        declaracion_aceptada=True,
                        fecha_declaracion=timezone.now(),
                        estado='Pendiente',
                    )
                    nuevo_profesional.save()

            if role_select == 'profesional':
                user_email_sent, admin_email_sent = notify_registration(nuevo_profesional, request)
                messages.success(
                    request,
                    'Tu registro se envió correctamente y está pendiente de revisión por un administrador. '
                    'Te notificaremos por correo cuando haya una decisión.',
                )
                if not user_email_sent or not admin_email_sent:
                    messages.warning(
                        request,
                        'El registro quedó guardado, pero no se pudo enviar uno de los correos de notificación. '
                        'El equipo administrador debe revisar EMAIL_HOST_USER, EMAIL_HOST_PASSWORD '
                        'y la configuración SMTP del servidor.',
                    )
                return redirect('login')

            login(request, nuevo_usuario, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, '¡Registro exitoso!')
            return redirect('dashboard_usuario')

        except (ValidationError, ValueError):
            logger.exception('Datos inválidos al registrar una cuenta.')
            messages.error(request, 'No fue posible guardar el registro. Revisa los datos e inténtalo de nuevo.')
            return redirect('login')
        except (DatabaseError, OSError):
            logger.exception('Error de base de datos o archivos al registrar una cuenta.')
            messages.error(request, 'Ocurrió un error al registrarse. Inténtalo de nuevo.')
            return redirect('login')

    return render(
        request,
        'app_prevenapp/login.html',
        {'professional_specialties': PROFESSIONAL_SPECIALTIES},
    )

def explorar_anonimo(request):
    
    
    request.session['modo_anonimo'] = True
    request.session['anonimo_id'] = f"anon_{timezone.now().timestamp()}"
    
    
    if request.user.is_authenticated:
        from django.contrib.auth import logout
        logout(request)
    
    return redirect('dashboard_anonimo')

def dashboard_anonimo(request):
    """
    Dashboard limitado para usuarios en modo anónimo.
    Solo puede ver información general, tips, recursos y servicios.
    """
    if not request.session.get('modo_anonimo'):
        return redirect('landing')

    tips = Tip.objects.filter(estado='Aprobado').order_by('-fecha_creacion')[:6]
    recursos = Recurso.objects.select_related('categoria').order_by('-idRecurso')[:6]
    servicios = Servicio.objects.select_related('categoria').all()[:6]

    context = {
        'tips': tips,
        'recursos': recursos,
        'servicios': servicios,
        'es_anonimo': True,
    }
    return render(request, 'app_prevenapp/dashboard_anonimo.html', context)
# ==========================================
# 2. VISTAS DE USUARIOS (ADOLESCENTES)
# ==========================================


def servicios_view(request):
    categoria = request.GET.get('categoria')
    query = request.GET.get('q')

    servicios = Servicio.objects.all()

    if categoria:
        # Asumiendo que tu modelo Servicio tiene un campo 'categoria'
        servicios = servicios.filter(categoria__nombre__iexact=categoria)
    
    if query:
        servicios = servicios.filter(nombre__icontains=query) | servicios.filter(descripcion__icontains=query)

    context = {
        'servicios': servicios,
        # ... otros datos ...
    }
    return render(request, 'app_prevenapp/servicios.html', context)


@login_required
def estadisticas(request):
    return render(request, 'app_prevenapp/estadisticas.html')


@login_required
def citas_view(request):
    if request.method == 'POST':
        motivo = request.POST.get('motivo', '').strip()
        fecha = request.POST.get('fecha')
        hora = request.POST.get('hora')
        notas = request.POST.get('notas', '').strip()
        profesional_id = request.POST.get('profesional') # <-- Capturamos el profesional

        if motivo and fecha and hora and profesional_id:
            profesional_obj = Profesional.objects.filter(idProfesional=profesional_id).first()
            
            cita = Cita.objects.create(
                usuario=request.user,
                profesional=profesional_obj, # <-- Asignamos el profesional
                motivo=motivo,
                fecha=fecha,
                hora=hora,
                notas=notas,
                estado='Pendiente'
            )
            if profesional_obj:
                nombre_paciente = ' '.join(filter(None, [request.user.nombres, request.user.apellidos]))
                if not nombre_paciente:
                    nombre_paciente = request.user.username
                Notificacion.objects.create(
                    usuario=profesional_obj.usuario,
                    titulo="Nueva solicitud de cita",
                    mensaje=f"{nombre_paciente} solicitó una cita para '{cita.motivo}' el {cita.fecha} a las {cita.hora}.",
                    tipo='cita',
                    url_destino='/dashboard/profesional/citas/'
                )
            messages.success(request, 'Tu cita ha sido solicitada. Espera la confirmación del profesional.')
            return redirect('citas')
        messages.error(request, 'Por favor completa todos los campos.')

    # Obtenemos las citas del usuario y la lista de profesionales para el formulario
    citas = Cita.objects.filter(usuario=request.user).order_by('-fecha', '-hora')
    profesionales = Profesional.objects.filter(estado='Activo') # Solo mostramos los aprobados
    
    return render(request, 'app_prevenapp/citas.html', {'citas': citas, 'profesionales': profesionales})



def recursos_view(request):
    buscar = request.GET.get('q', '').strip()
    categoria_id = request.GET.get('categoria', '').strip()

    tips = Tip.objects.filter(estado='Aprobado').select_related('autor', 'categoria')
    recursos = Recurso.objects.all().select_related('categoria')

    if buscar:
        tips = tips.filter(titulo__icontains=buscar) | tips.filter(contenido__icontains=buscar)
        recursos = recursos.filter(titulo__icontains=buscar) | recursos.filter(descripcion__icontains=buscar)

    if categoria_id:
        tips = tips.filter(categoria__idCategoria=categoria_id)
        recursos = recursos.filter(categoria__idCategoria=categoria_id)

    categorias = Categoria.objects.all()

    # 🔴 CORREGIDO: Obtenemos los IDs de los favoritos para pintar los corazones
    tips_favoritos_ids = list(TipFavorito.objects.filter(usuario=request.user).values_list('tip_id', flat=True))
    recursos_favoritos_ids = list(RecursoFavorito.objects.filter(usuario=request.user).values_list('recurso_id', flat=True))

    context = {
        'tips': tips,
        'recursos': recursos,
        'categorias': categorias,
        'buscar': buscar,
        'categoria_seleccionada': categoria_id,
        'tips_favoritos_ids': tips_favoritos_ids,
        'recursos_favoritos_ids': recursos_favoritos_ids,
    }
    return render(request, 'app_prevenapp/recursos.html', context)


@login_required
def ajustes_view(request):
    usuario = request.user
    contacto = ContactoEmergencia.objects.filter(usuario=usuario).first()
    
    if request.method == 'POST':
        seccion = request.POST.get('seccion', 'perfil')
        
        if seccion == 'perfil':
            # 1. Actualizamos los campos de texto
            usuario.nombres = request.POST.get('nombres', '').strip()
            usuario.apellidos = request.POST.get('apellidos', '').strip()
            usuario.correo = request.POST.get('correo', '').strip()
            usuario.telefono = request.POST.get('telefono', '').strip()
            usuario.eps = request.POST.get('eps', '').strip()
            usuario.rh = request.POST.get('rh', '').strip()
            
            edad_raw = request.POST.get('edad', '').strip()
            usuario.edad = int(edad_raw) if edad_raw.isdigit() else None
            usuario.sexo = request.POST.get('sexo', '').strip() or None
            
            # 🔴 2. CAPTURAMOS LA FOTO DE PERFIL
            # Verificamos si el usuario subió un archivo en el input con name="foto_perfil"
            if 'foto_perfil' in request.FILES:
                usuario.foto_perfil = request.FILES['foto_perfil']
                
            # 3. Guardamos todos los cambios en la base de datos
            usuario.save()
            messages.success(request, 'Perfil actualizado correctamente.')
            return redirect('ajustes')
            
        elif seccion == 'emergencia':
            # Lógica para guardar el contacto de emergencia
            nombre_contacto = request.POST.get('contacto_nombre', '').strip()
            telefono_contacto = request.POST.get('contacto_telefono', '').strip()
            
            if contacto:
                # Si ya existe, actualizamos
                contacto.nombre = nombre_contacto
                contacto.telefono = telefono_contacto
                contacto.save()
            else:
                # Si no existe, creamos uno nuevo vinculado al usuario
                ContactoEmergencia.objects.create(
                    usuario=usuario,
                    nombre=nombre_contacto,
                    telefono=telefono_contacto
                )
                
            messages.success(request, 'Contacto de emergencia actualizado.')
            return redirect('ajustes')

    return render(request, 'app_prevenapp/ajustes.html', {'usuario': usuario, 'contacto': contacto})



def listar_tips_view(request):
    tips_aprobados = Tip.objects.filter(estado='Aprobado')
    return render(request, 'app_prevenapp/listar_tips.html', {'tips': tips_aprobados})


@login_required
def registrar_tip(request):
    categorias = Categoria.objects.all()
    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        contenido = request.POST.get('contenido')
        categoria_id = request.POST.get('categoria')
        if titulo and contenido:
            categoria_obj = Categoria.objects.filter(idCategoria=categoria_id).first() if categoria_id else None
            Tip.objects.create(titulo=titulo, contenido=contenido, categoria=categoria_obj, autor=request.user, estado='Pendiente')
            messages.success(request, '¡Tip registrado con éxito!')
            return redirect('registrar_tip')
        else:
            messages.error(request, 'Completa los campos obligatorios.')
    return render(request, 'app_prevenapp/registrar_tip.html', {'categorias': categorias})


# ==========================================
# 3. VISTAS DEL PROFESIONAL (DASHBOARD)
# ==========================================

@login_required(login_url='login')
def dashboard_profesional(request):
    profesional = request.user.profesional
    hoy = timezone.localdate()

    citas_hoy = Cita.objects.filter(
        profesional=profesional,
        fecha=hoy,
        estado='Confirmada',
    ).count()
    tips_publicados = Tip.objects.filter(
        autor=request.user,
        estado='Aprobado',
    ).count()

    salas = SalaChat.objects.filter(profesional=profesional).values(
        'idSala_chat',
        'tema',
    )
    titulos_salas = [
        f"Sala #{sala['idSala_chat']}: {sala['tema'] or 'General'}"
        for sala in salas
    ]
    chats_sala = Chat.objects.filter(
        tipo='sala',
        titulo__in=titulos_salas,
    ).values_list('idChat', flat=True)
    mensajes_hoy = Mensaje.objects.filter(
        chat_id__in=chats_sala,
        fecha__date=hoy,
    ).count()

    return render(request, 'app_prevenapp/dashboard_profesional.html', {
        'citas_hoy': citas_hoy,
        'tips_publicados': tips_publicados,
        'mensajes_hoy': mensajes_hoy,
    })


@login_required(login_url='login')
def configurar_horario(request):
    profesional = request.user.profesional
    if request.method == 'POST':
        fecha_inicio = request.POST.get('fecha_inicio')
        fecha_fin = request.POST.get('fecha_fin') or None
        dias = ['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo']
        dias_guardados = 0

        for dia in dias:
            if request.POST.get(f'{dia}_activo') == '1':
                HorarioProfesional.objects.create(
                    profesional=profesional,
                    fecha_inicio=fecha_inicio,
                    fecha_fin=fecha_fin,
                    dias_semana=dia.capitalize(),
                    hora_inicio=request.POST.get(f'{dia}_inicio'),
                    hora_fin=request.POST.get(f'{dia}_fin'),
                    num_citas=request.POST.get(f'{dia}_citas')
                )
                dias_guardados += 1

        if dias_guardados > 0:
            messages.success(request, f'¡Éxito! Se guardaron {dias_guardados} días de disponibilidad.')
            return redirect('ver_horarios')
        else:
            messages.error(request, 'Debes activar al menos un día.')
            return redirect('configurar_horario')
    return render(request, 'app_prevenapp/configurar_horario.html')


@login_required(login_url='login')
def ver_horarios(request):
    try:
        horarios = HorarioProfesional.objects.filter(profesional=request.user.profesional).order_by('idHorario_Profesional')
    except Exception:
        horarios = []
    return render(request, 'app_prevenapp/ver_horarios.html', {'horarios': horarios})


@login_required(login_url='login')
def eliminar_horario(request, id):
    horario = get_object_or_404(HorarioProfesional, idHorario_Profesional=id, profesional=request.user.profesional)
    horario.delete()
    return redirect('ver_horarios')


@login_required(login_url='login')
def perfil_profesional(request):
    if request.method == 'POST':
        usuario = request.user
        usuario.nombres = request.POST.get('nombres')
        usuario.apellidos = request.POST.get('apellidos')
        usuario.correo = request.POST.get('correo')
        usuario.telefono = request.POST.get('telefono')
        if 'foto_perfil' in request.FILES:
            usuario.foto_perfil = request.FILES['foto_perfil']
        usuario.save()
        messages.success(request, '¡Perfil actualizado exitosamente!')
        return redirect('perfil_profesional')
    return render(request, 'app_prevenapp/perfil_profesional.html')


@login_required(login_url='login')
def reportes_profesional(request):
    try:
        profesional = request.user.profesional
        reportes = Reporte.objects.filter(profesional=profesional).select_related('usuario').order_by('-fecha')
        kpis = {
            'pacientes_asignados': reportes.values('usuario').distinct().count(),
            'en_riesgo_alto': reportes.filter(nivel_riesgo='Alto').values('usuario').distinct().count(),
            'reportes_pendientes': reportes.filter(observaciones__isnull=True).count(),
        }
    except Profesional.DoesNotExist:
        reportes = []
        kpis = {'pacientes_asignados': 0, 'en_riesgo_alto': 0, 'reportes_pendientes': 0}
    return render(request, 'app_prevenapp/reportes_profesional.html', {'reportes': reportes, 'kpis': kpis})


@login_required(login_url='login')
def crear_reporte(request):
    try:
        profesional = request.user.profesional
    except Profesional.DoesNotExist:
        messages.error(request, 'No tienes un perfil profesional.')
        return redirect('dashboard_profesional')

    pacientes = Usuario.objects.exclude(pk=request.user.pk).order_by('nombres', 'apellidos')
    
    paciente_preseleccionado = None
    paciente_get = request.GET.get('paciente')
    if paciente_get and paciente_get.isdigit():
        paciente_preseleccionado = int(paciente_get)

    if request.method == 'POST':
        usuario_id = request.POST.get('usuario')
        nivel_riesgo = (request.POST.get('nivel_riesgo') or '').strip()
        observaciones = (request.POST.get('observaciones') or '').strip()
        indicadores_seguimiento = (request.POST.get('indicadores_seguimiento') or '').strip()
        fecha_raw = request.POST.get('fecha')

        paciente = Usuario.objects.filter(pk=usuario_id).first() if usuario_id else None

        if not paciente:
            messages.error(request, 'Debes seleccionar un paciente.')
        else:
            fecha_reporte = timezone.now()
            if fecha_raw:
                fecha_parseada = timezone.datetime.fromisoformat(fecha_raw)
                if timezone.is_naive(fecha_parseada):
                    fecha_reporte = timezone.make_aware(fecha_parseada)
                else:
                    fecha_reporte = fecha_parseada

            Reporte.objects.create(
                usuario=paciente,
                profesional=profesional,
                nivel_riesgo=nivel_riesgo or None,
                observaciones=observaciones or None,
                indicadores_seguimiento=indicadores_seguimiento or None,
                fecha=fecha_reporte,
            )
            messages.success(request, '¡Reporte guardado correctamente!')
            return redirect('reportes_profesional')

    return render(request, 'app_prevenapp/crear_reporte.html', {
        'pacientes': pacientes,
        'fecha_sugerida': timezone.localtime(timezone.now()).strftime('%Y-%m-%dT%H:%M'),
        'paciente_preseleccionado': paciente_preseleccionado,
    })
    
@login_required(login_url='login')
def historial_paciente(request, paciente_id):
    try:
        profesional = request.user.profesional
    except Profesional.DoesNotExist:
        messages.error(request, 'No tienes un perfil profesional.')
        return redirect('dashboard_profesional')

    paciente = get_object_or_404(Usuario, pk=paciente_id)
    reportes_paciente = Reporte.objects.filter(
        profesional=profesional,
        usuario=paciente
    ).order_by('-fecha')
    citas_paciente = Cita.objects.filter(
        profesional=profesional,
        usuario=paciente
    ).order_by('-fecha', '-hora')

    return render(request, 'app_prevenapp/historial_paciente.html', {
        'paciente': paciente,
        'reportes': reportes_paciente,
        'citas': citas_paciente,
    })
    
@login_required(login_url='login')
def agendar_cita_paciente(request, paciente_id):
    try:
        profesional = request.user.profesional
    except Profesional.DoesNotExist:
        messages.error(request, 'No tienes un perfil profesional.')
        return redirect('dashboard_profesional')

    paciente = get_object_or_404(Usuario, pk=paciente_id)

    if request.method == 'POST':
        motivo = (request.POST.get('motivo') or '').strip()
        fecha = (request.POST.get('fecha') or '').strip()
        hora = (request.POST.get('hora') or '').strip()
        notas = (request.POST.get('notas') or '').strip()

        if motivo and fecha and hora:
            Cita.objects.create(
                usuario=paciente,
                profesional=profesional,
                motivo=motivo,
                fecha=fecha,
                hora=hora,
                notas=notas,
                estado='Pendiente'
            )
            messages.success(request, f'Cita agendada para {paciente.nombres} {paciente.apellidos}.')
            return redirect('historial_paciente', paciente_id=paciente.pk)
        else:
            messages.error(request, 'Completa el motivo, la fecha y la hora.')

    return render(request, 'app_prevenapp/agendar_cita_paciente.html', {
        'paciente': paciente,
        'fecha_sugerida': timezone.localdate().strftime('%Y-%m-%d'),
    })

@login_required(login_url='login')
def recursos_profesional(request):
    return render(request, 'app_prevenapp/recursos_profesional.html')


@login_required(login_url='login')
def crear_tip(request):
    categorias = Categoria.objects.all()

    try:
        profesional = request.user.profesional
    except Profesional.DoesNotExist:
        messages.error(request, 'No tienes un perfil profesional.')
        return redirect('dashboard_profesional')

    if request.method == 'POST':
        titulo = request.POST.get('titulo', '').strip()
        contenido = request.POST.get('descripcion', '').strip()
        categoria_id = request.POST.get('categoria')
        fuente = request.POST.get('fuente', '').strip()
        fecha = request.POST.get('fecha') or None
        archivo = request.FILES.get('archivo')

        if not titulo or not contenido or not categoria_id:
            messages.error(request, 'Completa los campos obligatorios.')
        else:
            categoria_obj = Categoria.objects.filter(idCategoria=categoria_id).first()

            Tip.objects.create(
                autor=request.user,
                titulo=titulo,
                contenido=contenido,
                categoria=categoria_obj,
                archivo=archivo,
                fuente=fuente,
                fecha=fecha,
                estado='Pendiente'
            )

            messages.success(request, '¡Tip enviado para aprobación!')
            return redirect('lista_tips')

    return render(request, 'app_prevenapp/crear_tip.html', {'categorias': categorias})


@login_required(login_url='login')
def lista_tips(request):
    tips = Tip.objects.filter(autor=request.user).order_by('-fecha')
    return render(request, 'app_prevenapp/lista_tips.html', {'tips': tips})


@login_required(login_url='login')
def editar_tip(request, id):
    tip = get_object_or_404(Tip, idTip=id, autor=request.user)

    if request.method == 'POST':
        tip.titulo = request.POST.get('titulo', '').strip()
        texto_ingresado = request.POST.get('descripcion', '').strip()
        tip.contenido = texto_ingresado
        if hasattr(tip, 'descripcion'):
            tip.descripcion = texto_ingresado

        tip.fuente = request.POST.get('fuente', '').strip()
        tip.fecha = request.POST.get('fecha') or None

        nuevo_archivo = request.FILES.get('archivo')
        if nuevo_archivo:
            tip.archivo = nuevo_archivo

        if not tip.titulo or not texto_ingresado:
            messages.error(request, 'Completa los campos obligatorios.')
        else:
            tip.save()
            messages.success(request, '¡Tip actualizado correctamente!')
            return redirect('lista_tips')

    return render(request, 'app_prevenapp/editar_tip.html', {'tip': tip})


@login_required(login_url='login')
@require_POST
def eliminar_tip(request, id):
    tip = get_object_or_404(Tip, idTip=id, autor=request.user)
    tip.delete()
    messages.success(request, 'Tip eliminado correctamente.')
    return redirect('lista_tips')


# ==========================================
# 4. VISTAS DE CHAT (SALAS)
# ==========================================

def _procesar_vista_sala_chat(request, sala_id, template_name, url_detalle_name, permitir_crear_sala):
    salas = SalaChat.objects.select_related('profesional', 'profesional__usuario').order_by('-idSala_chat')

    if request.method == 'POST' and request.POST.get('accion') == 'crear_sala':
        if not permitir_crear_sala:
            messages.error(request, 'Solo los profesionales pueden crear salas.')
            return redirect(url_detalle_name.replace('detalle_', '') if 'detalle_' in url_detalle_name else 'salas_chat_usuario')

        tema = (request.POST.get('tema') or '').strip()
        descripcion = (request.POST.get('descripcion') or '').strip()
        profesional = getattr(request.user, 'profesional', None)

        if not profesional:
            messages.error(request, 'Solo los profesionales pueden crear salas.')
            return redirect('salas_chat')

        if not tema:
            messages.error(request, 'Debes escribir un tema para la sala.')
            return redirect('salas_chat')

        nueva_sala = SalaChat.objects.create(
            profesional=profesional,
            tema=tema,
            descripcion=descripcion,
            estado='Activa',
            fecha=timezone.now()
        )
        _obtener_o_crear_chat_de_sala(nueva_sala, request.user)

        # 🔴 CREAR NOTIFICACIONES PARA TODOS LOS ADOLESCENTES
        adolescentes = Usuario.objects.filter(rol__nombre__iexact='Adolescente')
        notificaciones = [
            Notificacion(
                usuario=adol,
                titulo="Nueva Sala de Chat",
                mensaje=f"Se ha abierto la sala '{tema}'. ¡Únete para conversar!",
                tipo='chat',
                url_destino=f'/salas/{nueva_sala.idSala_chat}/'
            ) for adol in adolescentes
        ]
        Notificacion.objects.bulk_create(notificaciones)

        messages.success(request, 'Sala creada correctamente.')
        return redirect(url_detalle_name, sala_id=nueva_sala.idSala_chat)

    sala_activa = None
    chat_activo = None
    mensajes_sala = []

    if sala_id is not None:
        sala_activa = get_object_or_404(SalaChat, idSala_chat=sala_id)
    elif salas.exists():
        sala_activa = salas.first()

    if sala_activa is not None:
        chat_activo = _obtener_o_crear_chat_de_sala(sala_activa, request.user)
        if request.method == 'POST' and request.POST.get('accion') == 'enviar_mensaje':
            contenido = (request.POST.get('mensaje') or '').strip()
            if contenido:
                Mensaje.objects.create(
                    chat=chat_activo,
                    usuario=request.user,
                    mensaje=contenido,
                    fecha=timezone.now()
                )
            return redirect(url_detalle_name, sala_id=sala_activa.idSala_chat)

        mensajes_sala = Mensaje.objects.filter(chat=chat_activo).select_related('usuario').order_by('fecha', 'idMensaje')

    contexto = {
        'salas': salas,
        'sala_activa': sala_activa,
        'mensajes_sala': mensajes_sala,
        'es_profesional': hasattr(request.user, 'profesional'),
    }
    return render(request, template_name, contexto)


@login_required(login_url='login')
def salas_chat(request, sala_id=None):
    return _procesar_vista_sala_chat(
        request=request,
        sala_id=sala_id,
        template_name='app_prevenapp/salas_chat.html',
        url_detalle_name='detalle_sala_chat',
        permitir_crear_sala=True,
    )


@login_required(login_url='login')
def salas_chat_usuario(request, sala_id=None):
    return _procesar_vista_sala_chat(
        request=request,
        sala_id=sala_id,
        template_name='app_prevenapp/sala_chat_usuarios.html',
        url_detalle_name='detalle_sala_chat_usuario',
        permitir_crear_sala=False,
    )


def _obtener_o_crear_chat_de_sala(sala, usuario):
    """Obtiene o crea un Chat asociado a una SalaChat y vincula al usuario."""
    titulo_sala = f"Sala #{sala.idSala_chat}: {sala.tema or 'General'}"
    chat = Chat.objects.filter(titulo=titulo_sala, tipo='sala').first()

    if chat is None:
        creador_id = sala.profesional.usuario.idUsuario if sala.profesional and sala.profesional.usuario else None
        chat = Chat.objects.create(titulo=titulo_sala, tipo='sala', creado_por=creador_id, fecha=timezone.now())

    if usuario.is_authenticated:
        UsuarioChat.objects.get_or_create(chat=chat, usuario=usuario)

    return chat


@login_required(login_url='login')
def dashboard_usuario(request):
    hoy = timezone.now().date()
    
    # 1. Contar Citas
    citas_count = Cita.objects.filter(usuario=request.user, estado='Confirmada', fecha__gte=hoy).count()
    
    # 2. Contar Favoritos (Sumando Recursos y Tips)
    fav_recursos = RecursoFavorito.objects.filter(usuario=request.user).count()
    fav_tips = TipFavorito.objects.filter(usuario=request.user).count()
    favoritos_count = fav_recursos + fav_tips
    
    # 3. Contar Chats
    chats_count = UsuarioChat.objects.filter(usuario=request.user).count()

    context = {
        'citas_count': citas_count,
        'favoritos_count': favoritos_count,
        'chats_count': chats_count,
    }
    return render(request, 'app_prevenapp/dashboard_usuario.html', context)

# Vista temporal para el chatbot
@login_required(login_url='login')
def chatbot_view(request):
    return render(request, 'app_prevenapp/chatbot.html')

@login_required(login_url='login')
def citas_profesional(request):
    try:
        profesional = request.user.profesional
    except Profesional.DoesNotExist:
        messages.error(request, 'No tienes un perfil profesional.')
        return redirect('dashboard_profesional')

    # Si el profesional presiona un botón de Confirmar o Cancelar
    if request.method == 'POST':
        cita_id = request.POST.get('cita_id')
        accion = request.POST.get('accion') # 'confirmar' o 'cancelar'
        
        cita = Cita.objects.filter(idCita=cita_id, profesional=profesional).first()
        if cita and cita.estado == 'Pendiente':
            if accion == 'confirmar':
                cita.estado = 'Confirmada'
                cita.save()
                Notificacion.objects.create(
                    usuario=cita.usuario,
                    titulo="Cita Confirmada",
                    mensaje=f"Tu cita para '{cita.motivo}' ha sido confirmada para el {cita.fecha} a las {cita.hora}.",
                    tipo='cita',
                    url_destino='/citas/'
                )
                messages.success(request, 'Cita confirmada exitosamente.')
            elif accion == 'cancelar':
                motivo_cancelacion = request.POST.get('motivo_cancelacion', '').strip()
                if not motivo_cancelacion:
                    messages.error(request, 'Debes indicar el motivo de la cancelación.')
                elif len(motivo_cancelacion) > 500:
                    messages.error(request, 'El motivo no puede superar los 500 caracteres.')
                else:
                    cita.estado = 'Cancelada'
                    cita.motivo_cancelacion = motivo_cancelacion
                    cita.save()
                    Notificacion.objects.create(
                        usuario=cita.usuario,
                        titulo="Cita Cancelada",
                        mensaje=(
                            f"Tu cita para '{cita.motivo}' del {cita.fecha} a las "
                            f"{cita.hora} fue cancelada por el profesional. "
                            f"Motivo: {motivo_cancelacion}"
                        ),
                        tipo='cita',
                        url_destino='/citas/'
                    )
                    messages.warning(request, 'Cita cancelada.')
        return redirect('citas_profesional')

    # Traemos todas las citas de este profesional, ordenadas por las pendientes primero
    citas = Cita.objects.filter(profesional=profesional).select_related('usuario').order_by('estado', '-fecha', '-hora')
    
    return render(request, 'app_prevenapp/citas_profesional.html', {'citas': citas})


def _obtener_modelo_groq(api_key):
    """Consulta los modelos disponibles en Groq priorizando el modelo activo."""
    preferencias = [
        "openai/gpt-oss-120b",
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "llama3-70b-8192",
        "llama3-8b-8192",
        "gemma2-9b-it",
    ]
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/models",
        headers={
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "PrevenApp/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            disponibles = [m.get("id") for m in data.get("data", []) if m.get("id")]
            for pref in preferencias:
                if pref in disponibles:
                    return pref
            if disponibles:
                return disponibles[0]
    except Exception:
        pass
    return "openai/gpt-oss-120b"


@login_required(login_url='login')
@require_POST
def chatbot_api_view(request):
    try:
        data = json.loads(request.body.decode('utf-8'))
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    mensaje_usuario = (data.get('mensaje') or '').strip()
    if not mensaje_usuario:
        return JsonResponse({'error': 'El mensaje no puede estar vacío.'}, status=400)

    api_key = getattr(settings, 'GROQ_API_KEY', '')
    if not api_key:
        return JsonResponse({'error': 'No se encontró la clave de Groq.'}, status=500)

    modelo_activo = _obtener_modelo_groq(api_key)

    payload = {
        "model": modelo_activo,
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT_PREVENAPP
            },
            {
                "role": "user",
                "content": mensaje_usuario
            }
        ],
        "temperature": 0.4,
        "max_completion_tokens": 1600
    }

    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "PrevenApp/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            respuesta_ia = (
                result.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
            )
            return JsonResponse({"respuesta": respuesta_ia or "No pude generar una respuesta."})
    except urllib.error.HTTPError as e:
        detalle = e.read().decode("utf-8", errors="ignore")
        return JsonResponse({"error": f"Error de Groq ({e.code}): {detalle}"}, status=502)
    except Exception as e:
        return JsonResponse({"error": f"Error de conexión con la IA: {str(e)}"}, status=500)


@login_required
def toggle_favorito(request, recurso_id):
    if request.method == 'POST':
        recurso = Recurso.objects.get(idRecurso=recurso_id)
        # Buscamos si ya es favorito
        favorito, created = RecursoFavorito.objects.get_or_create(
            usuario=request.user,
            recurso=recurso
        )
        
        if not created:
            # Si ya existía, lo eliminamos (Toggle)
            favorito.delete()
            return JsonResponse({'status': 'removed'})
        
        return JsonResponse({'status': 'added'})
    return JsonResponse({'status': 'error'}, status=400)

@login_required
def toggle_favorito_tip(request, tip_id):
    if request.method == 'POST':
        tip = Tip.objects.get(idTip=tip_id)
        # Buscamos si ya lo tiene en favoritos
        favorito, created = TipFavorito.objects.get_or_create(
            usuario=request.user,
            tip=tip
        )
        
        if not created:
            # Si ya existía, lo quitamos de favoritos
            favorito.delete()
            return JsonResponse({'status': 'removed'})
        
        # Si no existía, lo agregamos
        return JsonResponse({'status': 'added'})
    return JsonResponse({'status': 'error'}, status=400)

@login_required(login_url='login')
def mis_favoritos_view(request):
    # 🔴 CORREGIDO: Quitamos el import local porque ya está arriba
    favoritos_tips = TipFavorito.objects.filter(usuario=request.user).select_related('tip', 'tip__autor')
    favoritos_recursos = RecursoFavorito.objects.filter(usuario=request.user).select_related('recurso')

    context = {
        'favoritos_tips': favoritos_tips,
        'favoritos_recursos': favoritos_recursos,
    }
    return render(request, 'app_prevenapp/mis_favoritos.html', context)


@login_required
def marcar_notificaciones_leidas(request):
    if request.method == 'POST':
        Notificacion.objects.filter(usuario=request.user, leida=False).update(leida=True)
        return JsonResponse({'status': 'ok'})
    return JsonResponse({'status': 'error'}, status=400)


@login_required
@require_POST
def limpiar_notificaciones(request):
    eliminadas, _ = Notificacion.objects.filter(usuario=request.user).delete()
    return JsonResponse({'status': 'ok', 'eliminadas': eliminadas})