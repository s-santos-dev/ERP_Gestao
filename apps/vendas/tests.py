from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.cadastros.services import cliente_criar, produto_criar
from apps.empresas.models import Empresa
from apps.estoque.models import MovimentacaoEstoque
from apps.estoque.selectors import movimentacao_listar, saldo_obter_por_produto
from apps.estoque.services import movimentacao_registrar
from apps.financeiro.models import Lancamento
from apps.financeiro.services import lancamento_baixar
from apps.usuarios.models import Usuario
from apps.vendas.models import ItemPedidoVenda, PedidoVenda
from apps.vendas.selectors import pedido_listar, pedido_obter_por_id
from apps.vendas.services import (
    item_adicionar,
    item_remover,
    pedido_cancelar,
    pedido_confirmar,
    pedido_criar,
)

CPF_A = '52998224725'
CPF_B = '11144477735'
HOJE = date.today()


@pytest.fixture
def ambiente_vendas(db):
    empresa_a = Empresa.objects.create(
        nome='Empresa A Ltda',
        cnpj='11111111000101',
        modulo_vendas=True,
        modulo_estoque=True,
        modulo_financeiro=True,
    )
    empresa_b = Empresa.objects.create(
        nome='Empresa B Ltda',
        cnpj='22222222000102',
        modulo_vendas=True,
        modulo_estoque=True,
        modulo_financeiro=True,
    )
    usuario_a = Usuario.objects.create_user(
        email='vend_a@empresaa.test',
        nome='Vendedor A',
        password='senha-segura-test-a',
        empresa=empresa_a,
        pode_vender=True,
        pode_gerenciar_estoque=True,
        pode_ver_financeiro=True,
    )
    usuario_b = Usuario.objects.create_user(
        email='vend_b@empresab.test',
        nome='Vendedor B',
        password='senha-segura-test-b',
        empresa=empresa_b,
        pode_vender=True,
        pode_gerenciar_estoque=True,
        pode_ver_financeiro=True,
    )
    cliente_a = cliente_criar(
        empresa=empresa_a, nome='Cliente A', tipo_pessoa='PF', cpf_cnpj=CPF_A, usuario=usuario_a
    )
    cliente_b = cliente_criar(
        empresa=empresa_b, nome='Cliente B', tipo_pessoa='PF', cpf_cnpj=CPF_B, usuario=usuario_b
    )
    prod_a1 = produto_criar(
        empresa=empresa_a,
        codigo='V-001',
        nome='Produto A1',
        preco_venda='100.00',
        preco_custo='50.00',
        usuario=usuario_a,
    )
    prod_a2 = produto_criar(
        empresa=empresa_a,
        codigo='V-002',
        nome='Produto A2',
        preco_venda='40.00',
        preco_custo='20.00',
        usuario=usuario_a,
    )
    prod_b = produto_criar(
        empresa=empresa_b,
        codigo='V-001',
        nome='Produto B',
        preco_venda='80.00',
        preco_custo='30.00',
        usuario=usuario_b,
    )
    movimentacao_registrar(
        empresa=empresa_a,
        produto=prod_a1,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='50.00',
        usuario=usuario_a,
    )
    movimentacao_registrar(
        empresa=empresa_a,
        produto=prod_a2,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='5',
        custo_unitario='20.00',
        usuario=usuario_a,
    )
    movimentacao_registrar(
        empresa=empresa_b,
        produto=prod_b,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='30.00',
        usuario=usuario_b,
    )
    return (
        empresa_a,
        empresa_b,
        usuario_a,
        usuario_b,
        cliente_a,
        cliente_b,
        prod_a1,
        prod_a2,
        prod_b,
    )


