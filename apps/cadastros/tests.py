from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.cadastros.models import Cliente, Fornecedor, Produto
from apps.cadastros.selectors import (
    cliente_listar,
    cliente_obter_por_id,
    fornecedor_listar,
    fornecedor_obter_por_id,
    produto_listar,
    produto_obter_por_id,
)
from apps.cadastros.services import (
    cliente_criar,
    cliente_desativar,
    clientes_importar_csv,
    fornecedor_criar,
    fornecedor_desativar,
    produto_criar,
    produto_desativar,
    produtos_importar_csv,
)
from apps.core.utils import limpar_e_validar_documento, validar_cnpj, validar_cpf
from apps.empresas.models import Empresa
from apps.usuarios.models import Usuario

CPF_VALIDO_1 = '52998224725'
CPF_VALIDO_2 = '11144477735'
CNPJ_VALIDO_1 = '11222333000181'
CNPJ_VALIDO_2 = '11444777000161'


@pytest.fixture
def empresas_e_usuarios(db):
    empresa_a = Empresa.objects.create(
        nome='Empresa A Ltda',
        cnpj='11111111000101',
        modulo_vendas=True,
        modulo_compras=True,
        modulo_estoque=True,
    )
    empresa_b = Empresa.objects.create(
        nome='Empresa B Ltda',
        cnpj='22222222000102',
        modulo_vendas=True,
        modulo_compras=True,
        modulo_estoque=True,
    )
    usuario_a = Usuario.objects.create_user(
        email='operador_a@empresaa.test',
        nome='Operador A',
        password='senha-segura-test-a',
        empresa=empresa_a,
        pode_vender=True,
        pode_comprar=True,
        pode_gerenciar_estoque=True,
    )
    usuario_b = Usuario.objects.create_user(
        email='operador_b@empresab.test',
        nome='Operador B',
        password='senha-segura-test-b',
        empresa=empresa_b,
        pode_vender=True,
        pode_comprar=True,
        pode_gerenciar_estoque=True,
    )
    return empresa_a, empresa_b, usuario_a, usuario_b


def test_validacao_cpf_cnpj():
    assert validar_cpf('529.982.247-25') == CPF_VALIDO_1
    assert validar_cnpj('11.222.333/0001-81') == CNPJ_VALIDO_1
    assert limpar_e_validar_documento('111.444.777-35', 'PF') == CPF_VALIDO_2
    assert limpar_e_validar_documento('11.444.777/0001-61', 'PJ') == CNPJ_VALIDO_2

    for cpf_invalido in ('52998224724', '11111111111', '1234567890', ''):
        with pytest.raises(ValueError):
            validar_cpf(cpf_invalido)

    for cnpj_invalido in ('11222333000180', '00000000000000', '112223330001', ''):
        with pytest.raises(ValueError):
            validar_cnpj(cnpj_invalido)

    with pytest.raises(ValueError):
        limpar_e_validar_documento(CNPJ_VALIDO_1, 'PF')
    with pytest.raises(ValueError):
        limpar_e_validar_documento(CPF_VALIDO_1, 'PJ')
    with pytest.raises(ValueError):
        limpar_e_validar_documento(CPF_VALIDO_1, 'XX')


@pytest.mark.django_db
def test_empresa_obrigatoria_nos_cadastros():
    with pytest.raises(ValidationError):
        Cliente.objects.create(nome='Sem Empresa', tipo_pessoa='PF', cpf_cnpj=CPF_VALIDO_1)
    with pytest.raises(ValidationError):
        Fornecedor.objects.create(nome='Sem Empresa', tipo_pessoa='PJ', cpf_cnpj=CNPJ_VALIDO_1)
    with pytest.raises(ValidationError):
        Produto.objects.create(
            codigo='P-001', nome='Sem Empresa', preco_venda=Decimal('10.00')
        )


