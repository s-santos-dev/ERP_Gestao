from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.cadastros.services import produto_criar
from apps.empresas.models import Empresa
from apps.estoque.models import MovimentacaoEstoque, SaldoEstoque
from apps.estoque.selectors import (
    movimentacao_listar,
    saldo_listar,
    saldo_obter_por_produto,
    saldo_resumo,
)
from apps.estoque.services import movimentacao_registrar
from apps.usuarios.models import Usuario


@pytest.fixture
def ambiente_estoque(db):
    empresa_a = Empresa.objects.create(
        nome='Empresa A Ltda',
        cnpj='11111111000101',
        modulo_estoque=True,
    )
    empresa_b = Empresa.objects.create(
        nome='Empresa B Ltda',
        cnpj='22222222000102',
        modulo_estoque=True,
    )
    usuario_a = Usuario.objects.create_user(
        email='est_a@empresaa.test',
        nome='Operador Estoque A',
        password='senha-segura-test-a',
        empresa=empresa_a,
        pode_gerenciar_estoque=True,
    )
    usuario_b = Usuario.objects.create_user(
        email='est_b@empresab.test',
        nome='Operador Estoque B',
        password='senha-segura-test-b',
        empresa=empresa_b,
        pode_gerenciar_estoque=True,
    )
    produto_a = produto_criar(
        empresa=empresa_a,
        codigo='EST-001',
        nome='Parafuso A',
        preco_venda='5.00',
        preco_custo='2.00',
        estoque_minimo='10.000',
        usuario=usuario_a,
    )
    produto_b = produto_criar(
        empresa=empresa_b,
        codigo='EST-001',
        nome='Parafuso B',
        preco_venda='7.00',
        preco_custo='3.00',
        estoque_minimo='5.000',
        usuario=usuario_b,
    )
    return empresa_a, empresa_b, usuario_a, usuario_b, produto_a, produto_b


@pytest.mark.django_db
def test_entrada_cria_saldo_e_segunda_entrada_recalcula_custo_medio_ponderado(
    ambiente_estoque,
):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    mov1 = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='10,00',
        referencia='NF-100',
        usuario=usuario_a,
    )
    assert mov1.criado_por == usuario_a
    assert mov1.referencia == 'NF-100'

    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert saldo is not None
    assert saldo.quantidade_atual == Decimal('10.000')
    assert saldo.custo_medio == Decimal('10.0000')
    assert saldo.valor_estoque == Decimal('100.00')

    # Segunda entrada: (10 * 10.00 + 20 * 13.00) / 30 = 360 / 30 = 12.0000
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade=Decimal('20.000'),
        custo_unitario=Decimal('13.0000'),
        usuario=usuario_a,
    )
    saldo.refresh_from_db()
    assert saldo.quantidade_atual == Decimal('30.000')
    assert saldo.custo_medio == Decimal('12.0000')
    assert saldo.valor_estoque == Decimal('360.00')


@pytest.mark.django_db
def test_saida_reduz_saldo_e_mantem_custo_medio(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='15',
        custo_unitario='8.50',
        usuario=usuario_a,
    )
    mov_saida = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_SAIDA,
        quantidade='4.500',
        usuario=usuario_a,
    )

    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert saldo.quantidade_atual == Decimal('10.500')
    assert saldo.custo_medio == Decimal('8.5000')
    assert mov_saida.custo_unitario == Decimal('8.5000')


@pytest.mark.django_db
def test_saida_maior_que_saldo_recusada_sem_gravar(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    # Sem saldo algum
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_SAIDA,
            quantidade='1',
            usuario=usuario_a,
        )
    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).exists()
    assert not SaldoEstoque.objects.para_empresa(empresa_a).exists()

    # Com saldo parcial
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='5',
        custo_unitario='10.00',
        usuario=usuario_a,
    )
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_SAIDA,
            quantidade='6',
            usuario=usuario_a,
        )

    assert MovimentacaoEstoque.objects.para_empresa(empresa_a).count() == 1
    assert saldo_obter_por_produto(empresa_a, produto_a).quantidade_atual == Decimal('5.000')