@pytest.mark.django_db
def test_empresa_obrigatoria_e_cross_tenant_rejeitado(ambiente_vendas):
    (
        empresa_a,
        _,
        usuario_a,
        usuario_b,
        cliente_a,
        cliente_b,
        prod_a1,
        _,
        prod_b,
    ) = ambiente_vendas

    with pytest.raises(ValidationError):
        PedidoVenda.objects.create(cliente=cliente_a)

    with pytest.raises(ValidationError):
        pedido_criar(empresa=empresa_a, cliente=cliente_b, usuario=usuario_a)

    with pytest.raises(ValidationError):
        pedido_criar(empresa=empresa_a, cliente=cliente_a, usuario=usuario_b)

    pedido = pedido_criar(empresa=empresa_a, cliente=cliente_a, usuario=usuario_a)

    with pytest.raises(ValidationError):
        ItemPedidoVenda.objects.create(
            pedido=pedido,
            produto=prod_a1,
            quantidade=Decimal('1.000'),
            preco_unitario=Decimal('10.00'),
        )

    with pytest.raises(ValidationError):
        item_adicionar(
            empresa=empresa_a,
            pedido_id=pedido.pk,
            produto=prod_b,
            quantidade='1',
            usuario=usuario_a,
        )

    with pytest.raises(ValidationError):
        item_adicionar(
            empresa=empresa_a,
            pedido_id=pedido.pk,
            produto=prod_a1,
            quantidade='1',
            usuario=usuario_b,
        )


@pytest.mark.django_db
def test_float_bool_rejeitados_e_calculo_total_com_descontos(ambiente_vendas):
    empresa_a, _, usuario_a, _, cliente_a, _, prod_a1, prod_a2, _ = ambiente_vendas

    with pytest.raises(ValidationError):
        pedido_criar(
            empresa=empresa_a, cliente=cliente_a, desconto=5.5, usuario=usuario_a
        )
    with pytest.raises(ValidationError):
        pedido_criar(
            empresa=empresa_a, cliente=cliente_a, desconto=True, usuario=usuario_a
        )

    pedido = pedido_criar(
        empresa=empresa_a,
        cliente=cliente_a,
        data_pedido=HOJE,
        desconto='10.00',
        usuario=usuario_a,
    )

    with pytest.raises(ValidationError):
        item_adicionar(
            empresa=empresa_a,
            pedido_id=pedido.pk,
            produto=prod_a1,
            quantidade=2.0,
            usuario=usuario_a,
        )
    with pytest.raises(ValidationError):
        item_adicionar(
            empresa=empresa_a,
            pedido_id=pedido.pk,
            produto=prod_a1,
            quantidade='1',
            preco_unitario=99.9,
            usuario=usuario_a,
        )
    with pytest.raises(ValidationError):
        item_adicionar(
            empresa=empresa_a,
            pedido_id=pedido.pk,
            produto=prod_a1,
            quantidade='1',
            desconto=False,
            usuario=usuario_a,
        )

    # Item 1: 2 x 100.00 (preco_venda padrão) - 15.00 = 185.00
    item1 = item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a1,
        quantidade='2',
        desconto='15.00',
        usuario=usuario_a,
    )
    assert item1.preco_unitario == Decimal('100.00')
    assert item1.subtotal == Decimal('185.00')

    # Produto repetido no mesmo pedido é rejeitado
    with pytest.raises(ValidationError, match='já está neste pedido'):
        item_adicionar(
            empresa=empresa_a,
            pedido_id=pedido.pk,
            produto=prod_a1,
            quantidade='1',
            usuario=usuario_a,
        )

    # Item 2: 3 x 35.00 (editado) - 5.00 = 100.00
    item2 = item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a2,
        quantidade='3',
        preco_unitario='35.00',
        desconto='5.00',
        usuario=usuario_a,
    )
    assert item2.subtotal == Decimal('100.00')

    pedido.refresh_from_db()
    # 185.00 + 100.00 - 10.00 (desconto total) = 275.00
    assert pedido.valor_total == Decimal('275.00')

    # Remover item recalcula valor_total: 185.00 - 10.00 = 175.00
    item_remover(
        empresa=empresa_a, pedido_id=pedido.pk, item_id=item2.pk, usuario=usuario_a
    )
    pedido.refresh_from_db()
    assert pedido.valor_total == Decimal('175.00')


