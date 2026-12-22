import pytest
from django.urls import reverse

from apps.auditoria.models import LogAuditoria
from apps.auditoria.selectors import auditoria_listar_por_empresa
from apps.auditoria.signals import get_current_user_and_request
from apps.cadastros.models import Cliente
from apps.cadastros.services import cliente_criar
from apps.empresas.models import Empresa
from apps.usuarios.models import Usuario

CPF_A = '52998224725'
CPF_B = '11144477735'


@pytest.fixture
def ambiente_auditoria(db):
    empresa_a = Empresa.objects.create(
        nome='Empresa A Ltda', cnpj='11111111000101', modulo_vendas=True
    )
    empresa_b = Empresa.objects.create(
        nome='Empresa B Ltda', cnpj='22222222000102', modulo_vendas=True
    )
    usuario_a = Usuario.objects.create_user(
        email='aud_a@empresaa.test',
        nome='Auditor A',
        password='senha-segura-test-a',
        empresa=empresa_a,
        pode_vender=True,
    )
    usuario_b = Usuario.objects.create_user(
        email='aud_b@empresab.test',
        nome='Auditor B',
        password='senha-segura-test-b',
        empresa=empresa_b,
        pode_vender=True,
    )
    return empresa_a, empresa_b, usuario_a, usuario_b


@pytest.mark.django_db
def test_auditoria_criar_editar_e_desativar_cadastro_via_http_com_ip_e_isolamento(
    client, ambiente_auditoria
):
    empresa_a, empresa_b, usuario_a, usuario_b = ambiente_auditoria

    client.force_login(usuario_a)
    meta = {
        'REMOTE_ADDR': '198.51.100.10',
        'HTTP_USER_AGENT': 'DemoBrowser/1.0',
    }

    # Criar cliente via HTTP
    resp_criar = client.post(
        reverse('cadastros:cliente_criar'),
        {
            'tipo_pessoa': 'PF',
            'cpf_cnpj': CPF_A,
            'nome': 'Cliente Original',
        },
        **meta,
    )
    assert resp_criar.status_code == 302
    cliente_a = Cliente.objects.para_empresa(empresa_a).get(cpf_cnpj=CPF_A)

    # Editar cliente via HTTP
    resp_editar = client.post(
        reverse('cadastros:cliente_editar', args=[cliente_a.pk]),
        {
            'tipo_pessoa': 'PF',
            'cpf_cnpj': CPF_A,
            'nome': 'Cliente Editado',
        },
        **meta,
    )
    assert resp_editar.status_code == 302

    # Desativar (soft-delete) cliente via HTTP
    resp_desativar = client.post(
        reverse('cadastros:cliente_desativar', args=[cliente_a.pk]),
        **meta,
    )
    assert resp_desativar.status_code == 302

    logs_a_cliente = list(
        auditoria_listar_por_empresa(empresa_a, model_name='cliente').order_by(
            'criado_em'
        )
    )
    assert [log.acao for log in logs_a_cliente] == ['CRIAR', 'ATUALIZAR', 'DESATIVAR']

    log_criar, log_atualizar, log_desativar = logs_a_cliente
    for log in logs_a_cliente:
        assert log.empresa_id == empresa_a.id
        assert log.usuario_id == usuario_a.id
        assert log.objeto_id == str(cliente_a.pk)
        assert log.ip_address == '198.51.100.10'
        assert log.user_agent == 'DemoBrowser/1.0'

    assert log_criar.dados_antes == {}
    assert log_criar.dados_depois['nome'] == 'Cliente Original'
    assert log_atualizar.dados_antes['nome'] == 'Cliente Original'
    assert log_atualizar.dados_depois['nome'] == 'Cliente Editado'
    assert log_desativar.dados_antes['ativo'] is True
    assert log_desativar.dados_depois['ativo'] is False

    # Isolamento multi-tenant nos logs
    cliente_b = cliente_criar(
        empresa=empresa_b,
        nome='Cliente B Isolado',
        tipo_pessoa='PF',
        cpf_cnpj=CPF_B,
        usuario=usuario_b,
    )
    assert not auditoria_listar_por_empresa(empresa_a, model_name='cliente').filter(
        objeto_id=str(cliente_b.pk)
    ).exists()
    assert auditoria_listar_por_empresa(empresa_b, model_name='cliente').filter(
        objeto_id=str(cliente_b.pk)
    ).exists()
    assert not auditoria_listar_por_empresa(empresa_b, model_name='cliente').filter(
        objeto_id=str(cliente_a.pk)
    ).exists()


@pytest.mark.django_db
def test_auditoria_nao_registra_senha_e_limpa_contexto_thread_local(
    client, ambiente_auditoria
):
    empresa_a, _, usuario_a, _ = ambiente_auditoria

    # Logs de Usuario nunca devem conter o campo sensível password
    logs_user = LogAuditoria.objects.filter(
        model_name='usuario', objeto_id=str(usuario_a.pk)
    )
    assert logs_user.exists()
    for log in logs_user:
        assert 'password' not in log.dados_antes
        assert 'password' not in log.dados_depois

    # IP inválido no X-Forwarded-For não quebra requisição nem auditoria
    client.force_login(usuario_a)
    resp = client.post(
        reverse('cadastros:cliente_criar'),
        {
            'tipo_pessoa': 'PF',
            'cpf_cnpj': CPF_A,
            'nome': 'Cliente IP Ruim',
        },
        HTTP_X_FORWARDED_FOR='nao-e-um-ip',
    )
    assert resp.status_code == 302
    log_cliente = auditoria_listar_por_empresa(
        empresa_a, acao='CRIAR', model_name='cliente'
    ).first()
    assert log_cliente is not None
    assert log_cliente.ip_address is None

    # Thread-local limpo ao final da requisição
    assert get_current_user_and_request() == (None, None, '')
