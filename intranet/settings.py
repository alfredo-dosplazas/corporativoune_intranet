import ctypes

import django.db.models
import environ
import os

from pathlib import Path

from kombu import Queue

env = environ.Env(
    # set casting, default value
    DEBUG=(bool, False)
)

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

environ.Env.read_env(os.path.join(BASE_DIR, '.env'))

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.0/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env('SECRET_KEY')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env('DEBUG')

ALLOWED_HOSTS = env('ALLOWED_HOSTS', default='127.0.0.1,localhost').strip().split(',')
CSRF_TRUSTED_ORIGINS = env('CSRF_TRUSTED_ORIGINS').strip().split(',')

# Application definition

INSTALLED_APPS = [
    'daphne',

    'dal',
    'dal_select2',
    'django.contrib.humanize',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'channels',
    'django_cotton',
    'crispy_forms',
    'django_tables2',
    'extra_views',
    'django_filters',
    'import_export',
    'django_htmx',
    'widget_tweaks',
    'django_celery_results',
    'django_celery_beat',
    'rangefilter',
    'pwa',
    'inertia',
    'django_vite',
    'django_js_reverse',
    'debug_toolbar',
    'tinymce',
    'django_watchfiles',

    'apps.ad',
    'apps.explorador',
    'apps.custom_auth',
    'apps.asistencias',
    'apps.core',
    'apps.cumpleanios',
    'apps.slack',
    'apps.auditoria',
    'apps.rrhh',
    'apps.papeleria',
    'apps.directorio',
    'apps.destajos',
    'apps.fotos',
    'apps.monitoreo_servicios',
    'apps.compras',
    'apps.refacciones_servicios',
    'apps.evidencias_moldes',
    'apps.resguardos',
    'apps.regalos',
    'apps.votaciones',

    'apps.noi',
    'apps.sae',
    'apps.interfaz_sae_coi',
    'apps.listas_precios',
    'apps.infopantallas',

    'apps.zabbix',

    'apps.vs_erp',

    'apps.gestor_smb',

    'apps.whatsapp',

    'apps.codigos_qr',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.auditoria.middleware.UserAccessLogMiddleware',
    'apps.auditoria.middleware.AuditMiddleware',
    'django_htmx.middleware.HtmxMiddleware',
    "debug_toolbar.middleware.DebugToolbarMiddleware",
]

AUTHENTICATION_BACKENDS = [
    'apps.core.backends.EmailOrUsernameModelBackend',
    'django.contrib.auth.backends.ModelBackend',
]

ROOT_URLCONF = 'intranet.urls'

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
                'apps.core.context_processors.app',
                'apps.core.context_processors.empresas',
                'apps.core.context_processors.empresa',
                'apps.core.context_processors.navbar_menu',
                'apps.core.context_processors.mobile_dock_menu',
                'apps.custom_auth.context_processors.impersonation_status',
            ],
        },
    },
]

WSGI_APPLICATION = 'intranet.wsgi.application'

# Database
# https://docs.djangoproject.com/en/6.0/ref/settings/#databases

DATABASES = {
    'default': env.db(),
    'intranet': env.db('INTRANET_DATABASE_URL'),
    'cetnet': {
        'ENGINE': 'mssql',
        'NAME': env('CETNET_DB_NAME'),
        'USER': env('CETNET_DB_USER'),
        'PASSWORD': env('CETNET_DB_PASSWORD'),
        'HOST': env('CETNET_DB_HOST'),
        'PORT': env('CETNET_DB_PORT', default='1433'),
        'OPTIONS': {
            'driver': env('CETNET_DB_DRIVER'),
        },
    },
    'vs_dp': {
        'ENGINE': 'mssql',
        'NAME': 'DOSPLAZAS',
        'USER': env('VS_USER'),
        'PASSWORD': env('VS_PASSWORD'),
        'HOST': env('VS_HOST'),
        'PORT': env('VS_PORT', default='1433'),
    },
    'vs_edificatium': {
        'ENGINE': 'mssql',
        'NAME': 'EDIFCATIUM',
        'USER': env('VS_USER'),
        'PASSWORD': env('VS_PASSWORD'),
        'HOST': env('VS_HOST'),
        'PORT': env('VS_PORT', default='1433'),
    },
    'vs_terba': {
        'ENGINE': 'mssql',
        'NAME': 'GITERBA',
        'USER': env('VS_USER'),
        'PASSWORD': env('VS_PASSWORD'),
        'HOST': env('VS_HOST'),
        'PORT': env('VS_PORT', default='1433'),
    },
    'vs_dp_2012': {
        'ENGINE': 'mssql',
        'NAME': 'DosPlazas',
        'USER': env('VS_2012_USER'),
        'PASSWORD': env('VS_2012_PASSWORD'),
        'HOST': env('VS_2012_HOST'),
        'PORT': env('VS_2012_PORT', default=''),
    },
    'vs_edificatium_2012': {
        'ENGINE': 'mssql',
        'NAME': 'PlazaG',
        'USER': env('VS_2012_USER'),
        'PASSWORD': env('VS_2012_PASSWORD'),
        'HOST': env('VS_2012_HOST'),
        'PORT': env('VS_2012_PORT', default=''),
    },
    'vs_terba_2012': {
        'ENGINE': 'mssql',
        'NAME': 'TERBA',
        'USER': env('VS_2012_USER'),
        'PASSWORD': env('VS_2012_PASSWORD'),
        'HOST': env('VS_2012_HOST'),
        'PORT': env('VS_2012_PORT', default=''),
    },
}