@pytest.mark.django_db
def test_confirmar_baixa_estoque_cmv_e_gera_conta_a_receber(ambiente_vendas):
    empresa_a, _, usuario_a, _, cliente_a, _, prod_a1, prod_a2, _ = ambiente_vendas

    pedido = pedido_criar(
        empresa=empresa_a, cliente=cliente_a, data_pedido=HOJE, usuario=usuario_a
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a1,
        quantidade='2',
        usuario=usuario_a,
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a2,
        quantidade='1',
        usuario=usuario_a,
    )

    confirmado = pedido_confirmar(
        empresa=empresa_a, pedido_id=pedido.pk, usuario=usuario_a
    )
    assert confirmado.status == PedidoVenda.STATUS_CONFIRMADO
    assert confirmado.confirmado_em is not None
    assert confirmado.valor_total == Decimal('240.00')

    # Estoque baixado e CMV gravado
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('8.000')
    assert saldo_obter_por_produto(empresa_a, prod_a2).quantidade_atual == Decimal('4.000')
    mov_a1 = (
        movimentacao_listar(
            empresa_a, produto_id=prod_a1.id, tipo=MovimentacaoEstoque.TIPO_SAIDA
        )
        .filter(referencia=confirmado.referencia_unica)
        .get()
    )
    assert mov_a1.custo_unitario == Decimal('50.0000')

    # Conta a receber criada com vencimento padrão de 30 dias
    lanc = confirmado.lancamento_receber
    assert lanc is not None
    assert lanc.documento == confirmado.referencia_unica
    assert lanc.empresa == empresa_a
    assert lanc.tipo == Lancamento.TIPO_RECEBER
    assert lanc.cliente == cliente_a
    assert lanc.valor == Decimal('240.00')
    assert lanc.data_emissao == HOJE
    assert lanc.data_vencimento == HOJE + timedelta(days=30)
    assert lanc.status == Lancamento.STATUS_ABERTA

    # Confirmar duas vezes é erro
    with pytest.raises(ValidationError, match='rascunho'):
        pedido_confirmar(empresa=empresa_a, pedido_id=pedido.pk, usuario=usuario_a)

    # À vista (dias_vencimento=0)
    pedido_vista = pedido_criar(
        empresa=empresa_a, cliente=cliente_a, data_pedido=HOJE, usuario=usuario_a
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido_vista.pk,
        produto=prod_a1,
        quantidade='1',
        usuario=usuario_a,
    )
    confirmado_vista = pedido_confirmar(
        empresa=empresa_a,
        pedido_id=pedido_vista.pk,
        dias_vencimento=0,
        usuario=usuario_a,
    )
    assert confirmado_vista.lancamento_receber.data_vencimento == HOJE


@pytest.mark.django_db
def test_estoque_insuficiente_atomicidade_total(ambiente_vendas):
    empresa_a, _, usuario_a, _, cliente_a, _, prod_a1, prod_a2, _ = ambiente_vendas

    pedido = pedido_criar(
        empresa=empresa_a, cliente=cliente_a, data_pedido=HOJE, usuario=usuario_a
    )
    # prod_a1 tem 10 em estoque (OK); prod_a2 tem 5 em estoque (insuficiente para 6)
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a1,
        quantidade='2',
        usuario=usuario_a,
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a2,
        quantidade='6',
        usuario=usuario_a,
    )

    with pytest.raises(ValidationError, match='Produto A2'):
        pedido_confirmar(empresa=empresa_a, pedido_id=pedido.pk, usuario=usuario_a)

    pedido.refresh_from_db()
    assert pedido.status == PedidoVenda.STATUS_RASCUNHO
    assert pedido.lancamento_receber is None
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('10.000')
    assert saldo_obter_por_produto(empresa_a, prod_a2).quantidade_atual == Decimal('5.000')
    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).filter(
        tipo=MovimentacaoEstoque.TIPO_SAIDA
    ).exists()
    assert not Lancamento.objects.para_empresa(empresa_a).exists()


