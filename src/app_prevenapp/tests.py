from datetime import timedelta
import re
from unittest.mock import patch

from django.contrib import admin
from django.contrib.messages.storage.cookie import CookieStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    Categoria,
    Cita,
    Chat,
    Especialidad,
    Mensaje,
    Notificacion,
    PasswordResetCode,
    Profesional,
    Rol,
    SalaChat,
    SalaParticipante,
    Tip,
    Usuario,
)
from .admin import ProfesionalAdmin


class TipNotificationTests(TestCase):
    def setUp(self):
        self.adolescent_role = Rol.objects.create(nombre='Adolescente')
        professional_role = Rol.objects.create(nombre='Profesional')
        self.adolescent = Usuario.objects.create_user(
            username='adolescente',
            password='test-password',
            nombres='Adolescente',
            rol=self.adolescent_role,
        )
        self.professional_user = Usuario.objects.create_user(
            username='profesional',
            password='test-password',
            nombres='Profesional',
            rol=professional_role,
        )
        Profesional.objects.create(
            usuario=self.professional_user,
            especialidad=Especialidad.objects.create(nombre='Psicología'),
            documento_identidad='123456',
            credencial_profesional='LIC-123',
        )
        self.category = Categoria.objects.create(nombre='Salud')

    def test_tip_notification_is_sent_only_after_approval(self):
        self.client.force_login(self.professional_user)

        response = self.client.post(
            reverse('crear_tip'),
            {
                'titulo': 'Consejo de prueba',
                'descripcion': 'Contenido del consejo',
                'categoria': self.category.pk,
            },
        )

        self.assertEqual(response.status_code, 302)
        tip = Tip.objects.get(titulo='Consejo de prueba')
        self.assertEqual(tip.estado, 'Pendiente')
        pending_tips_response = self.client.get(reverse('lista_tips'))
        self.assertContains(pending_tips_response, 'Pendiente de aprobación')
        self.assertFalse(
            Notificacion.objects.filter(usuario=self.adolescent).exists()
        )

        tip.estado = 'Aprobado'
        tip.save()
        tip.save()

        self.assertEqual(
            Notificacion.objects.filter(usuario=self.adolescent).count(),
            1,
        )
        self.assertEqual(
            Notificacion.objects.filter(
                usuario=self.professional_user,
                titulo='Tip aprobado',
            ).count(),
            1,
        )
        self.assertContains(self.client.get(reverse('lista_tips')), 'Aprobado')


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='PrevenApp <no-reply@example.com>',
)
class ProfessionalRegistrationTests(TestCase):
    def setUp(self):
        self.payload = {
            'role_select': 'profesional',
            'first_name': 'Ana',
            'last_name': 'Médica',
            'email': 'ana@example.com',
            'password': 'Strong12345!',
            'birth_date': '1990-04-15',
            'specialty': 'Medicina Materno-Fetal',
            'document_type': 'CC',
            'document_id': '123456789',
            'license': 'RETHUS-123',
            'declaracion_aceptada': 'on',
        }

    def _pdf(self, name):
        return SimpleUploadedFile(name, b'%PDF-test', content_type='application/pdf')

    def test_registration_form_lists_requested_specialties(self):
        response = self.client.get(reverse('login'))

        for specialty in (
            'Ginecología y Obstetricia',
            'Medicina Materno-Fetal',
            'Perinatología',
            'Medicina Familiar',
            'Neonatología',
            'Pediatría',
            'Medicina Reproductiva e Infertilidad',
            'Genética Médica',
            'Enfermería Materno-Perinatal',
            'Enfermería Neonatal',
            'Nutrición y Dietética',
            'Fisioterapia',
            'Psicología',
        ):
            self.assertContains(response, f'>{specialty}</option>')

    def test_registration_creates_pending_profile_and_sends_notifications(self):
        staff_user = Usuario.objects.create_user(
            username='admin',
            email='admin@example.com',
            password='admin-password',
            is_staff=True,
        )
        response = self.client.post(
            reverse('register'),
            {
                **self.payload,
                'identity_pdf': self._pdf('identity.pdf'),
                'credential_file': self._pdf('credential.pdf'),
            },
        )

        self.assertRedirects(response, reverse('login'))
        professional = Profesional.objects.select_related('usuario').get()
        self.assertEqual(professional.estado, 'Pendiente')
        self.assertEqual(professional.tipo_documento, 'CC')
        self.assertEqual(professional.usuario.fecha_nacimiento.isoformat(), '1990-04-15')
        self.assertTrue(professional.documento_pdf.name)
        self.assertTrue(professional.archivo_credencial.name)
        self.assertFalse(self.client.session.get('_auth_user_id'))
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn('pendiente de revisión', mail.outbox[0].body)
        self.assertIn('Medicina Materno-Fetal', mail.outbox[1].body)
        self.assertIn('Número de documento: 123456789', mail.outbox[1].body)

        document_url = reverse(
            'admin:app_prevenapp_profesional_document',
            args=(professional.pk, 'documento_pdf'),
        )
        self.assertEqual(self.client.get(document_url).status_code, 302)
        self.client.force_login(staff_user)
        document_response = self.client.get(document_url)
        self.assertEqual(document_response.status_code, 200)
        self.assertEqual(b''.join(document_response.streaming_content), b'%PDF-test')

        self.client.logout()
        login_response = self.client.post(
            reverse('login'),
            {'email': 'ana@example.com', 'password': self.payload['password'], 'role_tab': 'profesional'},
        )
        self.assertEqual(login_response.status_code, 200)
        self.assertContains(login_response, 'pendiente de aprobación')
        self.assertFalse(self.client.session.get('_auth_user_id'))

        for field in (professional.documento_pdf, professional.archivo_credencial):
            field.storage.delete(field.name)

    def test_professional_registration_requires_identity_and_credential_files(self):
        response = self.client.post(
            reverse('register'),
            {
                **self.payload,
                'identity_front': SimpleUploadedFile('front.jpg', b'image'),
                'identity_back': SimpleUploadedFile('back.jpg', b'image'),
                'credential_file': self._pdf('credential.pdf'),
            },
        )

        self.assertRedirects(response, reverse('login'))
        self.assertFalse(Profesional.objects.exists())
        self.assertFalse(Usuario.objects.filter(email='ana@example.com').exists())

    def test_admin_rejection_saves_reason_and_emails_professional(self):
        user = Usuario.objects.create_user(
            username='ana@example.com',
            email='ana@example.com',
            password='Strong12345!',
            nombres='Ana',
            rol=Rol.objects.create(nombre='Profesional'),
        )
        professional = Profesional.objects.create(
            usuario=user,
            especialidad=Especialidad.objects.create(nombre='Medicina general'),
            documento_identidad='123456789',
            credencial_profesional='RETHUS-123',
        )
        admin_user = Usuario.objects.create_user(
            username='admin',
            password='admin-password',
            is_staff=True,
        )
        request = RequestFactory().post(
            '/admin/app_prevenapp/profesional/',
            {'motivo_rechazo': 'No fue posible verificar la credencial.'},
        )
        request.user = admin_user
        request._messages = CookieStorage(request)

        ProfesionalAdmin(Profesional, admin.site).rechazar_registros(
            request,
            Profesional.objects.filter(pk=professional.pk),
        )

        professional.refresh_from_db()
        self.assertEqual(professional.estado, 'Rechazado')
        self.assertEqual(professional.motivo_rechazo, 'No fue posible verificar la credencial.')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(professional.motivo_rechazo, mail.outbox[0].body)

    def test_admin_approval_activates_profile_and_emails_professional(self):
        user = Usuario.objects.create_user(
            username='ana@example.com',
            email='ana@example.com',
            password='Strong12345!',
            nombres='Ana',
            rol=Rol.objects.create(nombre='Profesional'),
        )
        professional = Profesional.objects.create(
            usuario=user,
            especialidad=Especialidad.objects.create(nombre='Medicina general'),
            documento_identidad='123456789',
        )
        request = RequestFactory().post('/admin/app_prevenapp/profesional/')
        request.user = Usuario.objects.create_user(
            username='admin',
            password='admin-password',
            is_staff=True,
        )
        request._messages = CookieStorage(request)

        ProfesionalAdmin(Profesional, admin.site).aprobar_registros(
            request,
            Profesional.objects.filter(pk=professional.pk),
        )

        professional.refresh_from_db()
        self.assertEqual(professional.estado, 'Activo')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('aprobado', mail.outbox[0].subject)

    def test_admin_action_warns_when_smtp_send_fails(self):
        user = Usuario.objects.create_user(
            username='ana@example.com',
            email='ana@example.com',
            password='Strong12345!',
            rol=Rol.objects.create(nombre='Profesional'),
        )
        professional = Profesional.objects.create(
            usuario=user,
            especialidad=Especialidad.objects.create(nombre='Medicina general'),
            documento_identidad='987654321',
        )
        request = RequestFactory().post('/admin/app_prevenapp/profesional/')
        request.user = Usuario.objects.create_user(
            username='admin',
            password='admin-password',
            is_staff=True,
        )
        request._messages = CookieStorage(request)

        with patch(
            'app_prevenapp.professional_emails.send_mail',
            side_effect=OSError('SMTP unavailable'),
        ), self.assertLogs('app_prevenapp.professional_emails', level='ERROR'):
            ProfesionalAdmin(Profesional, admin.site).aprobar_registros(
                request,
                Profesional.objects.filter(pk=professional.pk),
            )

        warnings = [str(message) for message in request._messages]
        self.assertTrue(any('EMAIL_HOST_USER' in warning and 'EMAIL_HOST_PASSWORD' in warning for warning in warnings))
        professional.refresh_from_db()
        self.assertEqual(professional.estado, 'Activo')