@pytest.mark.django_db
def test_isolamento_multi_tenant_selectors_e_views(client, empresas_e_usuarios):
    empresa_a, empresa_b, usuario_a, usuario_b = empresas_e_usuarios

    cli_a = cliente_criar(
        empresa=empresa_a, nome='Cliente A', tipo_pessoa='PF', cpf_cnpj='529.982.247-25', usuario=usuario_a
    )
    cli_b = cliente_criar(
        empresa=empresa_b, nome='Cliente B', tipo_pessoa='PF', cpf_cnpj=CPF_VALIDO_2, usuario=usuario_b
    )
    forn_a = fornecedor_criar(
        empresa=empresa_a, nome='Fornecedor A', tipo_pessoa='PJ', cpf_cnpj='11.222.333/0001-81', usuario=usuario_a
    )
    forn_b = fornecedor_criar(
        empresa=empresa_b, nome='Fornecedor B', tipo_pessoa='PJ', cpf_cnpj=CNPJ_VALIDO_2, usuario=usuario_b
    )
    prod_a = produto_criar(
        empresa=empresa_a, codigo='SKU-1', nome='Produto A', preco_venda='25.50', usuario=usuario_a
    )
    prod_b = produto_criar(
        empresa=empresa_b, codigo='SKU-2', nome='Produto B', preco_venda='40.00', usuario=usuario_b
    )

    assert cli_a.cpf_cnpj == CPF_VALIDO_1
    assert forn_a.cpf_cnpj == CNPJ_VALIDO_1

    assert list(cliente_listar(empresa_a)) == [cli_a]
    assert list(cliente_listar(empresa_b)) == [cli_b]
    assert cliente_obter_por_id(empresa_a, cli_b.id) is None

    assert list(fornecedor_listar(empresa_a)) == [forn_a]
    assert list(fornecedor_listar(empresa_b)) == [forn_b]
    assert fornecedor_obter_por_id(empresa_a, forn_b.id) is None

    assert list(produto_listar(empresa_a)) == [prod_a]
    assert list(produto_listar(empresa_b)) == [prod_b]
    assert produto_obter_por_id(empresa_a, prod_b.id) is None

    # Isolamento nas views HTTP
    client.force_login(usuario_a)
    resp_cli = client.get(reverse('cadastros:cliente_lista'))
    assert resp_cli.status_code == 200
    assert 'Cliente A' in resp_cli.content.decode()
    assert 'Cliente B' not in resp_cli.content.decode()

    resp_forn = client.get(reverse('cadastros:fornecedor_lista'))
    assert resp_forn.status_code == 200
    assert 'Fornecedor A' in resp_forn.content.decode()
    assert 'Fornecedor B' not in resp_forn.content.decode()

    resp_prod = client.get(reverse('cadastros:produto_lista'))
    assert resp_prod.status_code == 200
    assert 'Produto A' in resp_prod.content.decode()
    assert 'Produto B' not in resp_prod.content.decode()

    assert client.get(reverse('cadastros:cliente_editar', args=[cli_b.id])).status_code == 404
    assert client.get(reverse('cadastros:cliente_desativar', args=[cli_b.id])).status_code == 404
    assert client.get(reverse('cadastros:fornecedor_editar', args=[forn_b.id])).status_code == 404
    assert client.get(reverse('cadastros:fornecedor_desativar', args=[forn_b.id])).status_code == 404
    assert client.get(reverse('cadastros:produto_editar', args=[prod_b.id])).status_code == 404
    assert client.get(reverse('cadastros:produto_desativar', args=[prod_b.id])).status_code == 404


@pytest.mark.django_db
def test_unicidade_por_empresa(empresas_e_usuarios):
    empresa_a, empresa_b, _, _ = empresas_e_usuarios

    # Mesmo CPF/CNPJ permitido em empresas diferentes
    cliente_criar(empresa=empresa_a, nome='Cli A', tipo_pessoa='PF', cpf_cnpj=CPF_VALIDO_1)
    cliente_criar(empresa=empresa_b, nome='Cli B', tipo_pessoa='PF', cpf_cnpj=CPF_VALIDO_1)

    with pytest.raises(ValidationError):
        cliente_criar(empresa=empresa_a, nome='Cli A dup', tipo_pessoa='PF', cpf_cnpj=CPF_VALIDO_1)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Cliente.objects.create(
                empresa=empresa_a, nome='Cli A dup db', tipo_pessoa='PF', cpf_cnpj=CPF_VALIDO_1
            )

    # Fornecedor
    fornecedor_criar(empresa=empresa_a, nome='Forn A', tipo_pessoa='PJ', cpf_cnpj=CNPJ_VALIDO_1)
    fornecedor_criar(empresa=empresa_b, nome='Forn B', tipo_pessoa='PJ', cpf_cnpj=CNPJ_VALIDO_1)

    with pytest.raises(ValidationError):
        fornecedor_criar(empresa=empresa_a, nome='Forn A dup', tipo_pessoa='PJ', cpf_cnpj=CNPJ_VALIDO_1)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Fornecedor.objects.create(
                empresa=empresa_a, nome='Forn A dup db', tipo_pessoa='PJ', cpf_cnpj=CNPJ_VALIDO_1
            )

    # Produto
    produto_criar(empresa=empresa_a, codigo='COD-01', nome='Prod A', preco_venda=Decimal('10.00'))
    produto_criar(empresa=empresa_b, codigo='COD-01', nome='Prod B', preco_venda=Decimal('20.00'))

    with pytest.raises(ValidationError):
        produto_criar(empresa=empresa_a, codigo='COD-01', nome='Prod A dup', preco_venda=Decimal('15.00'))

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Produto.objects.create(
                empresa=empresa_a, codigo='COD-01', nome='Prod A dup db', preco_venda=Decimal('15.00')
            )