@pytest.mark.django_db
def test_cancelar_rascunho_e_confirmado_e_bloquear_com_baixa(ambiente_vendas):
    empresa_a, _, usuario_a, _, cliente_a, _, prod_a1, _, _ = ambiente_vendas

    # Rascunho cancela direto
    p_rascunho = pedido_criar(empresa=empresa_a, cliente=cliente_a, usuario=usuario_a)
    pedido_cancelar(
        empresa=empresa_a, pedido_id=p_rascunho.pk, motivo='Desistência', usuario=usuario_a
    )
    p_rascunho.refresh_from_db()
    assert p_rascunho.status == PedidoVenda.STATUS_CANCELADO
    with pytest.raises(ValidationError, match='rascunho'):
        pedido_confirmar(empresa=empresa_a, pedido_id=p_rascunho.pk, usuario=usuario_a)

    # Confirmado sem baixa: estorna estoque (AJUSTE_POSITIVO) e cancela lançamento
    pedido = pedido_criar(
        empresa=empresa_a, cliente=cliente_a, data_pedido=HOJE, usuario=usuario_a
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a1,
        quantidade='4',
        usuario=usuario_a,
    )
    pedido_confirmar(empresa=empresa_a, pedido_id=pedido.pk, usuario=usuario_a)
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('6.000')

    cancelado = pedido_cancelar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        motivo='Erro de digitação',
        usuario=usuario_a,
    )
    assert cancelado.status == PedidoVenda.STATUS_CANCELADO
    assert cancelado.cancelado_em is not None
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('10.000')
    cancelado.lancamento_receber.refresh_from_db()
    assert cancelado.lancamento_receber.status == Lancamento.STATUS_CANCELADA
    assert (
        movimentacao_listar(
            empresa_a, produto_id=prod_a1.id, tipo=MovimentacaoEstoque.TIPO_SAIDA
        )
        .filter(referencia=cancelado.referencia_unica)
        .count()
        == 1
    )
    assert (
        movimentacao_listar(
            empresa_a,
            produto_id=prod_a1.id,
            tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
        )
        .filter(referencia=cancelado.referencia_unica)
        .count()
        == 1
    )

    # Confirmado com baixa registrada: cancelamento rejeitado
    pedido_pago = pedido_criar(
        empresa=empresa_a, cliente=cliente_a, data_pedido=HOJE, usuario=usuario_a
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido_pago.pk,
        produto=prod_a1,
        quantidade='2',
        usuario=usuario_a,
    )
    pedido_pago = pedido_confirmar(empresa=empresa_a, pedido_id=pedido_pago.pk, usuario=usuario_a)
    lancamento_baixar(
        empresa=empresa_a,
        lancamento_id=pedido_pago.lancamento_receber_id,
        valor=Decimal('50.00'),
        usuario=usuario_a,
    )
    with pytest.raises(ValidationError, match='baixa registrada'):
        pedido_cancelar(
            empresa=empresa_a, pedido_id=pedido_pago.pk, usuario=usuario_a
        )
    pedido_pago.refresh_from_db()
    assert pedido_pago.status == PedidoVenda.STATUS_CONFIRMADO
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('8.000')