@pytest.mark.django_db
def test_ajustes_exigem_motivo_e_impedem_saldo_negativo(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
            quantidade='5',
            motivo='',
            usuario=usuario_a,
        )
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_AJUSTE_NEGATIVO,
            quantidade='2',
            motivo='   ',
            usuario=usuario_a,
        )
    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).exists()

    # Ajuste positivo válido cria saldo
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
        quantidade='5',
        custo_unitario='4.00',
        motivo='Contagem inicial de inventário',
        usuario=usuario_a,
    )

    # Ajuste negativo acima do saldo é recusado sem gravar
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_AJUSTE_NEGATIVO,
            quantidade='6',
            motivo='Avaria',
            usuario=usuario_a,
        )
    assert MovimentacaoEstoque.objects.para_empresa(empresa_a).count() == 1
    assert saldo_obter_por_produto(empresa_a, produto_a).quantidade_atual == Decimal('5.000')

    # Ajuste negativo válido
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_AJUSTE_NEGATIVO,
        quantidade='2',
        motivo='Perda operacional',
        usuario=usuario_a,
    )
    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert saldo.quantidade_atual == Decimal('3.000')
    assert saldo.custo_medio == Decimal('4.0000')


@pytest.mark.django_db
def test_regras_decimal_custo_obrigatorio_e_imutabilidade(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='10',
            custo_unitario=None,
            usuario=usuario_a,
        )
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade=10.5,  # float proibido
            custo_unitario='5.00',
            usuario=usuario_a,
        )
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='10',
            custo_unitario=5.25,  # float proibido
            usuario=usuario_a,
        )
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='0',
            custo_unitario='5.00',
            usuario=usuario_a,
        )

    mov = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='5.00',
        usuario=usuario_a,
    )
    mov.quantidade = Decimal('20.000')
    with pytest.raises(ValidationError):
        mov.save()


@pytest.mark.django_db
def test_isolamento_multi_tenant_service_selectors_e_views(client, ambiente_estoque):
    empresa_a, empresa_b, usuario_a, usuario_b, produto_a, produto_b = ambiente_estoque

    # Service recusa movimentar produto de outra empresa
    with pytest.raises(ValidationError):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_b,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='10',
            custo_unitario='5.00',
            usuario=usuario_a,
        )
    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).exists()
    assert not SaldoEstoque.objects.para_empresa(empresa_a).exists()

    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='12',
        custo_unitario='2.50',
        usuario=usuario_a,
    )
    movimentacao_registrar(
        empresa=empresa_b,
        produto=produto_b,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='20',
        custo_unitario='4.00',
        usuario=usuario_b,
    )

    assert [s.produto for s in saldo_listar(empresa_a)] == [produto_a]
    assert [s.produto for s in saldo_listar(empresa_b)] == [produto_b]
    assert saldo_obter_por_produto(empresa_a, produto_b) is None
    assert saldo_resumo(empresa_a)['valor_total_estoque'] == Decimal('30.00')
    assert saldo_resumo(empresa_b)['valor_total_estoque'] == Decimal('80.00')

    assert list(movimentacao_listar(empresa_a, produto_id=produto_b.id)) == []

    # Views HTTP isoladas
    client.force_login(usuario_a)
    resp_saldos = client.get(reverse('estoque:saldo_lista'))
    assert resp_saldos.status_code == 200
    assert 'Parafuso A' in resp_saldos.content.decode()
    assert 'Parafuso B' not in resp_saldos.content.decode()

    resp_movs = client.get(reverse('estoque:movimentacao_lista'))
    assert resp_movs.status_code == 200
    assert 'Parafuso A' in resp_movs.content.decode()
    assert 'Parafuso B' not in resp_movs.content.decode()

    # Tentar submeter movimentação com produto de outra empresa pela view
    resp_post = client.post(
        reverse('estoque:movimentacao_criar'),
        {
            'produto': str(produto_b.id),
            'tipo': MovimentacaoEstoque.TIPO_ENTRADA,
            'quantidade': '5.000',
            'custo_unitario': '3.0000',
        },
    )
    assert resp_post.status_code == 200
    assert MovimentacaoEstoque.objects.para_empresa(empresa_a).count() == 1
    assert saldo_obter_por_produto(empresa_b, produto_b).quantidade_atual == Decimal('20.000')