class ProfessionalAdminNavigationTests(TestCase):
    def test_sidebar_links_directly_to_pending_professional_requests(self):
        admin_user = Usuario.objects.create_superuser(
            username='admin-navigation',
            email='admin-navigation@example.com',
            password='admin-password',
        )
        professional_role = Rol.objects.create(nombre='Profesional')
        specialty = Especialidad.objects.create(nombre='Medicina')
        pending_user = Usuario.objects.create_user(
            username='pending-professional',
            password='professional-password',
            rol=professional_role,
        )
        active_user = Usuario.objects.create_user(
            username='active-professional',
            password='professional-password',
            rol=professional_role,
        )
        pending_professional = Profesional.objects.create(
            usuario=pending_user,
            especialidad=specialty,
            documento_identidad='PENDING-123',
            credencial_profesional='LIC-PENDING',
            estado='Pendiente',
        )
        Profesional.objects.create(
            usuario=active_user,
            especialidad=specialty,
            documento_identidad='ACTIVE-123',
            credencial_profesional='LIC-ACTIVE',
            estado='Activo',
        )
        self.client.force_login(admin_user)

        dashboard_response = self.client.get(reverse('admin:index'))
        navigation = dashboard_response.context['sidebar_navigation']
        pending_link = next(
            item['link']
            for group in navigation
            for item in group['items']
            if item['title'] == 'Solicitudes profesionales'
        )
        self.assertIn('estado__exact=Pendiente', pending_link)

        requests_response = self.client.get(pending_link)
        self.assertEqual(requests_response.status_code, 200)
        results = list(requests_response.context['cl'].result_list)
        self.assertEqual([professional.pk for professional in results], [pending_professional.pk])


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='PrevenApp <no-reply@example.com>',
)
class ProfessionalAdminActionWorkflowTests(TestCase):
    def setUp(self):
        admin_user = Usuario.objects.create_superuser(
            username='review-admin',
            email='review-admin@example.com',
            password='admin-password',
        )
        professional_user = Usuario.objects.create_user(
            username='review-professional',
            email='review-professional@example.com',
            password='professional-password',
            nombres='Profesional',
            rol=Rol.objects.create(nombre='Profesional'),
        )
        self.professional = Profesional.objects.create(
            usuario=professional_user,
            especialidad=Especialidad.objects.create(nombre='Medicina'),
            documento_identidad='REVIEW-123',
            estado='Pendiente',
        )
        self.client.force_login(admin_user)
        self.changelist_url = reverse('admin:app_prevenapp_profesional_changelist')

    def _submit_action(self, action, reason=''):
        return self.client.post(
            self.changelist_url,
            {
                'action': action,
                '_selected_action': [str(self.professional.pk)],
                'index': '0',
                'select_across': '0',
                'motivo_rechazo': reason,
            },
            follow=True,
        )

    def test_changelist_displays_decision_actions_and_rejection_reason(self):
        response = self.client.get(self.changelist_url)

        self.assertContains(response, 'Aprobar registros profesionales seleccionados')
        self.assertContains(response, 'Rechazar registros profesionales seleccionados')
        self.assertContains(response, 'name="motivo_rechazo"')
        self.assertContains(response, 'name="index"')
        self.assertContains(response, 'css/custom_admin.css')
        self.assertContains(response, 'Motivo del rechazo (obligatorio para rechazar)')

    def test_rejection_requires_a_reason(self):
        response = self._submit_action('rechazar_registros')

        self.professional.refresh_from_db()
        self.assertEqual(self.professional.estado, 'Pendiente')
        self.assertContains(response, 'Escribe el motivo del rechazo')
        self.assertEqual(len(mail.outbox), 0)

    def test_admin_can_approve_or_reject_from_the_changelist(self):
        response = self._submit_action(
            'rechazar_registros',
            'No fue posible verificar la credencial.',
        )

        self.professional.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.professional.estado, 'Rechazado')
        self.assertEqual(
            self.professional.motivo_rechazo,
            'No fue posible verificar la credencial.',
        )
        self.assertIn(self.professional.motivo_rechazo, mail.outbox[0].body)

        self.professional.estado = 'Pendiente'
        self.professional.motivo_rechazo = ''
        self.professional.save(update_fields=('estado', 'motivo_rechazo'))
        response = self._submit_action('aprobar_registros')

        self.professional.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.professional.estado, 'Activo')
        self.assertIn('aprobado', mail.outbox[-1].subject)