@pytest.mark.django_db
def test_isolamento_multi_tenant_selectors_e_views_e_403(client, ambiente_vendas):
    (
        empresa_a,
        empresa_b,
        usuario_a,
        usuario_b,
        cliente_a,
        cliente_b,
        prod_a1,
        _,
        prod_b,
    ) = ambiente_vendas

    pedido_a = pedido_criar(empresa=empresa_a, cliente=cliente_a, usuario=usuario_a)
    item_a = item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido_a.pk,
        produto=prod_a1,
        quantidade='1',
        usuario=usuario_a,
    )
    pedido_b = pedido_criar(empresa=empresa_b, cliente=cliente_b, usuario=usuario_b)
    item_b = item_adicionar(
        empresa=empresa_b,
        pedido_id=pedido_b.pk,
        produto=prod_b,
        quantidade='1',
        usuario=usuario_b,
    )

    assert list(pedido_listar(empresa_a)) == [pedido_a]
    assert list(pedido_listar(empresa_b)) == [pedido_b]
    assert pedido_obter_por_id(empresa_a, pedido_b.pk) is None

    client.force_login(usuario_a)
    resp_lista = client.get(reverse('vendas:pedido_lista'))
    assert resp_lista.status_code == 200
    assert pedido_a.codigo in resp_lista.content.decode()
    assert pedido_b.codigo not in resp_lista.content.decode()

    assert client.get(reverse('vendas:pedido_detalhe', args=[pedido_b.pk])).status_code == 404
    assert client.get(reverse('vendas:pedido_confirmar', args=[pedido_b.pk])).status_code == 404
    assert client.get(reverse('vendas:pedido_cancelar', args=[pedido_b.pk])).status_code == 404
    assert (
        client.post(
            reverse('vendas:item_adicionar', args=[pedido_b.pk]),
            {'produto': str(prod_a1.id), 'quantidade': '1.000', 'desconto': '0.00'},
        ).status_code
        == 404
    )
    assert (
        client.post(
            reverse('vendas:item_remover', args=[pedido_b.pk, item_b.pk])
        ).status_code
        == 404
    )

    # Fluxo HTTP completo na própria empresa
    resp_novo = client.post(
        reverse('vendas:pedido_criar'),
        {
            'cliente': str(cliente_a.id),
            'data_pedido': HOJE.isoformat(),
            'desconto': '0.00',
            'observacoes': 'Pedido via HTTP',
        },
    )
    assert resp_novo.status_code == 302
    novo_id = resp_novo.url.rstrip('/').split('/')[-1]
    resp_add = client.post(
        reverse('vendas:item_adicionar', args=[novo_id]),
        {'produto': str(prod_a1.id), 'quantidade': '1.000', 'desconto': '0.00'},
    )
    assert resp_add.status_code == 302
    resp_conf = client.post(
        reverse('vendas:pedido_confirmar', args=[novo_id]),
        {'dias_vencimento': '30'},
    )
    assert resp_conf.status_code == 302
    assert pedido_obter_por_id(empresa_a, novo_id).status == PedidoVenda.STATUS_CONFIRMADO

    # Permissões e módulo desligado -> 403
    sem_perm = Usuario.objects.create_user(
        email='sem_vend@empresaa.test',
        nome='Sem Vender',
        password='senha-segura-test-c',
        empresa=empresa_a,
        pode_vender=False,
    )
    sem_empresa = Usuario.objects.create_user(
        email='sem_emp_vend@test.local',
        nome='Sem Empresa',
        password='senha-segura-test-d',
        pode_vender=True,
    )

    rotas = [
        reverse('vendas:pedido_lista'),
        reverse('vendas:pedido_criar'),
        reverse('vendas:pedido_detalhe', args=[pedido_a.pk]),
        reverse('vendas:pedido_confirmar', args=[pedido_a.pk]),
        reverse('vendas:pedido_cancelar', args=[pedido_a.pk]),
    ]
    for user in (sem_perm, sem_empresa):
        client.force_login(user)
        for rota in rotas:
            assert client.get(rota).status_code == 403
    assert (
        client.post(reverse('vendas:item_remover', args=[pedido_a.pk, item_a.pk])).status_code
        == 403
    )

    empresa_a.modulo_vendas = False
    empresa_a.save()
    client.force_login(usuario_a)
    for rota in rotas:
        assert client.get(rota).status_code == 403