@pytest.mark.django_db
def test_produto_decimal_e_soft_delete(empresas_e_usuarios):
    empresa_a, _, usuario_a, _ = empresas_e_usuarios

    produto = produto_criar(
        empresa=empresa_a,
        codigo='DEC-01',
        nome='Item Decimal',
        preco_venda='19,90',
        preco_custo='10,50',
        estoque_minimo='2,500',
        usuario=usuario_a,
    )
    assert isinstance(produto.preco_venda, Decimal)
    assert isinstance(produto.preco_custo, Decimal)
    assert isinstance(produto.estoque_minimo, Decimal)
    assert produto.preco_venda == Decimal('19.90')
    assert produto.preco_custo == Decimal('10.50')
    assert produto.estoque_minimo == Decimal('2.500')

    with pytest.raises(ValidationError):
        produto_criar(empresa=empresa_a, codigo='FLT-01', nome='Float', preco_venda=19.90)

    cliente = cliente_criar(
        empresa=empresa_a, nome='Cli Soft', tipo_pessoa='PF', cpf_cnpj=CPF_VALIDO_1, usuario=usuario_a
    )
    fornecedor = fornecedor_criar(
        empresa=empresa_a, nome='Forn Soft', tipo_pessoa='PJ', cpf_cnpj=CNPJ_VALIDO_1, usuario=usuario_a
    )

    cliente_desativar(cliente, usuario=usuario_a)
    fornecedor_desativar(fornecedor, usuario=usuario_a)
    produto_desativar(produto, usuario=usuario_a)

    assert not cliente_listar(empresa_a).exists()
    assert not fornecedor_listar(empresa_a).exists()
    assert not produto_listar(empresa_a).exists()
    assert cliente_listar(empresa_a, incluir_inativos=True).count() == 1
    assert fornecedor_listar(empresa_a, incluir_inativos=True).count() == 1
    assert produto_listar(empresa_a, incluir_inativos=True).count() == 1


@pytest.mark.django_db
def test_controle_acesso_modulo_e_permissao(client, empresas_e_usuarios):
    empresa_a, _, usuario_a, _ = empresas_e_usuarios

    sem_empresa = Usuario.objects.create_user(
        email='sem_emp@test.local',
        nome='Sem Empresa',
        password='senha-segura-test-c',
        pode_vender=True,
        pode_comprar=True,
        pode_gerenciar_estoque=True,
    )
    sem_permissao = Usuario.objects.create_user(
        email='sem_perm@empresaa.test',
        nome='Sem Permissao',
        password='senha-segura-test-d',
        empresa=empresa_a,
    )

    client.force_login(sem_empresa)
    assert client.get(reverse('cadastros:cliente_lista')).status_code == 403
    assert client.get(reverse('cadastros:fornecedor_lista')).status_code == 403
    assert client.get(reverse('cadastros:produto_lista')).status_code == 403

    client.force_login(sem_permissao)
    assert client.get(reverse('cadastros:cliente_lista')).status_code == 403
    assert client.get(reverse('cadastros:fornecedor_lista')).status_code == 403
    assert client.get(reverse('cadastros:produto_lista')).status_code == 403

    empresa_a.modulo_vendas = False
    empresa_a.modulo_compras = False
    empresa_a.modulo_estoque = False
    empresa_a.save()

    client.force_login(usuario_a)
    assert client.get(reverse('cadastros:cliente_lista')).status_code == 403
    assert client.get(reverse('cadastros:fornecedor_lista')).status_code == 403
    assert client.get(reverse('cadastros:produto_lista')).status_code == 403


