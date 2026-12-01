from django.test import TestCase
from django.urls import reverse

from .models import (
    Categoria,
    Especialidad,
    Notificacion,
    Profesional,
    Rol,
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