@pytest.mark.django_db
def test_cancelar_pedido_com_lancamento_ja_cancelado_manualmente(ambiente_vendas):
    from apps.financeiro.services import lancamento_cancelar

    empresa_a, _, usuario_a, _, cliente_a, _, prod_a1, _, _ = ambiente_vendas

    pedido = pedido_criar(
        empresa=empresa_a, cliente=cliente_a, data_pedido=HOJE, usuario=usuario_a
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a1,
        quantidade='3',
        usuario=usuario_a,
    )
    pedido = pedido_confirmar(empresa=empresa_a, pedido_id=pedido.pk, usuario=usuario_a)
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('7.000')

    # Cancela o lançamento manualmente pelo serviço do financeiro
    lancamento_cancelar(
        empresa=empresa_a,
        lancamento_id=pedido.lancamento_receber_id,
        motivo='Cancelamento manual no financeiro',
        usuario=usuario_a,
    )

    # lancamento_cancelar isolado continua recusando duplo cancelamento
    with pytest.raises(ValidationError, match='já está cancelado'):
        lancamento_cancelar(
            empresa=empresa_a,
            lancamento_id=pedido.lancamento_receber_id,
            usuario=usuario_a,
        )

    # pedido_cancelar conclui o cancelamento e estorna o estoque normalmente
    cancelado = pedido_cancelar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        motivo='Concluir cancelamento do pedido',
        usuario=usuario_a,
    )
    assert cancelado.status == PedidoVenda.STATUS_CANCELADO
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('10.000')
    cancelado.lancamento_receber.refresh_from_db()
    assert cancelado.lancamento_receber.status == Lancamento.STATUS_CANCELADA


@pytest.mark.django_db
def test_cancelar_pedido_com_produto_inativado_estorna_estoque(ambiente_vendas):
    empresa_a, _, usuario_a, _, cliente_a, _, prod_a1, _, _ = ambiente_vendas

    pedido = pedido_criar(
        empresa=empresa_a, cliente=cliente_a, data_pedido=HOJE, usuario=usuario_a
    )
    item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a1,
        quantidade='4',
        usuario=usuario_a,
    )
    pedido = pedido_confirmar(empresa=empresa_a, pedido_id=pedido.pk, usuario=usuario_a)
    assert saldo_obter_por_produto(empresa_a, prod_a1).quantidade_atual == Decimal('6.000')

    prod_a1.ativo = False
    prod_a1.save(update_fields=['ativo'])

    # Movimentação comum com produto inativo continua bloqueada
    with pytest.raises(ValidationError, match='produto inativo'):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=prod_a1,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='1',
            custo_unitario='50.00',
            usuario=usuario_a,
        )

    # Cancelamento do pedido estorna mesmo com produto inativo
    cancelado = pedido_cancelar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        motivo='Produto descontinuado',
        usuario=usuario_a,
    )
    assert cancelado.status == PedidoVenda.STATUS_CANCELADO
    estorno = (
        MovimentacaoEstoque.objects.para_empresa(empresa_a)
        .filter(
            produto=prod_a1,
            tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
            referencia=cancelado.referencia_unica,
        )
        .get()
    )
    assert estorno.quantidade == Decimal('4.000')
    assert estorno.custo_unitario == Decimal('50.0000')
    cancelado.lancamento_receber.refresh_from_db()
    assert cancelado.lancamento_receber.status == Lancamento.STATUS_CANCELADA


@pytest.mark.django_db
def test_teto_decimal_max_digits_vendas(ambiente_vendas):
    empresa_a, _, usuario_a, _, cliente_a, _, prod_a1, prod_a2, _ = ambiente_vendas

    for desc_invalido in ('10000000000.00', '1E+15', '1E+28'):
        with pytest.raises(ValidationError, match='12 dígitos'):
            pedido_criar(
                empresa=empresa_a,
                cliente=cliente_a,
                desconto=desc_invalido,
                usuario=usuario_a,
            )

    pedido = pedido_criar(
        empresa=empresa_a,
        cliente=cliente_a,
        desconto='9999999999.99',
        usuario=usuario_a,
    )
    assert pedido.desconto == Decimal('9999999999.99')

    for qtd_invalida in ('123456789012.000', '1E+20', '1E+28'):
        with pytest.raises(ValidationError, match='14 dígitos'):
            item_adicionar(
                empresa=empresa_a,
                pedido_id=pedido.pk,
                produto=prod_a1,
                quantidade=qtd_invalida,
                usuario=usuario_a,
            )

    for preco_invalido in ('10000000000.00', '1E+15', '1E+28'):
        with pytest.raises(ValidationError, match='12 dígitos'):
            item_adicionar(
                empresa=empresa_a,
                pedido_id=pedido.pk,
                produto=prod_a1,
                quantidade='1',
                preco_unitario=preco_invalido,
                usuario=usuario_a,
            )

    for desc_item_invalido in ('10000000000.00', '1E+15', '1E+28'):
        with pytest.raises(ValidationError, match='12 dígitos'):
            item_adicionar(
                empresa=empresa_a,
                pedido_id=pedido.pk,
                produto=prod_a1,
                quantidade='1',
                preco_unitario='10.00',
                desconto=desc_item_invalido,
                usuario=usuario_a,
            )

    # Valores exatamente no teto são aceitos
    item_teto_qtd = item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a1,
        quantidade='99999999999.999',
        preco_unitario='0.00',
        usuario=usuario_a,
    )
    assert item_teto_qtd.quantidade == Decimal('99999999999.999')

    item_teto_preco = item_adicionar(
        empresa=empresa_a,
        pedido_id=pedido.pk,
        produto=prod_a2,
        quantidade='1',
        preco_unitario='9999999999.99',
        desconto='9999999999.99',
        usuario=usuario_a,
    )
    assert item_teto_preco.preco_unitario == Decimal('9999999999.99')
    assert item_teto_preco.desconto == Decimal('9999999999.99')


