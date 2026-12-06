from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    Categoria,
    Cita,
    Chat,
    Especialidad,
    Mensaje,
    Notificacion,
    Profesional,
    Rol,
    SalaChat,
    Tip,
    Usuario,
)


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
            titulo=f"Sala #{sala.idSala_chat}: {sala.tema}",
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
            mensaje='Mensaje de hoy',
            fecha=ahora,
        )
        Mensaje.objects.create(
            chat=chat_sala,
            usuario=self.professional_user,
            mensaje='Respuesta de hoy',
            fecha=ahora,
        )
        Mensaje.objects.create(
            chat=chat_sala,
            usuario=self.patient,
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
