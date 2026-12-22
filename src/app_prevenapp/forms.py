from django import forms

from .models import SalaChat
from .validators import validate_chat_attachment


class PasswordResetRequestForm(forms.Form):
    email = forms.EmailField(
        label='Correo electrónico',
        widget=forms.EmailInput(attrs={
            'autocomplete': 'email',
            'placeholder': 'Correo electrónico',
            'required': True,
        }),
    )


class PasswordResetCodeForm(forms.Form):
    code = forms.RegexField(
        regex=r'^\d{6}$',
        label='Código de verificación',
        error_messages={'invalid': 'Ingresa el código de 6 dígitos.'},
        widget=forms.TextInput(attrs={
            'autocomplete': 'one-time-code',
            'inputmode': 'numeric',
            'maxlength': '6',
            'placeholder': '123456',
            'required': True,
        }),
    )


class SalaChatCreateForm(forms.ModelForm):
    class Meta:
        model = SalaChat
        fields = ('nombre', 'tema', 'descripcion', 'max_participantes')
        labels = {
            'nombre': 'Nombre de la sala',
            'tema': 'Tema',
            'descripcion': 'Descripción',
            'max_participantes': 'Máximo de participantes',
        }
        widgets = {
            'nombre': forms.TextInput(attrs={'maxlength': 100, 'required': True}),
            'descripcion': forms.Textarea(attrs={'rows': 2, 'maxlength': 1000}),
            'max_participantes': forms.NumberInput(attrs={'min': 2, 'max': 100}),
        }


class SalaEstadoForm(forms.Form):
    estado = forms.ChoiceField(choices=SalaChat.ESTADOS, label='Estado')
    max_participantes = forms.IntegerField(
        min_value=2,
        max_value=100,
        label='Máximo de participantes',
    )


class MensajeSalaForm(forms.Form):
    contenido = forms.CharField(
        required=False,
        max_length=2000,
        label='Mensaje',
        widget=forms.TextInput(attrs={
            'maxlength': 2000,
            'placeholder': 'Escribe un mensaje seguro...',
            'autocomplete': 'off',
        }),
    )
    archivo = forms.FileField(
        required=False,
        label='Adjunto',
        validators=[validate_chat_attachment],
        widget=forms.ClearableFileInput(attrs={
            'accept': '.pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp',
        }),
    )

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get('contenido', '').strip() and not cleaned_data.get('archivo'):
            raise forms.ValidationError('Escribe un mensaje o adjunta un archivo.')
        return cleaned_data
