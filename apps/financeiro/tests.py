from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.cadastros.models import Fornecedor
from apps.empresas.models import Empresa
from apps.financeiro.models import BaixaFinanceira, CategoriaFinanceira, Lancamento
from apps.financeiro.selectors import (
    fluxo_caixa,
    lancamento_listar,
    lancamento_obter_por_id,
    lancamentos_vencidos,
)
from apps.financeiro.services import (
    lancamento_baixar,
    lancamento_cancelar,
    lancamento_criar,
)
from apps.usuarios.models import Usuario

HOJE = date.today()


@pytest.fixture
def cenario(db):
    empresa_a = Empresa.objects.create(nome='Empresa A Ltda', cnpj='11111111000101')
    empresa_b = Empresa.objects.create(nome='Empresa B Ltda', cnpj='22222222000102')
    usuario_a = Usuario.objects.create_user(
        email='fin_a@empresaa.test', nome='Fin A', password='senha-segura-test-a',
        empresa=empresa_a, pode_ver_financeiro=True,
    )
    usuario_b = Usuario.objects.create_user(
        email='fin_b@empresab.test', nome='Fin B', password='senha-segura-test-b',
        empresa=empresa_b, pode_ver_financeiro=True,
    )
    return empresa_a, empresa_b, usuario_a, usuario_b


def _categoria(empresa, nome='Geral', tipo=CategoriaFinanceira.TIPO_DESPESA):
    return CategoriaFinanceira.objects.create(empresa=empresa, nome=nome, tipo=tipo)


def _conta(empresa, valor='100.00', tipo=Lancamento.TIPO_PAGAR, venc=None, **kw):
    tipo_cat = (
        CategoriaFinanceira.TIPO_DESPESA
        if tipo == Lancamento.TIPO_PAGAR
        else CategoriaFinanceira.TIPO_RECEITA
    )
    categoria = kw.pop('categoria', None) or CategoriaFinanceira.objects.get_or_create(
        empresa=empresa, nome='Cat', tipo=tipo_cat
    )[0]
    return lancamento_criar(
        empresa=empresa,
        tipo=tipo,
        descricao=kw.pop('descricao', 'Conta'),
        categoria=categoria,
        valor=Decimal(valor),
        data_emissao=HOJE - timedelta(days=30),
        data_vencimento=venc or HOJE + timedelta(days=5),
        **kw,
    )


@pytest.mark.django_db
def test_empresa_obrigatoria():
    with pytest.raises(ValidationError):
        CategoriaFinanceira.objects.create(nome='X', tipo='despesa')
    with pytest.raises(ValidationError):
        Lancamento.objects.create(
            tipo='pagar', descricao='x', valor=Decimal('1.00'),
            data_emissao=HOJE, data_vencimento=HOJE,
        )


@pytest.mark.django_db
def test_categoria_unica_por_empresa_nome_tipo(cenario):
    a, b, _, _ = cenario
    _categoria(a, 'Aluguel')
    _categoria(b, 'Aluguel')  # outra empresa pode
    _categoria(a, 'Aluguel', CategoriaFinanceira.TIPO_RECEITA)  # outro tipo pode
    with pytest.raises(IntegrityError), transaction.atomic():
        _categoria(a, 'Aluguel')


@pytest.mark.django_db
def test_categoria_de_outra_empresa_rejeitada(cenario):
    a, b, _, _ = cenario
    cat_b = _categoria(b)
    with pytest.raises(ValidationError):
        _conta(a, categoria=cat_b)


@pytest.mark.django_db
def test_fornecedor_de_outra_empresa_rejeitado(cenario):
    a, b, _, _ = cenario
    forn_b = Fornecedor.objects.create(
        empresa=b, nome='Forn B', tipo_pessoa='PJ', cpf_cnpj='11222333000181'
    )
    with pytest.raises(ValidationError):
        _conta(a, fornecedor=forn_b)