@pytest.mark.django_db
def test_importacao_csv_clientes_linha_valida_e_invalida(client, empresas_e_usuarios):
    empresa_a, empresa_b, usuario_a, _ = empresas_e_usuarios

    csv_conteudo = (
        'nome;tipo_pessoa;cpf_cnpj;email;cidade;estado\n'
        f'Maria Silva;PF;{CPF_VALIDO_1};maria@exemplo.com;São Paulo;SP\n'
        'Invalido CPF;PF;12345678900;bad@exemplo.com;Rio;RJ\n'
        f'Duplicado;PF;{CPF_VALIDO_1};dup@exemplo.com;BH;MG\n'
        f'Empresa X Ltda;PJ;{CNPJ_VALIDO_1};contato@x.com;Curitiba;PR\n'
        'Email Ruim;PF;' + CPF_VALIDO_2 + ';nao-e-email;Recife;PE\n'
    ).encode('utf-8')

    arquivo = SimpleUploadedFile('clientes.csv', csv_conteudo, content_type='text/csv')
    client.force_login(usuario_a)
    resp = client.post(reverse('cadastros:cliente_importar'), {'arquivo': arquivo})
    assert resp.status_code == 200
    resultado = resp.context['resultado']
    assert resultado['total_linhas'] == 5
    assert resultado['importados'] == 2
    assert [e['linha'] for e in resultado['erros']] == [3, 4, 6]

    assert cliente_listar(empresa_a).count() == 2
    assert cliente_listar(empresa_b).count() == 0

    # Teste direto do service também com CSV separado por vírgula
    csv_virgula = SimpleUploadedFile(
        'cli2.csv',
        f'nome,tipo_pessoa,cpf_cnpj\nCliente Novo,PF,{CPF_VALIDO_2}\n'.encode('utf-8'),
        content_type='text/csv',
    )
    res_srv = clientes_importar_csv(csv_virgula, empresa=empresa_a, usuario=usuario_a)
    assert res_srv['importados'] == 1
    assert res_srv['erros'] == []


@pytest.mark.django_db
def test_importacao_csv_produtos_linha_valida_e_invalida(client, empresas_e_usuarios):
    empresa_a, empresa_b, usuario_a, _ = empresas_e_usuarios

    csv_conteudo = (
        'codigo;nome;unidade_medida;preco_venda;preco_custo;estoque_minimo\n'
        'P-001;Parafuso M6;UN;1,50;0,80;100\n'
        'P-002;Preco Negativo;UN;-5,00;1,00;10\n'
        'P-001;Codigo Duplicado;UN;2,00;1,00;5\n'
        'P-003;Cabo Rede;M;1.234,56;800,00;10,500\n'
        'P-004;Unidade Ruim;ZZ;10,00;5,00;1\n'
    ).encode('utf-8')

    arquivo = SimpleUploadedFile('produtos.csv', csv_conteudo, content_type='text/csv')
    client.force_login(usuario_a)
    resp = client.post(reverse('cadastros:produto_importar'), {'arquivo': arquivo})
    assert resp.status_code == 200
    resultado = resp.context['resultado']
    assert resultado['total_linhas'] == 5
    assert resultado['importados'] == 2
    assert [e['linha'] for e in resultado['erros']] == [3, 4, 6]

    assert produto_listar(empresa_a).count() == 2
    assert produto_listar(empresa_b).count() == 0

    cabo = Produto.objects.para_empresa(empresa_a).get(codigo='P-003')
    assert cabo.preco_venda == Decimal('1234.56')
    assert cabo.estoque_minimo == Decimal('10.500')

    # Coluna obrigatória ausente
    csv_sem_coluna = SimpleUploadedFile(
        'ruim.csv', b'codigo;nome\nP-99;Teste\n', content_type='text/csv'
    )
    res_srv = produtos_importar_csv(csv_sem_coluna, empresa=empresa_a, usuario=usuario_a)
    assert res_srv['importados'] == 0
    assert len(res_srv['erros']) == 1
