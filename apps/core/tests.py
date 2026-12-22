from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.auditoria.models import LogAuditoria
from apps.cadastros.models import Cliente, Fornecedor, Produto
from apps.empresas.models import Empresa
from apps.estoque.models import MovimentacaoEstoque, SaldoEstoque
from apps.financeiro.models import BaixaFinanceira, CategoriaFinanceira, Lancamento
from apps.usuarios.models import Usuario
from apps.usuarios.selectors import usuario_listar_por_empresa


@pytest.mark.django_db
def test_consulta_usuarios_por_empresa_nao_vaza_outro_tenant():
    empresa_a = Empresa.objects.create(nome="Empresa A Ltda", cnpj="11111111000101")
    empresa_b = Empresa.objects.create(nome="Empresa B Ltda", cnpj="22222222000102")

    usuario_a = Usuario.objects.create_user(
        email="user_a@empresaa.test",
        nome="Usuário A",
        password="test-password-a",
        empresa=empresa_a,
    )
    usuario_b = Usuario.objects.create_user(
        email="user_b@empresab.test",
        nome="Usuário B",
        password="test-password-b",
        empresa=empresa_b,
    )

    assert list(Usuario.objects.filter(empresa=empresa_a)) == [usuario_a]
    assert list(Usuario.objects.filter(empresa=empresa_b)) == [usuario_b]

    assert list(usuario_listar_por_empresa(empresa_a.id)) == [usuario_a]
    assert list(usuario_listar_por_empresa(empresa_b.id)) == [usuario_b]


@pytest.mark.django_db
def test_modelos_globais_permitem_empresa_nula_e_negocio_impoem_obrigatoriedade():
    hoje = date.today()

    # Modelos globais/plataforma que precisam aceitar empresa=None
    superuser = Usuario.objects.create_superuser(
        email="root@erp.test",
        nome="Super Admin",
        password="senha-segura-root-test",
    )
    assert superuser.empresa_id is None

    empresa = Empresa.objects.create(nome="Tenant Teste Ltda", cnpj="11222333000181")
    assert empresa.empresa_id is None

    log_global = LogAuditoria.objects.create(
        usuario=superuser,
        empresa=None,
        acao="OUTRO",
        app_label="core",
        model_name="sistema",
        descricao="Evento global sem empresa",
    )
    assert log_global.empresa_id is None

    # Criação válida nos 8 modelos de negócio para preparar FKs e testar CheckConstraint
    cliente = Cliente.objects.create(
        empresa=empresa, nome="Cliente 1", tipo_pessoa="PF", cpf_cnpj="52998224725"
    )
    fornecedor = Fornecedor.objects.create(
        empresa=empresa, nome="Forn 1", tipo_pessoa="PJ", cpf_cnpj="11222333000181"
    )
    produto = Produto.objects.create(
        empresa=empresa, codigo="SKU-001", nome="Produto 1", preco_venda=Decimal("10.00")
    )
    saldo = SaldoEstoque.objects.create(
        empresa=empresa,
        produto=produto,
        quantidade_atual=Decimal("5.000"),
        custo_medio=Decimal("4.0000"),
    )
    mov = MovimentacaoEstoque.objects.create(
        empresa=empresa,
        produto=produto,
        tipo=MovimentacaoEstoque.TIPO_ENTRADA,
        quantidade=Decimal("5.000"),
        custo_unitario=Decimal("4.0000"),
    )
    cat = CategoriaFinanceira.objects.create(
        empresa=empresa, nome="Despesa Geral", tipo=CategoriaFinanceira.TIPO_DESPESA
    )
    lanc = Lancamento.objects.create(
        empresa=empresa,
        tipo=Lancamento.TIPO_PAGAR,
        descricao="Conta Teste",
        categoria=cat,
        valor=Decimal("100.00"),
        data_emissao=hoje,
        data_vencimento=hoje,
    )
    baixa = BaixaFinanceira.objects.create(
        empresa=empresa,
        lancamento=lanc,
        valor=Decimal("25.00"),
        data_baixa=hoje,
        forma_pagamento="pix",
    )

    # 1) Camada Python/ORM (save): todos os 8 modelos recusam empresa=None com ValidationError
    instancias_sem_empresa = [
        Cliente(nome="Sem Emp", tipo_pessoa="PF", cpf_cnpj="11144477735"),
        Fornecedor(nome="Sem Emp", tipo_pessoa="PJ", cpf_cnpj="11444777000161"),
        Produto(codigo="SKU-002", nome="Sem Emp", preco_venda=Decimal("10.00")),
        SaldoEstoque(
            produto=produto,
            quantidade_atual=Decimal("1.000"),
            custo_medio=Decimal("1.0000"),
        ),
        MovimentacaoEstoque(
            produto=produto,
            tipo=MovimentacaoEstoque.TIPO_ENTRADA,
            quantidade=Decimal("1.000"),
            custo_unitario=Decimal("1.0000"),
        ),
        CategoriaFinanceira(nome="Cat Sem Emp", tipo=CategoriaFinanceira.TIPO_RECEITA),
        Lancamento(
            tipo=Lancamento.TIPO_PAGAR,
            descricao="Sem Emp",
            categoria=cat,
            valor=Decimal("10.00"),
            data_emissao=hoje,
            data_vencimento=hoje,
        ),
        BaixaFinanceira(
            lancamento=lanc,
            valor=Decimal("10.00"),
            data_baixa=hoje,
            forma_pagamento="pix",
        ),
    ]
    for inst in instancias_sem_empresa:
        with pytest.raises(ValidationError):
            inst.save()

    # 2) Camada Banco de Dados (CheckConstraint): update direto para empresa=None falha com IntegrityError
    registros_criados = [cliente, fornecedor, produto, saldo, mov, cat, lanc, baixa]
    for registro in registros_criados:
        modelo = type(registro)
        with pytest.raises(IntegrityError), transaction.atomic():
            modelo.objects.filter(pk=registro.pk).update(empresa=None)
