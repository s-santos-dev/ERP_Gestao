import threading
import uuid
from datetime import date, datetime
from decimal import Decimal

from django.db.models.fields.files import FieldFile
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .services import registrar_auditoria

APPS_IGNORADOS = {'auditoria', 'admin', 'auth', 'contenttypes', 'sessions', 'migrations'}
CAMPOS_SENSIVEIS = {'password'}

_thread_locals = threading.local()


def set_audit_request(request) -> None:
    """Armazena a requisição atual no thread-local para uso pelos signals."""
    _thread_locals.request = request


def clear_audit_context() -> None:
    """Limpa o contexto de auditoria ao final da requisição."""
    if hasattr(_thread_locals, 'request'):
        delattr(_thread_locals, 'request')


def get_current_user_and_request():
    """Retorna (usuario, ip_address, user_agent) da requisição atual."""
    request = getattr(_thread_locals, 'request', None)
    if request is None:
        return None, None, ''
    user = getattr(request, 'user', None)
    usuario = user if user is not None and getattr(user, 'is_authenticated', False) else None
    return (
        usuario,
        getattr(request, 'ip_address', None),
        getattr(request, 'user_agent', '') or '',
    )


def _serializar_valor(valor):
    if valor is None or isinstance(valor, (bool, int, str)):
        return valor
    if isinstance(valor, (Decimal, uuid.UUID)):
        return str(valor)
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, FieldFile):
        return valor.name or ''
    return str(valor)


def _serializar_instancia(instance) -> dict:
    dados = {}
    for field in instance._meta.concrete_fields:
        if field.name in CAMPOS_SENSIVEIS:
            continue
        dados[field.name] = _serializar_valor(getattr(instance, field.attname, None))
    return dados


def _resolver_empresa(sender, instance, *, deletando: bool = False):
    if sender._meta.app_label == 'empresas' and sender._meta.model_name == 'empresa':
        return None if deletando else instance
    if getattr(instance, 'empresa_id', None) is not None:
        return instance.empresa
    return None


def _resolver_usuario(sender, instance, usuario_ctx, *, deletando: bool = False):
    usuario = usuario_ctx
    if usuario is None and getattr(instance, 'atualizado_por_id', None) is not None:
        usuario = instance.atualizado_por
    elif usuario is None and getattr(instance, 'criado_por_id', None) is not None:
        usuario = instance.criado_por
    if (
        deletando
        and sender._meta.app_label == 'usuarios'
        and sender._meta.model_name == 'usuario'
        and usuario is not None
        and usuario.pk == instance.pk
    ):
        return None
    return usuario


@receiver(pre_save)
def auditoria_pre_save(sender, instance, raw=False, **kwargs):
    """Captura estado anterior antes de salvar para preencher dados_antes."""
    if raw or sender._meta.app_label in APPS_IGNORADOS:
        return
    if instance._state.adding or instance.pk is None:
        return
    anterior = sender._base_manager.filter(pk=instance.pk).first()
    if anterior is not None:
        instance._auditoria_dados_antes = _serializar_instancia(anterior)


@receiver(post_save)
def auditoria_post_save(sender, instance, created, raw=False, **kwargs):
    """Registra criação, atualização ou desativação (soft-delete) com snapshot."""
    if raw or sender._meta.app_label in APPS_IGNORADOS:
        return

    usuario_ctx, ip, agent = get_current_user_and_request()
    dados_depois = _serializar_instancia(instance)

    if created:
        acao = 'CRIAR'
        dados_antes = {}
    else:
        dados_antes = getattr(instance, '_auditoria_dados_antes', {})
        if hasattr(instance, '_auditoria_dados_antes'):
            delattr(instance, '_auditoria_dados_antes')
        if dados_antes.get('ativo') is True and dados_depois.get('ativo') is False:
            acao = 'DESATIVAR'
        else:
            acao = 'ATUALIZAR'

    empresa = _resolver_empresa(sender, instance)
    usuario = _resolver_usuario(sender, instance, usuario_ctx)

    registrar_auditoria(
        usuario=usuario,
        empresa=empresa,
        acao=acao,
        app_label=sender._meta.app_label,
        model_name=sender._meta.model_name,
        objeto_id=str(instance.pk),
        descricao=str(instance),
        dados_antes=dados_antes,
        dados_depois=dados_depois,
        ip_address=ip,
        user_agent=agent,
    )


@receiver(post_delete)
def auditoria_post_delete(sender, instance, **kwargs):
    """Registra deleção física de registros com snapshot anterior."""
    if sender._meta.app_label in APPS_IGNORADOS:
        return

    usuario_ctx, ip, agent = get_current_user_and_request()
    dados_antes = _serializar_instancia(instance)
    empresa = _resolver_empresa(sender, instance, deletando=True)
    usuario = _resolver_usuario(sender, instance, usuario_ctx, deletando=True)

    registrar_auditoria(
        usuario=usuario,
        empresa=empresa,
        acao='DELETAR',
        app_label=sender._meta.app_label,
        model_name=sender._meta.model_name,
        objeto_id=str(instance.pk),
        descricao=str(instance),
        dados_antes=dados_antes,
        dados_depois={},
        ip_address=ip,
        user_agent=agent,
    )