@pytest.mark.django_db
def test_alerta_minimo_filtros_e_controle_acesso(client, ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    # Estoque mínimo de produto_a é 10.000; entrada de 8 deve sinalizar alerta
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='8',
        custo_unitario='5.00',
        usuario=usuario_a,
    )
    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert saldo.abaixo_ou_no_minimo is True
    assert saldo_resumo(empresa_a) == {
        'total_produtos_com_saldo': 1,
        'valor_total_estoque': Decimal('40.00'),
        'abaixo_ou_no_minimo': 1,
    }

    client.force_login(usuario_a)
    resp = client.get(reverse('estoque:saldo_lista'))
    assert resp.status_code == 200
    html = resp.content.decode()
    assert 'table-warning' in html
    assert 'Abaixo/no mínimo' in html

    # Entrada adicional leva saldo para 10 (igual ao mínimo ainda alerta) e depois 11 (normal)
    resp_post = client.post(
        reverse('estoque:movimentacao_criar'),
        {
            'produto': str(produto_a.id),
            'tipo': MovimentacaoEstoque.TIPO_ENTRADA,
            'quantidade': '2.000',
            'custo_unitario': '5.0000',
        },
    )
    assert resp_post.status_code == 302
    saldo.refresh_from_db()
    assert saldo.quantidade_atual == Decimal('10.000')
    assert saldo.abaixo_ou_no_minimo is True

    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='1',
        custo_unitario='5.00',
        usuario=usuario_a,
    )
    saldo.refresh_from_db()
    assert saldo.abaixo_ou_no_minimo is False

    # Filtros no histórico
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_SAIDA,
        quantidade='1',
        usuario=usuario_a,
    )
    resp_filtro = client.get(
        reverse('estoque:movimentacao_lista'),
        {'produto': str(produto_a.id), 'tipo': MovimentacaoEstoque.TIPO_SAIDA},
    )
    assert resp_filtro.status_code == 200
    assert list(resp_filtro.context['movimentacoes'].values_list('tipo', flat=True)) == [
        MovimentacaoEstoque.TIPO_SAIDA
    ]

    # Controle de acesso 403
    sem_permissao = Usuario.objects.create_user(
        email='sem_est@empresaa.test',
        nome='Sem Permissao',
        password='senha-segura-test-c',
        empresa=empresa_a,
        pode_gerenciar_estoque=False,
    )
    client.force_login(sem_permissao)
    assert client.get(reverse('estoque:saldo_lista')).status_code == 403
    assert client.get(reverse('estoque:movimentacao_lista')).status_code == 403
    assert client.get(reverse('estoque:movimentacao_criar')).status_code == 403

    empresa_a.modulo_estoque = False
    empresa_a.save()
    client.force_login(usuario_a)
    assert client.get(reverse('estoque:saldo_lista')).status_code == 403
    assert client.get(reverse('estoque:movimentacao_lista')).status_code == 403
    assert client.get(reverse('estoque:movimentacao_criar')).status_code == 403


@pytest.mark.django_db
def test_escala_decimal_excedida_recusada(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    # Quantidade com mais de 3 casas decimais
    with pytest.raises(ValidationError, match='3 casas decimais'):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='0.0004',
            custo_unitario='1.00',
            usuario=usuario_a,
        )

    # Custo unitário com mais de 4 casas decimais
    with pytest.raises(ValidationError, match='4 casas decimais'):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='1',
            custo_unitario='1.23456',
            usuario=usuario_a,
        )

    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).exists()
    assert not SaldoEstoque.objects.para_empresa(empresa_a).exists()

    # Limites exatos permitidos (3 casas na quantidade e 4 casas no custo)
    mov = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='0.001',
        custo_unitario='1.2345',
        usuario=usuario_a,
    )
    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert mov.quantidade == Decimal('0.001')
    assert mov.custo_unitario == Decimal('1.2345')
    assert saldo.quantidade_atual == Decimal('0.001')
    assert saldo.custo_medio == Decimal('1.2345')