@pytest.mark.django_db
def test_float_rejeitado(cenario):
    a, _, _, _ = cenario
    cat = _categoria(a)
    with pytest.raises(ValidationError):
        lancamento_criar(
            empresa=a, tipo='pagar', descricao='f', categoria=cat, valor=10.5,
            data_emissao=HOJE, data_vencimento=HOJE,
        )
    with pytest.raises(ValidationError):
        Lancamento.objects.create(
            empresa=a, tipo='pagar', descricao='f', categoria=cat, valor=10.5,
            data_emissao=HOJE, data_vencimento=HOJE,
        )
    conta = _conta(a)
    with pytest.raises(ValidationError):
        lancamento_baixar(empresa=a, lancamento_id=conta.pk, valor=10.5)


@pytest.mark.django_db
def test_valor_deve_ser_positivo(cenario):
    a, _, _, _ = cenario
    with pytest.raises(ValidationError):
        _conta(a, valor='0.00')


@pytest.mark.django_db
def test_baixa_parcial_e_total_atualizam_status(cenario):
    a, _, _, _ = cenario
    conta = _conta(a, valor='100.00')
    lancamento_baixar(empresa=a, lancamento_id=conta.pk, valor=Decimal('40.00'),
                      forma_pagamento='pix')
    conta.refresh_from_db()
    assert conta.status == Lancamento.STATUS_PARCIAL
    assert conta.valor_baixado == Decimal('40.00')
    assert conta.saldo == Decimal('60.00')
    lancamento_baixar(empresa=a, lancamento_id=conta.pk, valor=Decimal('60.00'))
    conta.refresh_from_db()
    assert conta.status == Lancamento.STATUS_PAGA
    assert conta.saldo == Decimal('0.00')
    assert conta.baixas.count() == 2
    with pytest.raises(ValidationError):  # já quitada
        lancamento_baixar(empresa=a, lancamento_id=conta.pk, valor=Decimal('1.00'))


@pytest.mark.django_db
def test_baixa_maior_que_saldo_rejeitada(cenario):
    a, _, _, _ = cenario
    conta = _conta(a, valor='100.00')
    with pytest.raises(ValidationError):
        lancamento_baixar(empresa=a, lancamento_id=conta.pk, valor=Decimal('100.01'))
    conta.refresh_from_db()
    assert conta.status == Lancamento.STATUS_ABERTA
    assert conta.valor_baixado == Decimal('0.00')
    assert not BaixaFinanceira.objects.exists()


@pytest.mark.django_db
def test_baixa_de_outra_empresa_rejeitada(cenario):
    a, b, _, _ = cenario
    conta_b = _conta(b)
    with pytest.raises(ValidationError):
        lancamento_baixar(empresa=a, lancamento_id=conta_b.pk, valor=Decimal('10.00'))


@pytest.mark.django_db
def test_vencidas_identificadas(cenario):
    a, b, _, _ = cenario
    vencida = _conta(a, descricao='Vencida', venc=HOJE - timedelta(days=3))
    _conta(a, descricao='No prazo', venc=HOJE + timedelta(days=3))
    paga = _conta(a, descricao='Paga vencida', venc=HOJE - timedelta(days=3))
    lancamento_baixar(empresa=a, lancamento_id=paga.pk, valor=Decimal('100.00'))
    parcial = _conta(a, descricao='Parcial vencida', venc=HOJE - timedelta(days=1))
    lancamento_baixar(empresa=a, lancamento_id=parcial.pk, valor=Decimal('10.00'))
    _conta(b, descricao='Vencida B', venc=HOJE - timedelta(days=9))

    ids = set(lancamentos_vencidos(a).values_list('descricao', flat=True))
    assert ids == {'Vencida', 'Parcial vencida'}
    assert vencida.vencida is True
    paga.refresh_from_db()
    assert paga.vencida is False