DATABASE_ROUTERS = ['intranet.routers.CoreRouter', 'apps.noi.routers.NOIDatabaseRouter']

DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
# https://docs.djangoproject.com/en/6.0/topics/i18n/

LANGUAGE_CODE = 'es-mx'

TIME_ZONE = 'America/Mexico_City'

USE_I18N = True

USE_TZ = True

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.0/howto/static-files/

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
]

COTTON_DIR = 'components'

DP_SERVER_ROOT = Path(env('DP_SERVER_ROOT'))
FP_SERVER_ROOT = Path(env('FP_SERVER_ROOT'))
FOTOS_ROOT = Path(env('FOTOS_ROOT'))
PROYECTOS_ROOT = Path(env('PROYECTOS_ROOT'))

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"

LOGOUT_REDIRECT_URL = "/"

EMAIL_USE_TLS = env('EMAIL_USE_TLS', default=True)
EMAIL_HOST = env('EMAIL_HOST')
EMAIL_PORT = env('EMAIL_PORT')
EMAIL_HOST_USER = env('EMAIL_HOST_USER')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD')
DEFAULT_FROM_EMAIL = env('EMAIL_DEFAULT_FROM_EMAIL')

CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 30 * 60
CELERY_ENABLE_UTC = True

CELERY_TASK_QUEUES = (
    Queue("intranet_default"),
    Queue("intranet_beat"),
)

CELERY_TASK_DEFAULT_QUEUE = "intranet_default"

CELERY_RESULT_BACKEND = 'django-db'

CRISPY_ALLOWED_TEMPLATE_PACKS = "daisyui5"
CRISPY_TEMPLATE_PACK = "daisyui5"

DJANGO_TABLES2_TEMPLATE = "django_tables2/daisyui5.html"

SLACK_BOT_TOKEN = env('SLACK_BOT_TOKEN')
SLACK_TEAM_ID = env('SLACK_TEAM_ID')

CCTV_USER = env('CCTV_USER')
CCTV_PASSWORD = env('CCTV_PASSWORD')

PBX_USER = env('PBX_USER')
PBX_PASSWORD = env('PBX_PASSWORD')

IDRAC_USER = env('IDRAC_USER')
IDRAC_PASSWORD = env('IDRAC_PASSWORD')

CORREO_SOPORTE_TI = env('CORREO_SOPORTE_TI', default='soporte@conecta410.com')

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,

    "formatters": {
        "simple": {
            "format": "[{levelname}] {name}: {message}",
            "style": "{",
        },
        "verbose": {
            "format": "[{asctime}] {levelname} {name} ({funcName}) :: {message}",
            "style": "{",
        },
    },

    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
        "signals_file": {
            "class": "logging.FileHandler",
            "filename": BASE_DIR / "logs/signals.log",
            "formatter": "verbose",
        },
    },

    # --- AGREGAR ESTO ---
    # El root logger actúa por defecto para cualquier archivo que no esté listado abajo
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    # --------------------

    "loggers": {
        "core.network": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "signals": {
            "handlers": ["console", "signals_file"],
            "level": "INFO",
            "propagate": False,
        },
        "auditoria.signals": {
            "handlers": ["console", "signals_file"],
            "level": "INFO",
            "propagate": False,
        },
        "monitoreo_servicios.services.pbx": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "monitoreo_servicios.services.idrac": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
    },
}

SESSION_COOKIE_DOMAIN = env("SESSION_COOKIE_DOMAIN", default=None)

SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_AGE = 60 * 24 * 60 * 60
SESSION_SAVE_EVERY_REQUEST = True

DOMINUM_HOST = env('DOMINUM_HOST')
DPSERVER_HOST = env('DPSERVER_HOST')

FIREBIRD_API_PATH = env('FIREBIRD_API_PATH')

FIREBIRD_DB_DOMINUM_PATH = env('FIREBIRD_DB_DOMINUM_PATH')
FIREBIRD_DB_ABRAHAM_PATH = env('FIREBIRD_DB_ABRAHAM_PATH')
FIREBIRD_DB_COI_PATH = env('FIREBIRD_DB_COI_PATH')