@pytest.mark.django_db
def test_ajuste_positivo_sem_custo_com_saldo_e_custo_zerados_recusado(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    for custo_invalido in (None, '', '0', Decimal('0.0000')):
        with pytest.raises(ValidationError, match='Custo unitário maior que zero'):
            movimentacao_registrar(
                empresa=empresa_a,
                produto=produto_a,
                tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
                quantidade='5',
                custo_unitario=custo_invalido,
                motivo='Achado de inventário',
                usuario=usuario_a,
            )

    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).exists()
    assert not SaldoEstoque.objects.para_empresa(empresa_a).exists()

    # Com custo_unitario > 0, cria saldo e define custo médio
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
        quantidade='5',
        custo_unitario='6.50',
        motivo='Contagem inicial',
        usuario=usuario_a,
    )
    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert saldo.quantidade_atual == Decimal('5.000')
    assert saldo.custo_medio == Decimal('6.5000')

    # Com custo médio vigente > 0, ajuste positivo sem custo preserva o custo médio
    mov_sem_custo = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
        quantidade='3',
        motivo='Sobra de conferência',
        usuario=usuario_a,
    )
    saldo.refresh_from_db()
    assert saldo.quantidade_atual == Decimal('8.000')
    assert saldo.custo_medio == Decimal('6.5000')
    assert mov_sem_custo.custo_unitario == Decimal('6.5000')


@pytest.mark.django_db
def test_saida_e_ajuste_negativo_ignoram_custo_informado_e_gravam_custo_medio(
    ambiente_estoque,
):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='12.50',
        usuario=usuario_a,
    )

    mov_saida = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_SAIDA,
        quantidade='3',
        custo_unitario='999',
        usuario=usuario_a,
    )
    mov_ajuste_neg = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_AJUSTE_NEGATIVO,
        quantidade='2',
        custo_unitario='888.00',
        motivo='Quebra no transporte',
        usuario=usuario_a,
    )

    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert mov_saida.custo_unitario == Decimal('12.5000')
    assert mov_ajuste_neg.custo_unitario == Decimal('12.5000')
    assert saldo.quantidade_atual == Decimal('5.000')
    assert saldo.custo_medio == Decimal('12.5000')


@pytest.mark.django_db
def test_usuario_de_outra_empresa_rejeitado(ambiente_estoque):
    empresa_a, _, _, usuario_b, produto_a, _ = ambiente_estoque

    usuario_sem_empresa = Usuario.objects.create_user(
        email='sem_empresa_est@test.local',
        nome='Sem Empresa',
        password='senha-segura-test-d',
        pode_gerenciar_estoque=True,
    )

    with pytest.raises(ValidationError, match='usuário informado'):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='5',
            custo_unitario='10.00',
            usuario=usuario_b,
        )

    with pytest.raises(ValidationError, match='usuário informado'):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='5',
            custo_unitario='10.00',
            usuario=usuario_sem_empresa,
        )

    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).exists()
    assert not SaldoEstoque.objects.para_empresa(empresa_a).exists()


@pytest.mark.django_db
def test_saldo_inativo_reativado_ao_movimentar(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='5.00',
        usuario=usuario_a,
    )
    SaldoEstoque.objects.para_empresa(empresa_a).filter(produto=produto_a).update(
        ativo=False
    )
    assert not saldo_listar(empresa_a).exists()
    assert saldo_obter_por_produto(empresa_a, produto_a) is None

    # Entrada reativa o saldo
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='5',
        custo_unitario='5.00',
        usuario=usuario_a,
    )
    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert saldo is not None
    assert saldo.ativo is True
    assert saldo.quantidade_atual == Decimal('15.000')
    assert list(saldo_listar(empresa_a)) == [saldo]

    # Saída em saldo inativo também reativa
    SaldoEstoque.objects.para_empresa(empresa_a).filter(produto=produto_a).update(
        ativo=False
    )
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_SAIDA,
        quantidade='3',
        usuario=usuario_a,
    )
    saldo_pos_saida = saldo_obter_por_produto(empresa_a, produto_a)
    assert saldo_pos_saida is not None
    assert saldo_pos_saida.ativo is True
    assert saldo_pos_saida.quantidade_atual == Decimal('12.000')


