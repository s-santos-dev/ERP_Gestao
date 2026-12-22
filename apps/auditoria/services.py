from .models import LogAuditoria


def registrar_auditoria(
    usuario,
    acao: str,
    app_label: str,
    model_name: str,
    objeto_id: str = '',
    descricao: str = '',
    dados_antes: dict | None = None,
    dados_depois: dict | None = None,
    ip_address: str | None = None,
    user_agent: str = '',
    empresa=None,
) -> LogAuditoria:
    """
    Registra uma ação no log de auditoria.
    Deve ser chamado por signals ou explicitamente por serviços.
    """
    empresa_final = empresa if empresa is not None else getattr(usuario, 'empresa', None)
    return LogAuditoria.objects.create(
        usuario=usuario,
        empresa=empresa_final,
        acao=acao,
        app_label=app_label,
        model_name=model_name,
        objeto_id=str(objeto_id) if objeto_id else '',
        descricao=descricao,
        dados_antes=dados_antes or {},
        dados_depois=dados_depois or {},
        ip_address=ip_address or None,
        user_agent=user_agent or '',
    )