class AppointmentRequestNotificationTests(TestCase):
    def setUp(self):
        adolescent_role = Rol.objects.create(nombre='Adolescente')
        professional_role = Rol.objects.create(nombre='Profesional')
        self.patient = Usuario.objects.create_user(
            username='paciente',
            password='test-password',
            nombres='Paciente',
            apellidos='De Prueba',
            rol=adolescent_role,
        )
        self.professional_user = Usuario.objects.create_user(
            username='profesional-citas',
            password='test-password',
            nombres='Profesional',
            rol=professional_role,
        )
        self.professional = Profesional.objects.create(
            usuario=self.professional_user,
            especialidad=Especialidad.objects.create(nombre='Medicina'),
            documento_identidad='654321',
            credencial_profesional='LIC-456',
        )

    def test_new_appointment_request_notifies_the_assigned_professional(self):
        self.client.force_login(self.patient)

        response = self.client.post(
            reverse('citas'),
            {
                'motivo': 'Consulta preventiva',
                'fecha': '2027-01-15',
                'hora': '10:00',
                'notas': '',
                'profesional': self.professional.pk,
            },
        )

        self.assertRedirects(response, reverse('citas'))
        cita = Cita.objects.get(profesional=self.professional)
        notification = Notificacion.objects.get(usuario=self.professional_user)
        self.assertEqual(notification.titulo, 'Nueva solicitud de cita')
        self.assertIn(cita.motivo, notification.mensaje)
        self.assertEqual(
            notification.url_destino,
            reverse('citas_profesional'),
        )
        self.assertFalse(Notificacion.objects.filter(usuario=self.patient).exists())
        patient_citas_response = self.client.get(reverse('citas'))
        self.assertContains(patient_citas_response, 'data-cita-filter="confirmada"')
        self.assertContains(patient_citas_response, 'data-cita-filter="pendiente"')
        self.assertContains(patient_citas_response, 'data-cita-filter="cancelada"')
        self.assertContains(patient_citas_response, 'data-cita-status="pendiente"')

        self.client.force_login(self.professional_user)
        dashboard_response = self.client.get(reverse('dashboard_profesional'))
        self.assertContains(dashboard_response, 'notifDropdown')
        self.assertContains(dashboard_response, notification.titulo)
        self.assertContains(dashboard_response, 'class="badge">1</span>')
        self.assertContains(dashboard_response, 'Marcar todas como leídas')
        self.assertContains(dashboard_response, 'Limpiar notificaciones')

    def test_professional_cancellation_reason_is_notified_and_visible_to_patient(self):
        cita = Cita.objects.create(
            usuario=self.patient,
            profesional=self.professional,
            motivo='Consulta',
            fecha='2027-01-15',
            hora='10:00',
        )
        self.client.force_login(self.professional_user)

        response = self.client.post(
            reverse('citas_profesional'),
            {
                'cita_id': cita.idCita,
                'accion': 'cancelar',
                'motivo_cancelacion': '  No podré atender en ese horario.  ',
            },
        )

        self.assertRedirects(response, reverse('citas_profesional'))
        cita.refresh_from_db()
        self.assertEqual(cita.estado, 'Cancelada')
        self.assertEqual(cita.motivo_cancelacion, 'No podré atender en ese horario.')
        notification = Notificacion.objects.get(usuario=self.patient)
        self.assertIn(cita.motivo_cancelacion, notification.mensaje)

        self.client.force_login(self.patient)
        patient_response = self.client.get(reverse('citas'))
        self.assertContains(patient_response, 'Motivo de cancelación')
        self.assertContains(patient_response, cita.motivo_cancelacion)

    def test_professional_cannot_cancel_without_a_reason(self):
        cita = Cita.objects.create(
            usuario=self.patient,
            profesional=self.professional,
            motivo='Consulta',
            fecha='2027-01-15',
            hora='10:00',
        )
        self.client.force_login(self.professional_user)

        response = self.client.post(
            reverse('citas_profesional'),
            {'cita_id': cita.idCita, 'accion': 'cancelar'},
        )

        self.assertRedirects(response, reverse('citas_profesional'))
        cita.refresh_from_db()
        self.assertEqual(cita.estado, 'Pendiente')
        self.assertEqual(cita.motivo_cancelacion, '')
        self.assertFalse(Notificacion.objects.filter(usuario=self.patient).exists())


