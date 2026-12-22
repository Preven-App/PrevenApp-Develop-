from django import forms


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