@pytest.mark.django_db
def test_fluxo_caixa_previsto_x_realizado(cenario):
    a, b, _, _ = cenario
    ini, fim = HOJE - timedelta(days=10), HOJE + timedelta(days=10)
    rec = _conta(a, '500.00', Lancamento.TIPO_RECEBER, venc=HOJE)
    _conta(a, '200.00', Lancamento.TIPO_RECEBER, venc=HOJE + timedelta(days=1))
    pag = _conta(a, '300.00', Lancamento.TIPO_PAGAR, venc=HOJE)
    _conta(a, '999.00', Lancamento.TIPO_PAGAR, venc=HOJE + timedelta(days=30))  # fora
    _conta(b, '777.00', Lancamento.TIPO_RECEBER, venc=HOJE)  # outro tenant
    lancamento_baixar(empresa=a, lancamento_id=rec.pk, valor=Decimal('450.50'),
                      data_baixa=HOJE)
    lancamento_baixar(empresa=a, lancamento_id=pag.pk, valor=Decimal('100.25'),
                      data_baixa=HOJE - timedelta(days=1))
    lancamento_baixar(empresa=a, lancamento_id=pag.pk, valor=Decimal('50.00'),
                      data_baixa=fim + timedelta(days=5))  # baixa fora do período

    f = fluxo_caixa(a, ini, fim)
    assert f['receitas'] == {'previsto': Decimal('700.00'), 'realizado': Decimal('450.50')}
    assert f['despesas'] == {'previsto': Decimal('300.00'), 'realizado': Decimal('100.25')}
    assert f['saldo_previsto'] == Decimal('400.00')
    assert f['saldo_realizado'] == Decimal('350.25')
    assert all(
        isinstance(v, Decimal)
        for v in (f['saldo_previsto'], f['saldo_realizado'], f['receitas']['previsto'])
    )


@pytest.mark.django_db
def test_isolamento_multi_tenant_selectors_e_views(client, cenario):
    a, b, user_a, user_b = cenario
    conta_a = _conta(a, descricao='Conta A')
    conta_b = _conta(b, descricao='Conta B')

    assert list(lancamento_listar(a, Lancamento.TIPO_PAGAR)) == [conta_a]
    assert lancamento_obter_por_id(a, conta_b.pk) is None

    client.force_login(user_a)
    resp = client.get(reverse('financeiro:pagar_lista'))
    assert resp.status_code == 200
    assert 'Conta A' in resp.content.decode()
    assert 'Conta B' not in resp.content.decode()

    url_b = reverse('financeiro:baixar', args=[conta_b.pk])
    assert client.get(url_b).status_code == 404
    resp = client.post(url_b, {
        'valor': '10.00', 'data_baixa': HOJE.isoformat(), 'forma_pagamento': 'pix',
    })
    assert resp.status_code == 404
    conta_b.refresh_from_db()
    assert conta_b.valor_baixado == Decimal('0.00')


@pytest.mark.django_db
def test_view_baixar_e_criar(client, cenario):
    a, _, user_a, _ = cenario
    client.force_login(user_a)
    cat = _categoria(a, 'Fornecedores')
    resp = client.post(reverse('financeiro:pagar_criar'), {
        'descricao': 'Luz', 'categoria': cat.pk, 'valor': '80.00',
        'data_emissao': HOJE.isoformat(),
        'data_vencimento': (HOJE + timedelta(days=5)).isoformat(),
    })
    assert resp.status_code == 302
    conta = Lancamento.objects.get(descricao='Luz')
    assert conta.empresa == a and conta.valor == Decimal('80.00')

    resp = client.post(reverse('financeiro:baixar', args=[conta.pk]), {
        'valor': '30.00', 'data_baixa': HOJE.isoformat(), 'forma_pagamento': 'pix',
    })
    assert resp.status_code == 302
    conta.refresh_from_db()
    assert conta.status == Lancamento.STATUS_PARCIAL

    resp = client.get(reverse('financeiro:pagar_lista') + '?status=parcial')
    assert 'Luz' in resp.content.decode()
    resp = client.get(reverse('financeiro:pagar_lista') + '?status=aberta')
    assert 'Luz' not in resp.content.decode()
    assert client.get(reverse('financeiro:fluxo_caixa')).status_code == 200