FIREBIRD_DB_USER = env('FIREBIRD_DB_USER')
FIREBIRD_DB_PASSWORD = env('FIREBIRD_DB_PASSWORD')

_client_lib = FIREBIRD_API_PATH
if _client_lib:
    from firebird.driver import driver_config

    driver_config.fb_client_library.value = _client_lib

DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000

PWA_APP_NAME = 'Intranet CorporativoUNE'
PWA_APP_DESCRIPTION = "Apps y Servicios Web internos del CorporativoUNE"
PWA_APP_THEME_COLOR = '#0A0302'
PWA_APP_BACKGROUND_COLOR = '#ffffff'
PWA_APP_DISPLAY = 'standalone'
PWA_APP_SCOPE = '/'
PWA_APP_ORIENTATION = 'any'
PWA_APP_START_URL = '/'
PWA_APP_STATUS_BAR_COLOR = 'default'
PWA_APP_ICONS = [
    {
        'src': '/static/img/app_icon_160x160.png',
        'sizes': '160x160'
    }
]
PWA_APP_ICONS_APPLE = [
    {
        'src': '/static/img/app_icon_160x160.png',
        'sizes': '160x160'
    }
]
PWA_APP_SPLASH_SCREEN = [
    # {
    #     'src': '/static/images/icons/splash-640x1136.png',
    #     'media': '(device-width: 320px) and (device-height: 568px) and (-webkit-device-pixel-ratio: 2)'
    # }
]
PWA_APP_DIR = 'ltr'
PWA_APP_LANG = 'es-MX'
PWA_APP_SHORTCUTS = [
    {
        'name': 'Directorio',
        'url': '/directorio',
        'description': 'Directorio corporativo',
    }
]
PWA_APP_SCREENSHOTS = [
    {
        'src': '/static/img/screenshots/mobile.jpg',
        'sizes': '720x1600',
        "type": "image/jpg"
    },
    {
        'src': '/static/img/screenshots/desktop.png',
        'sizes': '1919x946',
        "form_factor": "wide",
        "type": "image/png"
    }
]

APP_HOST = env('APP_HOST', default='http://localhost')
APP_PORT = env('APP_PORT', default=None)
APP_URL = f'{APP_HOST}:{APP_PORT}' if APP_PORT else APP_HOST

FIELD_ENCRYPTION_KEY = env('FIELD_ENCRYPTION_KEY')

INERTIA_LAYOUT = 'components/layouts/inertia.html'

DJANGO_VITE = {
    "default": {
        "dev_mode": DEBUG,
    }
}

INTERNAL_IPS = [
    "127.0.0.1",
    "localhost",
]

ASGI_APPLICATION = 'intranet.asgi.application'

RABBITMQ_HOST = os.getenv('RABBITMQ_HOST', 'localhost')
RABBITMQ_PORT = os.getenv('RABBITMQ_PORT', '5672')
RABBITMQ_USER = os.getenv('RABBITMQ_USER', 'guest')
RABBITMQ_PASS = os.getenv('RABBITMQ_PASSWORD', 'guest')

CELERY_WORKER_CANCEL_LONG_RUNNING_TASKS_ON_CONNECTION_LOSS = False
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'amqp://guest:guest@localhost:5672/')

CHANNEL_LAYERS_BACKEND = env(
    'CHANNEL_LAYERS_BACKEND',
    default='channels_rabbitmq.core.RabbitmqChannelLayer',
)
CHANNEL_LAYERS_HOSTS = [
    h.strip()
    for h in env('CHANNEL_LAYERS_HOSTS', default='amqp://guest:guest@localhost:5672/').split(',')
    if h.strip()
]

if CHANNEL_LAYERS_BACKEND == 'channels.layers.InMemoryChannelLayer':
    _channel_layer_config = {}
elif CHANNEL_LAYERS_BACKEND == 'channels_redis.core.RedisChannelLayer':
    _channel_layer_config = {
        'hosts': CHANNEL_LAYERS_HOSTS,
    }
else:
    _channel_layer_config = {
        'host': CHANNEL_LAYERS_HOSTS,
    }

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': CHANNEL_LAYERS_BACKEND,
        'CONFIG': _channel_layer_config,
    },
}

ONLYOFFICE_SERVER_URL = env('ONLYOFFICE_SERVER_URL',
                            default='http://localhost/')  # O la IP/dominio de tu servidor OnlyOffice
ONLYOFFICE_SECRET_KEY = env('ONLYOFFICE_SECRET_KEY')

ZABBIX_TOKEN = env('ZABBIX_TOKEN')
ZABBIX_API_URL = env('ZABBIX_API_URL')

WAHA_API_URL = env('WAHA_API_URL', default='http://localhost:3000')
WAHA_API_KEY = env('WAHA_API_KEY', default='')
WAHA_VERIFY_SSL = env('WAHA_VERIFY_SSL', cast=bool, default=True)