class ProfessionalDashboardStatsTests(TestCase):
    def setUp(self):
        adolescent_role = Rol.objects.create(nombre='Adolescente')
        professional_role = Rol.objects.create(nombre='Profesional')
        self.patient = Usuario.objects.create_user(
            username='paciente-stats',
            password='test-password',
            nombres='Paciente',
            rol=adolescent_role,
        )
        self.professional_user = Usuario.objects.create_user(
            username='profesional-stats',
            password='test-password',
            nombres='Profesional',
            rol=professional_role,
        )
        self.professional = Profesional.objects.create(
            usuario=self.professional_user,
            especialidad=Especialidad.objects.create(nombre='Medicina'),
            documento_identidad='STATS-123',
            credencial_profesional='LIC-STATS',
        )

    def test_dashboard_counts_real_daily_data_and_approved_tips(self):
        hoy = timezone.localdate()
        Cita.objects.create(
            usuario=self.patient,
            profesional=self.professional,
            motivo='Cita pendiente',
            fecha=hoy,
            hora='10:00',
            estado='Pendiente',
        )
        Cita.objects.create(
            usuario=self.patient,
            profesional=self.professional,
            motivo='Cita confirmada',
            fecha=hoy,
            hora='11:00',
            estado='Confirmada',
        )
        Cita.objects.create(
            usuario=self.patient,
            profesional=self.professional,
            motivo='Cita cancelada',
            fecha=hoy,
            hora='12:00',
            estado='Cancelada',
        )
        Cita.objects.create(
            usuario=self.patient,
            profesional=self.professional,
            motivo='Cita de mañana',
            fecha=hoy + timedelta(days=1),
            hora='10:00',
            estado='Pendiente',
        )
        Tip.objects.create(
            autor=self.professional_user,
            titulo='Tip publicado',
            contenido='Contenido',
            estado='Aprobado',
        )
        Tip.objects.create(
            autor=self.professional_user,
            titulo='Tip pendiente',
            contenido='Contenido',
            estado='Pendiente',
        )

        sala = SalaChat.objects.create(
            profesional=self.professional,
            tema='Prevención',
            estado='Activa',
        )
        chat_sala = Chat.objects.create(
            titulo=f"Sala #{sala.idSala_chat}: {sala.nombre}",
            tipo='sala',
        )
        chat_ajeno = Chat.objects.create(titulo='Chat directo', tipo='directo')
        ahora = timezone.localtime(timezone.now()).replace(
            hour=12,
            minute=0,
            second=0,
            microsecond=0,
        )
        Mensaje.objects.create(
            chat=chat_sala,
            usuario=self.patient,
            sala=sala,
            autor=self.patient,
            contenido='Mensaje de hoy',
            mensaje='Mensaje de hoy',
            fecha=ahora,
        )
        Mensaje.objects.create(
            chat=chat_sala,
            usuario=self.professional_user,
            sala=sala,
            autor=self.professional_user,
            contenido='Respuesta de hoy',
            mensaje='Respuesta de hoy',
            fecha=ahora,
        )
        Mensaje.objects.create(
            chat=chat_sala,
            usuario=self.patient,
            sala=sala,
            autor=self.patient,
            contenido='Mensaje de ayer',
            mensaje='Mensaje de ayer',
            fecha=ahora - timedelta(days=1),
        )
        Mensaje.objects.create(
            chat=chat_ajeno,
            usuario=self.patient,
            mensaje='Mensaje fuera de la sala',
            fecha=ahora,
        )

        self.client.force_login(self.professional_user)
        response = self.client.get(reverse('dashboard_profesional'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['citas_hoy'], 1)
        self.assertEqual(response.context['tips_publicados'], 1)
        self.assertEqual(response.context['mensajes_hoy'], 2)
        self.assertContains(
            response,
            'Hoy tienes 1 cita confirmada y 2 mensajes en tus salas.',
        )
        self.assertContains(response, '<h3>Tips Publicados</h3>', html=True)


class LoginFeedbackTests(TestCase):
    def setUp(self):
        adolescent_role, _ = Rol.objects.get_or_create(nombre='Adolescente')
        self.user = Usuario.objects.create_user(
            username='login-test-user',
            email='login-test@example.com',
            password='correct-password',
            nombres='Login',
            rol=adolescent_role,
        )

    def test_failed_login_keeps_identifier_but_not_password(self):
        response = self.client.post(
            reverse('login'),
            {'email': self.user.email, 'password': 'wrong-password', 'role_tab': 'usuario'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'value="{self.user.email}"')
        self.assertNotContains(response, 'wrong-password')
        self.assertContains(
            response,
            'No se pudo iniciar sesión. Verifica el usuario, la contraseña y el tipo de cuenta.',
        )

    def test_unknown_identifier_gets_same_generic_login_error(self):
        response = self.client.post(
            reverse('login'),
            {'email': 'unknown@example.com', 'password': 'wrong-password', 'role_tab': 'usuario'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'No se pudo iniciar sesión. Verifica el usuario, la contraseña y el tipo de cuenta.',
        )

    def test_account_cannot_sign_in_through_a_different_role_tab(self):
        response = self.client.post(
            reverse('login'),
            {'email': self.user.email, 'password': 'correct-password', 'role_tab': 'profesional'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertContains(response, 'id="tab-pro" value="profesional" checked')
        self.assertContains(response, 'id="googleLoginOption" hidden')

    def test_professional_can_sign_in_only_from_professional_tab(self):
        role = Rol.objects.get_or_create(nombre='Profesional')[0]
        professional_user = Usuario.objects.create_user(
            username='login-test-professional',
            email='professional-login@example.com',
            password='correct-password',
            nombres='Profesional',
            rol=role,
        )
        Profesional.objects.create(
            usuario=professional_user,
            especialidad=Especialidad.objects.create(nombre='Medicina'),
            documento_identidad='LOGIN-123',
            credencial_profesional='LIC-LOGIN-123',
            estado='Activo',
        )

        wrong_tab_response = self.client.post(
            reverse('login'),
            {'email': professional_user.email, 'password': 'correct-password', 'role_tab': 'usuario'},
        )
        self.assertEqual(wrong_tab_response.status_code, 200)
        self.assertFalse(wrong_tab_response.wsgi_request.user.is_authenticated)

        correct_tab_response = self.client.post(
            reverse('login'),
            {'email': professional_user.email, 'password': 'correct-password', 'role_tab': 'profesional'},
        )
        self.assertRedirects(correct_tab_response, reverse('dashboard_profesional'))

    def test_admin_requires_admin_tab_and_staff_permission(self):
        admin_role = Rol.objects.get_or_create(nombre='Administrador')[0]
        admin_user = Usuario.objects.create_user(
            username='login-test-admin',
            email='admin-login@example.com',
            password='correct-password',
            nombres='Admin',
            rol=admin_role,
            is_staff=True,
        )

        wrong_tab_response = self.client.post(
            reverse('login'),
            {'email': admin_user.email, 'password': 'correct-password', 'role_tab': 'usuario'},
        )
        self.assertEqual(wrong_tab_response.status_code, 200)
        self.assertFalse(wrong_tab_response.wsgi_request.user.is_authenticated)

        correct_tab_response = self.client.post(
            reverse('login'),
            {'email': admin_user.email, 'password': 'correct-password', 'role_tab': 'admin'},
        )
        self.assertRedirects(correct_tab_response, '/admin/')


class NotificationCleanupTests(TestCase):
    def test_cleanup_deletes_only_current_users_notifications(self):
        role = Rol.objects.create(nombre='Adolescente')
        user = Usuario.objects.create_user(
            username='usuario',
            password='test-password',
            rol=role,
        )
        other_user = Usuario.objects.create_user(
            username='otro-usuario',
            password='test-password',
            rol=role,
        )
        Notificacion.objects.create(
            usuario=user,
            titulo='Notificación propia',
            mensaje='Mensaje',
            tipo='recurso',
        )
        Notificacion.objects.create(
            usuario=other_user,
            titulo='Notificación ajena',
            mensaje='Mensaje',
            tipo='recurso',
        )
        self.client.force_login(user)

        response = self.client.post(reverse('limpiar_notificaciones'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'ok')
        self.assertFalse(Notificacion.objects.filter(usuario=user).exists())
        self.assertTrue(Notificacion.objects.filter(usuario=other_user).exists())

    def test_cleanup_requires_post(self):
        response = self.client.get(reverse('limpiar_notificaciones'))

        self.assertEqual(response.status_code, 405)


class ThemedChatRoomTests(TestCase):
    def setUp(self):
        professional_role = Rol.objects.create(nombre='Profesional')
        adolescent_role = Rol.objects.create(nombre='Adolescente')
        self.professional_user = Usuario.objects.create_user(
            username='chat-professional',
            email='chat-professional@example.com',
            password='chat-password',
            rol=professional_role,
        )
        self.professional = Profesional.objects.create(
            usuario=self.professional_user,
            especialidad=Especialidad.objects.create(nombre='Psicología'),
            documento_identidad='CHAT-PRO-1',
            estado='Activo',
        )
        self.adolescents = [
            Usuario.objects.create_user(
                username=f'chat-user-{number}',
                email=f'chat-user-{number}@example.com',
                password='chat-password',
                rol=adolescent_role,
            )
            for number in range(1, 4)
        ]

    def _create_room(self, max_participants=25):
        self.client.force_login(self.professional_user)
        response = self.client.post(
            reverse('salas_chat'),
            {
                'accion': 'crear_sala',
                'nombre': 'Espacio de apoyo',
                'tema': 'salud_mental',
                'descripcion': 'Conversación moderada',
                'max_participantes': max_participants,
            },
        )
        room = SalaChat.objects.get()
        self.assertRedirects(response, reverse('detalle_sala_chat', args=(room.pk,)))
        return room

    def test_only_active_professionals_create_thematic_rooms(self):
        room = self._create_room(max_participants=12)

        self.assertEqual(room.tema, 'salud_mental')
        self.assertEqual(room.nombre, 'Espacio de apoyo')
        self.assertEqual(room.estado, 'activa')
        self.assertEqual(room.max_participantes, 12)
        self.assertEqual(room.creador, self.professional)
        self.assertTrue(
            SalaParticipante.objects.filter(
                sala=room,
                usuario=self.professional_user,
                rol_en_sala='profesional',
            ).exists()
        )

        self.client.force_login(self.adolescents[0])
        response = self.client.post(
            reverse('salas_chat_usuario'),
            {
                'accion': 'crear_sala',
                'nombre': 'No autorizada',
                'tema': 'cuidado',
                'max_participantes': 25,
            },
        )

        self.assertRedirects(response, reverse('salas_chat_usuario'))
        self.assertEqual(SalaChat.objects.count(), 1)

    def test_room_capacity_is_read_only_and_expulsion_blocks_rejoining(self):
        room = self._create_room(max_participants=2)
        for adolescent in self.adolescents[:2]:
            self.client.force_login(adolescent)
            response = self.client.get(reverse('detalle_sala_chat_usuario', args=(room.pk,)))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(
                SalaParticipante.objects.filter(sala=room, usuario=adolescent).exists()
            )

        self.client.force_login(self.adolescents[2])
        full_response = self.client.get(reverse('detalle_sala_chat_usuario', args=(room.pk,)))
        self.assertEqual(full_response.status_code, 200)
        self.assertTrue(full_response.context['room_is_full'])
        self.assertFalse(full_response.context['can_send_message'])
        self.assertFalse(
            SalaParticipante.objects.filter(sala=room, usuario=self.adolescents[2]).exists()
        )

        expelled_member = SalaParticipante.objects.get(sala=room, usuario=self.adolescents[0])
        self.client.force_login(self.professional_user)
        moderation_url = reverse('detalle_sala_chat', args=(room.pk,))
        self.client.post(
            moderation_url,
            {
                'accion': 'silenciar_participante',
                'participante_id': expelled_member.pk,
            },
        )
        expelled_member.refresh_from_db()
        self.assertIsNotNone(expelled_member.silenciado_hasta)
        self.client.post(
            moderation_url,
            {
                'accion': 'expulsar_participante',
                'participante_id': expelled_member.pk,
            },
        )
        expelled_member.refresh_from_db()
        self.assertTrue(expelled_member.expulsado)

        self.client.force_login(self.adolescents[0])
        expelled_response = self.client.get(reverse('detalle_sala_chat_usuario', args=(room.pk,)))
        self.assertRedirects(expelled_response, reverse('salas_chat_usuario'))
        self.assertTrue(
            SalaParticipante.objects.get(sala=room, usuario=self.adolescents[0]).expulsado
        )

        room.estado = 'cerrada'
        room.save(update_fields=('estado',))
        closed_response = self.client.get(reverse('detalle_sala_chat_usuario', args=(room.pk,)))
        self.assertEqual(closed_response.status_code, 404)

    def test_room_owner_can_pause_and_update_capacity(self):
        room = self._create_room(max_participants=12)
        update_response = self.client.post(
            reverse('detalle_sala_chat', args=(room.pk,)),
            {
                'accion': 'actualizar_sala',
                'estado': 'pausada',
                'max_participantes': 20,
            },
        )
        self.assertRedirects(update_response, reverse('detalle_sala_chat', args=(room.pk,)))
        room.refresh_from_db()
        self.assertEqual(room.estado, 'pausada')
        self.assertEqual(room.max_participantes, 20)

        self.client.force_login(self.adolescents[0])
        paused_response = self.client.get(
            reverse('detalle_sala_chat_usuario', args=(room.pk,)),
        )
        self.assertEqual(paused_response.status_code, 200)
        self.assertFalse(paused_response.context['can_send_message'])

    def test_send_rate_limit_moderation_and_polling(self):
        room = self._create_room()
        self.client.force_login(self.adolescents[0])
        self.client.get(reverse('detalle_sala_chat_usuario', args=(room.pk,)))
        send_url = reverse('detalle_sala_chat_usuario', args=(room.pk,))
        for number in range(6):
            self.client.post(
                send_url,
                {'accion': 'enviar_mensaje', 'contenido': f'Mensaje {number}'},
            )
        self.assertEqual(Mensaje.objects.filter(sala=room, autor=self.adolescents[0]).count(), 5)

        message = Mensaje.objects.filter(sala=room, autor=self.adolescents[0]).first()
        self.client.force_login(self.professional_user)
        self.client.post(
            reverse('detalle_sala_chat', args=(room.pk,)),
            {'accion': 'fijar_mensaje', 'mensaje_id': message.pk},
        )
        message.refresh_from_db()
        self.assertTrue(message.fijado)

        poll = self.client.get(reverse('sala_chat_poll', args=(room.pk,)), {'after': 0})
        self.assertEqual(poll.status_code, 200)
        self.assertEqual(len(poll.json()['messages']), 5)
        newest_id = poll.json()['messages'][-1]['id']
        next_poll = self.client.get(
            reverse('sala_chat_poll', args=(room.pk,)),
            {'after': newest_id},
        )
        self.assertEqual(next_poll.json()['messages'], [])

        self.client.post(
            reverse('detalle_sala_chat', args=(room.pk,)),
            {'accion': 'eliminar_mensaje', 'mensaje_id': message.pk},
        )
        message.refresh_from_db()
        self.assertTrue(message.eliminado)
        self.assertFalse(message.fijado)

    def test_attachment_signature_size_and_room_access_are_enforced(self):
        room = self._create_room()
        self.client.force_login(self.adolescents[0])
        room_url = reverse('detalle_sala_chat_usuario', args=(room.pk,))
        self.client.get(room_url)

        invalid_upload = SimpleUploadedFile(
            'fake.png',
            b'not an image',
            content_type='image/png',
        )
        self.client.post(
            room_url,
            {
                'accion': 'enviar_mensaje',
                'contenido': '',
                'archivo': invalid_upload,
            },
        )
        self.assertFalse(Mensaje.objects.filter(sala=room).exists())

        oversized_upload = SimpleUploadedFile(
            'large.png',
            b'\x89PNG\r\n\x1a\n' + b'\x00' * (5 * 1024 * 1024),
            content_type='image/png',
        )
        self.client.post(
            room_url,
            {
                'accion': 'enviar_mensaje',
                'contenido': '',
                'archivo': oversized_upload,
            },
        )
        self.assertFalse(Mensaje.objects.filter(sala=room).exists())

        valid_upload = SimpleUploadedFile(
            'tiny.png',
            b'\x89PNG\r\n\x1a\n' + b'\x00' * 12,
            content_type='image/png',
        )
        self.client.post(
            room_url,
            {
                'accion': 'enviar_mensaje',
                'contenido': '',
                'archivo': valid_upload,
            },
        )
        message = Mensaje.objects.get(sala=room)
        self.assertTrue(message.archivo.name.startswith('salas/'))
        self.addCleanup(message.archivo.storage.delete, message.archivo.name)
        attachment_url = reverse('sala_chat_adjunto', args=(room.pk, message.pk))
        attachment_response = self.client.get(attachment_url)
        self.assertEqual(attachment_response.status_code, 200)
        attachment_response.close()

        self.client.force_login(self.adolescents[1])
        other_user_response = self.client.get(attachment_url)
        self.assertEqual(other_user_response.status_code, 200)
        other_user_response.close()

        participant = SalaParticipante.objects.get(sala=room, usuario=self.adolescents[0])
        participant.expulsado = True
        participant.save(update_fields=('expulsado',))
        self.client.force_login(self.adolescents[0])
        self.assertEqual(self.client.get(attachment_url).status_code, 404)


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='PrevenApp <no-reply@example.com>',
)
class PasswordResetFlowTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_user(
            username='reset-user',
            email='reset@example.com',
            correo='reset@example.com',
            password='Initial-password-123!',
            is_staff=True,
        )
        self.request_url = reverse('password_reset_request')
        self.verify_url = reverse('password_reset_verify')
        self.confirm_url = reverse('password_reset_confirm')

    def _request_code(self):
        response = self.client.post(self.request_url, {'email': self.user.email})
        self.assertRedirects(response, self.verify_url)
        self.assertEqual(len(mail.outbox), 1)
        code = re.search(r'(?<!\d)\d{6}(?!\d)', mail.outbox[-1].body).group()
        return PasswordResetCode.objects.get(user=self.user), code

    def test_request_response_does_not_disclose_unknown_email(self):
        response = self.client.post(
            self.request_url,
            {'email': 'unknown@example.com'},
            follow=True,
        )

        self.assertContains(
            response,
            'Si el correo está registrado, te hemos enviado un código de verificación.',
        )
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(PasswordResetCode.objects.exists())

    def test_valid_code_changes_password_and_preserves_account_flags(self):
        self.user.set_unusable_password()
        self.user.save(update_fields=('password',))
        reset_code, code = self._request_code()
        self.assertNotEqual(reset_code.code_hash, code)

        invalid_response = self.client.post(
            self.verify_url,
            {'code': '000000' if code != '000000' else '999999'},
        )
        self.assertEqual(invalid_response.status_code, 200)
        reset_code.refresh_from_db()
        self.assertEqual(reset_code.attempts, 1)

        verified_response = self.client.post(self.verify_url, {'code': code})
        self.assertRedirects(verified_response, self.confirm_url)
        reset_code.refresh_from_db()
        self.assertTrue(reset_code.is_used)

        weak_response = self.client.post(
            self.confirm_url,
            {'new_password1': '12345678', 'new_password2': '12345678'},
        )
        self.assertEqual(weak_response.status_code, 200)
        self.assertContains(weak_response, 'demasiado común.')

        response = self.client.post(
            self.confirm_url,
            {'new_password1': 'N3w!SecurePass55', 'new_password2': 'N3w!SecurePass55'},
        )

        self.assertRedirects(response, reverse('login'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('N3w!SecurePass55'))
        self.assertTrue(self.user.is_active)
        self.assertTrue(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)
        self.assertNotIn('password_reset_grant', self.client.session)

    def test_code_expires_and_five_wrong_attempts_exhaust_it(self):
        reset_code, code = self._request_code()
        reset_code.expires_at = timezone.now() - timedelta(seconds=1)
        reset_code.save(update_fields=('expires_at',))

        expired_response = self.client.post(self.verify_url, {'code': code})
        self.assertEqual(expired_response.status_code, 200)
        self.assertNotIn('password_reset_grant', self.client.session)
        reset_code.refresh_from_db()
        self.assertEqual(reset_code.attempts, 1)

        reset_code.expires_at = timezone.now() + timedelta(minutes=10)
        reset_code.save(update_fields=('expires_at',))
        for _ in range(5):
            wrong_code = '000000' if code != '000000' else '999999'
            self.client.post(self.verify_url, {'code': wrong_code})

        reset_code.refresh_from_db()
        self.assertEqual(reset_code.attempts, 5)
        exhausted_response = self.client.post(self.verify_url, {'code': code})
        self.assertEqual(exhausted_response.status_code, 200)
        self.assertNotIn('password_reset_grant', self.client.session)

    def test_resend_obeys_cooldown_and_invalidates_previous_code(self):
        old_code, _ = self._request_code()

        throttled_response = self.client.post(reverse('password_reset_resend'))
        self.assertRedirects(throttled_response, self.verify_url)
        self.assertEqual(len(mail.outbox), 1)

        session = self.client.session
        session['password_reset_last_sent'] = timezone.now().timestamp() - 61
        session.save()
        resend_response = self.client.post(reverse('password_reset_resend'))

        self.assertRedirects(resend_response, self.verify_url)
        self.assertEqual(len(mail.outbox), 2)
        old_code.refresh_from_db()
        self.assertTrue(old_code.is_used)
        self.assertEqual(PasswordResetCode.objects.filter(user=self.user, is_used=False).count(), 1)

    def test_mail_failure_is_logged_without_changing_neutral_response(self):
        with patch(
            'app_prevenapp.views.send_mail',
            side_effect=OSError('SMTP unavailable'),
        ), self.assertLogs('app_prevenapp.views', level='ERROR'):
            response = self.client.post(self.request_url, {'email': self.user.email}, follow=True)

        self.assertContains(
            response,
            'Si el correo está registrado, te hemos enviado un código de verificación.',
        )
        self.assertTrue(PasswordResetCode.objects.filter(user=self.user).exists())