@pytest.mark.django_db
def test_view_categoria_de_outra_empresa_rejeitada(client, cenario):
    a, b, user_a, _ = cenario
    cat_b = _categoria(b)
    client.force_login(user_a)
    resp = client.post(reverse('financeiro:pagar_criar'), {
        'descricao': 'Invasão', 'categoria': cat_b.pk, 'valor': '10.00',
        'data_emissao': HOJE.isoformat(), 'data_vencimento': HOJE.isoformat(),
    })
    assert resp.status_code == 200  # form inválido
    assert not Lancamento.objects.filter(descricao='Invasão').exists()


URLS = [
    'financeiro:pagar_lista', 'financeiro:receber_lista', 'financeiro:pagar_criar',
    'financeiro:receber_criar', 'financeiro:categoria_lista',
    'financeiro:categoria_criar', 'financeiro:fluxo_caixa',
]


@pytest.mark.django_db
@pytest.mark.parametrize('nome', URLS)
def test_modulo_desligado_ou_sem_permissao_403(client, cenario, nome):
    a, _, user_a, _ = cenario
    client.force_login(user_a)
    assert client.get(reverse(nome)).status_code == 200

    user_a.pode_ver_financeiro = False
    user_a.save()
    assert client.get(reverse(nome)).status_code == 403

    user_a.pode_ver_financeiro = True
    user_a.save()
    a.modulo_financeiro = False
    a.save()
    assert client.get(reverse(nome)).status_code == 403


@pytest.mark.django_db
def test_baixar_exige_modulo_e_login(client, cenario):
    a, _, user_a, _ = cenario
    conta = _conta(a)
    url = reverse('financeiro:baixar', args=[conta.pk])
    assert client.get(url).status_code == 302  # login
    a.modulo_financeiro = False
    a.save()
    client.force_login(user_a)
    assert client.get(url).status_code == 403


@pytest.mark.django_db
def test_lancamento_cancelar_aberto_e_fluxo_caixa(cenario):
    a, _, user_a, _ = cenario
    conta = _conta(a, valor='150.00', tipo=Lancamento.TIPO_RECEBER, venc=HOJE)
    cancelado = lancamento_cancelar(
        empresa=a, lancamento_id=conta.pk, motivo='Desistência do cliente', usuario=user_a
    )
    assert cancelado.status == Lancamento.STATUS_CANCELADA
    assert cancelado.atualizado_por == user_a
    assert 'Desistência do cliente' in cancelado.observacoes
    fluxo = fluxo_caixa(a, HOJE, HOJE)
    assert fluxo['receitas']['previsto'] == Decimal('0.00')

    with pytest.raises(ValidationError, match='já está cancelado'):
        lancamento_cancelar(empresa=a, lancamento_id=conta.pk, usuario=user_a)


@pytest.mark.django_db
def test_lancamento_cancelar_rejeita_com_baixa_e_outro_tenant(cenario):
    a, b, user_a, user_b = cenario
    conta_parcial = _conta(a, valor='100.00', tipo=Lancamento.TIPO_RECEBER)
    lancamento_baixar(
        empresa=a, lancamento_id=conta_parcial.pk, valor=Decimal('20.00'), usuario=user_a
    )
    with pytest.raises(ValidationError, match='baixa registrada'):
        lancamento_cancelar(empresa=a, lancamento_id=conta_parcial.pk, usuario=user_a)

    conta_paga = _conta(a, valor='50.00', tipo=Lancamento.TIPO_RECEBER)
    lancamento_baixar(
        empresa=a, lancamento_id=conta_paga.pk, valor=Decimal('50.00'), usuario=user_a
    )
    with pytest.raises(ValidationError, match='baixa registrada'):
        lancamento_cancelar(empresa=a, lancamento_id=conta_paga.pk, usuario=user_a)

    conta_a = _conta(a, valor='80.00', tipo=Lancamento.TIPO_RECEBER)
    with pytest.raises(ValidationError, match='não encontrado'):
        lancamento_cancelar(empresa=b, lancamento_id=conta_a.pk, usuario=user_b)

    with pytest.raises(ValidationError, match='usuário informado'):
        lancamento_cancelar(empresa=a, lancamento_id=conta_a.pk, usuario=user_b)

    conta_a.refresh_from_db()
    assert conta_a.status == Lancamento.STATUS_ABERTA