@pytest.mark.django_db
def test_primeira_entrada_concorrente_trata_colisao_unique_constraint(
    ambiente_estoque, monkeypatch
):
    from django.db.models import QuerySet

    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque

    # Simula que outra transação criou o saldo entre o primeiro select e o create
    movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='10.00',
        usuario=usuario_a,
    )

    first_original = QuerySet.first
    chamadas = {'n': 0}

    def first_simulando_corrida(self):
        if self.model is SaldoEstoque and chamadas['n'] == 0:
            chamadas['n'] += 1
            return None
        return first_original(self)

    monkeypatch.setattr(QuerySet, 'first', first_simulando_corrida)

    mov = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='10',
        custo_unitario='20.00',
        usuario=usuario_a,
    )
    saldo = saldo_obter_por_produto(empresa_a, produto_a)
    assert chamadas['n'] == 1
    assert mov.quantidade == Decimal('10.000')
    assert saldo.quantidade_atual == Decimal('20.000')
    assert saldo.custo_medio == Decimal('15.0000')
    assert SaldoEstoque.objects.para_empresa(empresa_a).count() == 1
    assert MovimentacaoEstoque.objects.para_empresa(empresa_a).count() == 2


@pytest.mark.django_db
def test_teto_decimal_max_digits_e_notacao_cientifica(ambiente_estoque):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque
    produto_teto_custo = produto_criar(
        empresa=empresa_a,
        codigo='TETO-CUSTO',
        nome='Produto Teto Custo',
        preco_venda='10.00',
        usuario=usuario_a,
    )

    for qtd_invalida in ('123456789012.000', '100000000000.000', '1E+20', '1E+28'):
        with pytest.raises(ValidationError, match='14 dígitos'):
            movimentacao_registrar(
                empresa=empresa_a,
                produto=produto_a,
                tipo=MovimentacaoEstoque.TIPO_ENTRADA,
                quantidade=qtd_invalida,
                custo_unitario='1.00',
                usuario=usuario_a,
            )

    for custo_invalido in ('10000000000.0000', '1E+15', '1E+28'):
        with pytest.raises(ValidationError, match='14 dígitos'):
            movimentacao_registrar(
                empresa=empresa_a,
                produto=produto_a,
                tipo=MovimentacaoEstoque.TIPO_ENTRADA,
                quantidade='1',
                custo_unitario=custo_invalido,
                usuario=usuario_a,
            )

    assert not MovimentacaoEstoque.objects.para_empresa(empresa_a).exists()

    # Valores exatamente no teto devem ser aceitos
    mov_qtd = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='99999999999.999',
        custo_unitario='0.01',
        usuario=usuario_a,
    )
    assert mov_qtd.quantidade == Decimal('99999999999.999')

    mov_custo = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_teto_custo,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade='1',
        custo_unitario='9999999999.9999',
        usuario=usuario_a,
    )
    assert mov_custo.custo_unitario == Decimal('9999999999.9999')


@pytest.mark.django_db
def test_produto_inativo_rejeitado_por_padrao_e_permitido_apenas_em_estorno_referenciado(
    ambiente_estoque,
):
    empresa_a, _, usuario_a, _, produto_a, _ = ambiente_estoque
    produto_a.ativo = False
    produto_a.save(update_fields=['ativo'])

    for tipo in (
        MovimentacaoEstoque.TIPO_ENTRADA,
        MovimentacaoEstoque.TIPO_SAIDA,
        MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
    ):
        with pytest.raises(ValidationError, match='produto inativo'):
            movimentacao_registrar(
                empresa=empresa_a,
                produto=produto_a,
                tipo=tipo,
                quantidade='1',
                custo_unitario='5.00',
                motivo='Teste inativo',
                referencia='PV-TESTE',
                usuario=usuario_a,
            )

    # Mesmo com a flag, sem referencia ou fora de AJUSTE_POSITIVO continua bloqueado
    with pytest.raises(ValidationError, match='produto inativo'):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
            quantidade='1',
            custo_unitario='5.00',
            motivo='Sem referencia',
            referencia='',
            usuario=usuario_a,
            permitir_produto_inativo=True,
        )
    with pytest.raises(ValidationError, match='produto inativo'):
        movimentacao_registrar(
            empresa=empresa_a,
            produto=produto_a,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade='1',
            custo_unitario='5.00',
            referencia='PV-TESTE',
            usuario=usuario_a,
            permitir_produto_inativo=True,
        )

    mov = movimentacao_registrar(
        empresa=empresa_a,
        produto=produto_a,
        tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
        quantidade='2',
        custo_unitario='5.00',
        motivo='Estorno de venda',
        referencia='PV-00000000-0000-4000-8000-000000000001',
        usuario=usuario_a,
        permitir_produto_inativo=True,
    )
    assert mov.tipo == MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO
    assert mov.quantidade == Decimal('2.000')