@pytest.mark.django_db
def test_colisao_prefixo_curto_nao_confunde_custo_estorno(ambiente_vendas):
    import uuid

    empresa_a, _, usuario_a, _, cliente_a, _, _, _, _ = ambiente_vendas
    prod = produto_criar(
        empresa=empresa_a,
        codigo='COL-001',
        nome='Produto Colisao',
        preco_venda='100.00',
        usuario=usuario_a,
    )
    movimentacao_registrar(
        empresa=empresa_a,
        produto=prod,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='10.00',
        usuario=usuario_a,
    )

    p1 = PedidoVenda.objects.create(
        id=uuid.UUID('aaaaaaaa-0000-4000-8000-000000000001'),
        empresa=empresa_a,
        cliente=cliente_a,
        data_pedido=HOJE,
        criado_por=usuario_a,
        atualizado_por=usuario_a,
    )
    p2 = PedidoVenda.objects.create(
        id=uuid.UUID('aaaaaaaa-0000-4000-8000-000000000002'),
        empresa=empresa_a,
        cliente=cliente_a,
        data_pedido=HOJE,
        criado_por=usuario_a,
        atualizado_por=usuario_a,
    )
    assert p1.codigo == p2.codigo == 'PV-AAAAAAAA'
    assert p1.referencia_unica != p2.referencia_unica

    item_adicionar(
        empresa=empresa_a,
        pedido_id=p1.pk,
        produto=prod,
        quantidade='2',
        usuario=usuario_a,
    )
    p1 = pedido_confirmar(empresa=empresa_a, pedido_id=p1.pk, usuario=usuario_a)

    # Nova entrada eleva custo médio: (8*10 + 8*50) / 16 = 30.0000
    movimentacao_registrar(
        empresa=empresa_a,
        produto=prod,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='8',
        custo_unitario='50.00',
        usuario=usuario_a,
    )

    item_adicionar(
        empresa=empresa_a,
        pedido_id=p2.pk,
        produto=prod,
        quantidade='2',
        usuario=usuario_a,
    )
    p2 = pedido_confirmar(empresa=empresa_a, pedido_id=p2.pk, usuario=usuario_a)

    pedido_cancelar(
        empresa=empresa_a, pedido_id=p1.pk, motivo='Estorno P1', usuario=usuario_a
    )
    pedido_cancelar(
        empresa=empresa_a, pedido_id=p2.pk, motivo='Estorno P2', usuario=usuario_a
    )

    estorno_p1 = movimentacao_listar(
        empresa_a, produto_id=prod.id, tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO
    ).get(referencia=p1.referencia_unica)
    estorno_p2 = movimentacao_listar(
        empresa_a, produto_id=prod.id, tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO
    ).get(referencia=p2.referencia_unica)

    assert estorno_p1.custo_unitario == Decimal('10.0000')
    assert estorno_p2.custo_unitario == Decimal('30.0000')
