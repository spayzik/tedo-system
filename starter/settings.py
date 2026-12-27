import os,sys
from pathlib import Path
from secrets import token_urlsafe
SECRET_KEY=os.getenv('FC_SECRET') or (token_urlsafe(48) if 'test' in sys.argv else os.environ['FC_SECRET'])
DEBUG=False
ALLOWED_HOSTS=['localhost','127.0.0.1']
INSTALLED_APPS=['django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','control']
MIDDLEWARE=['django.middleware.security.SecurityMiddleware','django.contrib.sessions.middleware.SessionMiddleware','django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','django.middleware.clickjacking.XFrameOptionsMiddleware']
ROOT_URLCONF='control.api'
DEFAULT_AUTO_FIELD='django.db.models.BigAutoField'
LANGUAGE_CODE='ru'
USE_TZ=True
TIME_ZONE='Europe/Moscow'
SESSION_COOKIE_HTTPONLY=True
SESSION_COOKIE_SAMESITE='Lax'
SESSION_COOKIE_SECURE=CSRF_COOKIE_SECURE=os.getenv('FC_LOCAL_HTTP')!='1'
SESSION_COOKIE_AGE=28800
DATA_UPLOAD_MAX_MEMORY_SIZE=262144
DATABASES={'default':{'ENGINE':'django.db.backends.postgresql','NAME':os.getenv('PGDATABASE','fc')}}

BASE=Path(__file__).parent
ENV=os.getenv('FC_ENV','test' if 'test' in sys.argv else 'dev')
if ENV not in {'test','dev','pilot','production'}: raise RuntimeError('Проверьте окружение')
if ENV in ('production','pilot'):
    if not os.getenv('PGDATABASE') or len(SECRET_KEY)<40 or not SESSION_COOKIE_SECURE: raise RuntimeError('Требуются PostgreSQL, TLS и отдельный секрет')
    SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')
    SECURE_HSTS_SECONDS=31536000
    SECURE_SSL_REDIRECT=ENV=='production'
ALLOWED_HOSTS+=os.getenv('FC_HOSTS','').split(',')
PUBLIC=os.getenv('FC_ORIGIN','http://localhost:3100')
CSRF_TRUSTED_ORIGINS=[PUBLIC]
SECURE_REFERRER_POLICY='no-referrer'
SESSION_COOKIE_NAME='fc_session'
MEDIA_ROOT=os.getenv('FC_STORAGE',str(BASE.parent/'private'))
FILE_UPLOAD_MAX_MEMORY_SIZE=1048576
FILE_UPLOAD_PERMISSIONS=0o600
EMAIL_HOST=os.getenv('FC_MAIL','127.0.0.1')
EMAIL_PORT=1025
EMAIL_TIMEOUT=4
DEFAULT_FROM_EMAIL='control@pilot.invalid'
MIDDLEWARE.insert(0,'control.security.Headers')
MIDDLEWARE.insert(2,'whitenoise.middleware.WhiteNoiseMiddleware')
WHITENOISE_ROOT=BASE.parent/'web'/'dist'
CSRF_FAILURE_VIEW='control.security.denied'
LOGGING={'version':1,'disable_existing_loggers':False,'handlers':{'sink':{'class':'logging.NullHandler'}},'loggers':{n:{'handlers':['sink'],'propagate':False} for n in ('django.request','django.security','httpx','httpcore')}}
if os.getenv('PGDATABASE') and ENV!='test':
    DATABASES['default']['CONN_MAX_AGE']=60
    DATABASES['default']['CONN_HEALTH_CHECKS']=True
FILE_UPLOAD_HANDLERS=['control.security.LimitedUpload','django.core.files.uploadhandler.MemoryFileUploadHandler','django.core.files.uploadhandler.TemporaryFileUploadHandler']
DATA_UPLOAD_MAX_NUMBER_FILES=1
if ENV=='production':
    if not os.getenv('FC_HOSTS') or not PUBLIC.startswith('https://'):raise RuntimeError('Задайте закрытый адрес')
    SECURE_HSTS_INCLUDE_SUBDOMAINS=True
