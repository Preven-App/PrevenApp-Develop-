"""
Django settings for pr_prevenapp project.
"""
import os
import logging
from pathlib import Path

import dotenv
from django.templatetags.static import static
from django.urls import reverse_lazy
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

# BASE_DIR is the src directory; the local .env lives at the project root.
BASE_DIR = Path(__file__).resolve().parent.parent
dotenv.load_dotenv(BASE_DIR.parent / '.env')

DEBUG = os.environ.get('DEBUG', 'True').strip().lower() == 'true'

# API de Groq para el chatbot (se carga desde .env o variable de entorno)
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

# Configuración del backend SMTP de Gmail
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 465
EMAIL_USE_SSL = True
EMAIL_USE_TLS = False
EMAIL_TIMEOUT = 10

EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '').strip()
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '').strip()
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', '').strip() or (
    f'PrevenApp <{EMAIL_HOST_USER}>'
    if EMAIL_HOST_USER
    else 'PrevenApp <no-reply@localhost>'
)

EMAIL_CREDENTIALS_CONFIGURED = bool(EMAIL_HOST_USER and EMAIL_HOST_PASSWORD)
if DEBUG and not EMAIL_CREDENTIALS_CONFIGURED:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
    logging.getLogger(__name__).warning(
        'SMTP sin credenciales completas: se usará el backend de consola en desarrollo.'
    )
else:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    if not EMAIL_CREDENTIALS_CONFIGURED:
        logging.getLogger(__name__).error(
            'Falta EMAIL_HOST_USER o EMAIL_HOST_PASSWORD; los envíos SMTP fallarán hasta configurar ambas variables.'
        )

# Redirección por defecto después del login (fallback)
LOGIN_REDIRECT_URL = '/'
# Redirección por defecto después del login social (Google)
SOCIALACCOUNT_LOGIN_REDIRECT_URL = '/'
ACCOUNT_ADAPTER = 'app_prevenapp.adapters.MyAccountAdapter'
SOCIALACCOUNT_ADAPTER = 'app_prevenapp.adapters.MySocialAccountAdapter'

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = 'django-insecure-ai7)%991s6i3*zwt#56=6kf0v4m8b-d%hq-t7l*x2$t8$39bcy'

# SECURITY WARNING: don't run with debug turned on in production!
ALLOWED_HOSTS = []

# Application definition
INSTALLED_APPS = [
    'unfold',  # <-- Debe ir antes de django.contrib.admin
    'app_prevenapp.apps.AppPrevenappConfig',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sites',

    # Allauth
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    'allauth.socialaccount.providers.google',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'allauth.account.middleware.AccountMiddleware',
]

ROOT_URLCONF = 'pr_prevenapp.urls'
SOCIALACCOUNT_ADAPTER = 'app_prevenapp.adapters.MySocialAccountAdapter'

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APP": {
            "client_id": os.environ.get("GOOGLE_CLIENT_ID"),
            "secret": os.environ.get("GOOGLE_SECRET_KEY"),
            "key": ""
        },
        "SCOPE": [
            "profile",
            "email",
        ],
        "AUTH_PARAMS": {
            "access_type": "online",
            "prompt": "select_account",
        },
    }
}

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.csrf',
                'app_prevenapp.context_processors.notificaciones_context', 
            ],
        },
    },
]

WSGI_APPLICATION = 'pr_prevenapp.wsgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'es-co'
TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / "static"]

# Archivos multimedia
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / "media"

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
]

SITE_ID = 1
LOGIN_REDIRECT_URL = 'servicios'
LOGOUT_REDIRECT_URL = 'login'

AUTH_USER_MODEL = 'app_prevenapp.Usuario'

# ==========================================
# CONFIGURACIÓN DE DJANGO UNFOLD
# ==========================================
UNFOLD = {
    "DASHBOARD_CALLBACK": "app_prevenapp.dashboard.callback",
    "STYLES": [
        lambda request: static("css/custom_admin.css"),
    ],
    "SITE_TITLE": "PrevenApp Admin",
    "SITE_HEADER": "PrevenApp",
    "SITE_SUBHEADER": "Panel de Administración",
    "SITE_SYMBOL": "health_and_safety",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": True,
    "THEME": "auto",
    "COLORS": {
        "base": {
            "50": "oklch(98.5% .002 247.839)",
            "100": "oklch(96.7% .003 264.542)",
            "200": "oklch(92.8% .006 264.531)",
            "300": "oklch(87.2% .01 258.338)",
            "400": "oklch(70.7% .022 261.325)",
            "500": "oklch(55.1% .027 264.364)",
            "600": "oklch(44.6% .03 256.802)",
            "700": "oklch(37.3% .034 259.733)",
            "800": "oklch(27.8% .033 256.848)",
            "900": "oklch(21% .034 264.665)",
            "950": "oklch(13% .028 261.692)",
        },
        "primary": {
            "500": "168 85 247",
            "600": "147 51 234",
            "700": "126 34 206",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": _("Principal"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Dashboard"),
                        "icon": "dashboard",
                        "link": reverse_lazy("admin:index"),
                    },
                    {
                        "title": _("Solicitudes profesionales"),
                        "icon": "pending_actions",
                        "link": format_lazy(
                            "{}?estado__exact=Pendiente",
                            reverse_lazy("admin:app_prevenapp_profesional_changelist"),
                        ),
                    },
                ],
            },
            {
                "title": _("Gestión de Personas"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Usuarios"),
                        "icon": "group",
                        "link": reverse_lazy("admin:app_prevenapp_usuario_changelist"),
                    },
                    {
                        "title": _("Profesionales"),
                        "icon": "medical_services",
                        "link": reverse_lazy("admin:app_prevenapp_profesional_changelist"),
                    },
                ],
            },
            {
                "title": _("Contenido y Recursos"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Categorías"),
                        "icon": "category",
                        "link": reverse_lazy("admin:app_prevenapp_categoria_changelist"),
                    },
                    {
                        "title": _("Actividades Lúdicas"),
                        "icon": "sports_esports",
                        "link": reverse_lazy("admin:app_prevenapp_actividad_changelist"),
                    },
                ],
            },
        ],
    },
}