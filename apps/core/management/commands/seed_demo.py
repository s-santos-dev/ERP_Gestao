"""
Comando idempotente de demonstração do LojaNoPonto ("Mercadinho Exemplo").

Uso:
    python manage.py seed_demo
    DEMO_PASSWORD="sua-senha-temporaria" python manage.py seed_demo

Não contém senhas reais nem segredos no código: quando DEMO_PASSWORD não está
definida, gera uma senha aleatória segura apenas para usuários novos e exibe
uma única vez no terminal.
"""

import os
import secrets
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.cadastros.selectors import (
    cliente_obter_por_documento,
    fornecedor_obter_por_documento,
    produto_obter_por_codigo,
)
from apps.cadastros.services import (
    cliente_criar,
    fornecedor_criar,
    produto_criar,
)
from apps.empresas.models import Empresa
from apps.estoque.models import MovimentacaoEstoque
from apps.estoque.selectors import movimentacao_listar
from apps.estoque.services import movimentacao_registrar
from apps.financeiro.models import CategoriaFinanceira, Lancamento
from apps.financeiro.selectors import categoria_listar
from apps.financeiro.services import (
    categoria_criar,
    lancamento_baixar,
    lancamento_criar,
)
from apps.usuarios.models import Usuario
from apps.vendas.models import PedidoVenda
from apps.vendas.selectors import pedido_listar
from apps.vendas.services import (
    item_adicionar,
    pedido_cancelar,
    pedido_confirmar,
    pedido_criar,
)

DEMO_EMPRESA_CNPJ = '10203040000194'

DEMO_USUARIOS = [
    {
        'email': 'admin@mercadinhoexemplo.test',
        'nome': 'Ana Paula (Gerente Demo)',
        'cargo': 'Gerente',
        'departamento': 'Diretoria',
        'is_staff': True,
        'pode_vender': True,
        'pode_comprar': True,
        'pode_gerenciar_estoque': True,
        'pode_ver_financeiro': True,
        'pode_gerenciar_usuarios': True,
    },
    {
        'email': 'vendedor@mercadinhoexemplo.test',
        'nome': 'Carlos Eduardo (Vendas Demo)',
        'cargo': 'Vendedor',
        'departamento': 'Comercial',
        'is_staff': False,
        'pode_vender': True,
        'pode_comprar': False,
        'pode_gerenciar_estoque': True,
        'pode_ver_financeiro': False,
        'pode_gerenciar_usuarios': False,
    },
    {
        'email': 'financeiro@mercadinhoexemplo.test',
        'nome': 'Mariana Costa (Financeiro Demo)',
        'cargo': 'Analista Financeiro',
        'departamento': 'Financeiro',
        'is_staff': False,
        'pode_vender': False,
        'pode_comprar': False,
        'pode_gerenciar_estoque': False,
        'pode_ver_financeiro': True,
        'pode_gerenciar_usuarios': False,
    },
]

DEMO_CLIENTES = [
    {
        'nome': 'Maria do Socorro Alves',
        'nome_fantasia': '',
        'tipo_pessoa': 'PF',
        'cpf_cnpj': '10020030088',
        'telefone': '(86) 3211-0001',
        'email': 'maria.alves@cliente.test',
        'bairro': 'Dirceu Arcoverde',
        'cidade': 'Teresina',
        'estado': 'PI',
    },
    {
        'nome': 'João Batista Ferreira',
        'nome_fantasia': '',
        'tipo_pessoa': 'PF',
        'cpf_cnpj': '20030040094',
        'telefone': '(86) 3211-0002',
        'email': 'joao.batista@cliente.test',
        'bairro': 'Mocambinho',
        'cidade': 'Teresina',
        'estado': 'PI',
    },
    {
        'nome': 'Lanchonete Sabor do Piauí Ltda',
        'nome_fantasia': 'Lanchonete Sabor do Piauí',
        'tipo_pessoa': 'PJ',
        'cpf_cnpj': '20304050000170',
        'telefone': '(86) 3211-0003',
        'email': 'compras@sabordopiaui.test',
        'bairro': 'Fátima',
        'cidade': 'Teresina',
        'estado': 'PI',
    },
    {
        'nome': 'Padaria Pão Quente Exemplo Ltda',
        'nome_fantasia': 'Padaria Pão Quente Exemplo',
        'tipo_pessoa': 'PJ',
        'cpf_cnpj': '30405060000155',
        'telefone': '(86) 3211-0004',
        'email': 'contato@paoquente.test',
        'bairro': 'Centro',
        'cidade': 'Teresina',
        'estado': 'PI',
    },
]

DEMO_FORNECEDORES = [
    {
        'nome': 'Distribuidora Meio-Norte Alimentos Ltda',
        'nome_fantasia': 'Distribuidora Meio-Norte',
        'tipo_pessoa': 'PJ',
        'cpf_cnpj': '40506070000130',
        'telefone': '(86) 3222-0010',
        'email': 'vendas@meionorte.test',
        'bairro': 'Distrito Industrial',
        'cidade': 'Teresina',
        'estado': 'PI',
    },
    {
        'nome': 'Atacadão Bebidas do Piauí Exemplo Ltda',
        'nome_fantasia': 'Atacadão Bebidas Exemplo',
        'tipo_pessoa': 'PJ',
        'cpf_cnpj': '50607080000116',
        'telefone': '(99) 3212-0020',
        'email': 'pedidos@atacadaobebidas.test',
        'bairro': 'Centro',
        'cidade': 'Timon',
        'estado': 'MA',
    },
]

DEMO_PRODUTOS = [
    {
        'codigo': 'ARR-5KG',
        'nome': 'Arroz Tipo 1 5 kg',
        'unidade_medida': 'PCT',
        'preco_venda': Decimal('28.90'),
        'preco_custo': Decimal('21.50'),
        'estoque_minimo': Decimal('15.000'),
    },
    {
        'codigo': 'FEJ-1KG',
        'nome': 'Feijão Carioca 1 kg',
        'unidade_medida': 'PCT',
        'preco_venda': Decimal('9.50'),
        'preco_custo': Decimal('6.80'),
        'estoque_minimo': Decimal('20.000'),
    },
    {
        'codigo': 'CAF-500',
        'nome': 'Café Torrado 500 g',
        'unidade_medida': 'PCT',
        'preco_venda': Decimal('18.90'),
        'preco_custo': Decimal('13.40'),
        'estoque_minimo': Decimal('12.000'),
    },
    {
        'codigo': 'ACU-1KG',
        'nome': 'Açúcar Cristal 1 kg',
        'unidade_medida': 'PCT',
        'preco_venda': Decimal('4.90'),
        'preco_custo': Decimal('3.45'),
        'estoque_minimo': Decimal('25.000'),
    },
    {
        'codigo': 'OLE-900',
        'nome': 'Óleo de Soja 900 ml',
        'unidade_medida': 'UN',
        'preco_venda': Decimal('7.80'),
        'preco_custo': Decimal('5.90'),
        'estoque_minimo': Decimal('18.000'),
    },
    {
        'codigo': 'REF-2L',
        'nome': 'Refrigerante Guaraná 2 L',
        'unidade_medida': 'UN',
        'preco_venda': Decimal('8.50'),
        'preco_custo': Decimal('5.40'),
        'estoque_minimo': Decimal('24.000'),
    },
    {
        'codigo': 'AGU-500',
        'nome': 'Água Mineral Fardo 12x500 ml',
        'unidade_medida': 'CX',
        'preco_venda': Decimal('14.00'),
        'preco_custo': Decimal('9.20'),
        'estoque_minimo': Decimal('10.000'),
    },
    {
        'codigo': 'SAB-1KG',
        'nome': 'Sabão em Pó 1 kg',
        'unidade_medida': 'CX',
        'preco_venda': Decimal('12.50'),
        'preco_custo': Decimal('8.60'),
        'estoque_minimo': Decimal('10.000'),
    },
]

DEMO_MOVIMENTACOES = [
    ('DEMO-ENT-ARR-1', 'ARR-5KG', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('20.000'), Decimal('20.5000'), 'Compra inicial'),
    ('DEMO-ENT-ARR-2', 'ARR-5KG', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('15.000'), Decimal('22.8000'), 'Reposição de estoque'),
    ('DEMO-ENT-FEJ-1', 'FEJ-1KG', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('40.000'), Decimal('6.8000'), 'Compra inicial'),
    ('DEMO-ENT-CAF-1', 'CAF-500', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('8.000'), Decimal('13.0000'), 'Compra inicial'),
    ('DEMO-ENT-CAF-2', 'CAF-500', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('6.000'), Decimal('14.0000'), 'Reposição de estoque'),
    ('DEMO-ENT-ACU-1', 'ACU-1KG', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('50.000'), Decimal('3.4500'), 'Compra inicial'),
    ('DEMO-ENT-OLE-1', 'OLE-900', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('30.000'), Decimal('5.9000'), 'Compra inicial'),
    ('DEMO-AJ-OLE-1', 'OLE-900', MovimentacaoEstoque.TIPO_AJUSTE_NEGATIVO, Decimal('2.000'), None, 'Avaria no descarregamento'),
    ('DEMO-ENT-REF-1', 'REF-2L', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('48.000'), Decimal('5.4000'), 'Compra inicial'),
    ('DEMO-ENT-AGU-1', 'AGU-500', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('12.000'), Decimal('9.2000'), 'Compra inicial'),
    ('DEMO-ENT-SAB-1', 'SAB-1KG', MovimentacaoEstoque.TIPO_ENTRADA, Decimal('20.000'), Decimal('8.6000'), 'Compra inicial'),
]


class Command(BaseCommand):
    help = 'Cria dados de demonstração idempotentes para o LojaNoPonto (Mercadinho Exemplo).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--permitir-demo',
            action='store_true',
            default=False,
            help='Permite executar o seed de demonstração mesmo com DEBUG=False.',
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options.get('permitir_demo'):
            raise CommandError(
                'Recusado: seed_demo só pode rodar com DEBUG=True ou passando --permitir-demo.'
            )

        hoje = date.today()
        senha_env = os.environ.get('DEMO_PASSWORD', '').strip()
        senha_gerada = None
        if not senha_env:
            senha_gerada = secrets.token_urlsafe(12)
        senha_para_novos = senha_env or senha_gerada

        resumo = {
            'usuarios_criados': [],
            'clientes': 0,
            'fornecedores': 0,
            'produtos': 0,
            'movimentacoes': 0,
            'categorias': 0,
            'lancamentos': 0,
            'pedidos': 0,
            'datas_atualizadas': 0,
        }

        with transaction.atomic():
            empresa = Empresa.objects.filter(cnpj=DEMO_EMPRESA_CNPJ).first()
            empresa_criada = False
            if empresa is None:
                empresa = Empresa.objects.create(
                    nome='Mercadinho Exemplo Ltda',
                    nome_fantasia='Mercadinho Exemplo',
                    cnpj=DEMO_EMPRESA_CNPJ,
                    cidade='Teresina',
                    estado='PI',
                    bairro='Centro',
                    logradouro='Rua Exemplo',
                    numero='100',
                    telefone='(86) 3000-0000',
                    email='contato@mercadinhoexemplo.test',
                    modulo_vendas=True,
                    modulo_compras=False,
                    modulo_estoque=True,
                    modulo_financeiro=True,
                )
                empresa_criada = True
            elif empresa.modulo_compras:
                empresa.modulo_compras = False
                empresa.save(update_fields=['modulo_compras'])

            usuarios = {}
            for dados in DEMO_USUARIOS:
                usuario = Usuario.objects.filter(email=dados['email']).first()
                if usuario is not None and usuario.empresa_id != empresa.id:
                    raise CommandError(
                        f"Conflito de tenant: o usuário {dados['email']} já pertence a outra empresa "
                        'e não será reutilizado.'
                    )
                if usuario is None:
                    usuario = Usuario.objects.create_user(
                        email=dados['email'],
                        nome=dados['nome'],
                        password=senha_para_novos,
                        empresa=empresa,
                        cargo=dados['cargo'],
                        departamento=dados['departamento'],
                        is_staff=dados['is_staff'],
                        pode_vender=dados['pode_vender'],
                        pode_comprar=dados['pode_comprar'],
                        pode_gerenciar_estoque=dados['pode_gerenciar_estoque'],
                        pode_ver_financeiro=dados['pode_ver_financeiro'],
                        pode_gerenciar_usuarios=dados['pode_gerenciar_usuarios'],
                    )
                    resumo['usuarios_criados'].append(usuario.email)
                usuarios[dados['email']] = usuario

            admin = usuarios['admin@mercadinhoexemplo.test']
            vendedor = usuarios['vendedor@mercadinhoexemplo.test']
            financeiro = usuarios['financeiro@mercadinhoexemplo.test']

            clientes = {}
            for dados in DEMO_CLIENTES:
                cliente = cliente_obter_por_documento(empresa, dados['cpf_cnpj'])
                if cliente is None:
                    cliente = cliente_criar(empresa=empresa, usuario=vendedor, **dados)
                    resumo['clientes'] += 1
                clientes[dados['cpf_cnpj']] = cliente

            fornecedores = {}
            for dados in DEMO_FORNECEDORES:
                fornecedor = fornecedor_obter_por_documento(empresa, dados['cpf_cnpj'])
                if fornecedor is None:
                    fornecedor = fornecedor_criar(
                        empresa=empresa, usuario=financeiro, **dados
                    )
                    resumo['fornecedores'] += 1
                fornecedores[dados['cpf_cnpj']] = fornecedor

            produtos = {}
            for dados in DEMO_PRODUTOS:
                produto = produto_obter_por_codigo(empresa, dados['codigo'])
                if produto is None:
                    produto = produto_criar(empresa=empresa, usuario=admin, **dados)
                    resumo['produtos'] += 1
                produtos[dados['codigo']] = produto

            for referencia, codigo_prod, tipo, qtd, custo, motivo in DEMO_MOVIMENTACOES:
                ja_existe = (
                    movimentacao_listar(empresa, produto_id=produtos[codigo_prod].id, tipo=tipo)
                    .filter(referencia=referencia)
                    .exists()
                )
                if not ja_existe:
                    movimentacao_registrar(
                        empresa=empresa,
                        produto=produtos[codigo_prod],
                        tipo=tipo,
                        quantidade=qtd,
                        custo_unitario=custo,
                        motivo=motivo,
                        referencia=referencia,
                        usuario=admin,
                    )
                    resumo['movimentacoes'] += 1

            categorias = {}
            for nome, tipo, descricao in (
                ('Vendas', CategoriaFinanceira.TIPO_RECEITA, 'Receitas de vendas da loja.'),
                ('Fornecedores', CategoriaFinanceira.TIPO_DESPESA, 'Compras e reposição de mercadorias.'),
                ('Aluguel e Utilidades', CategoriaFinanceira.TIPO_DESPESA, 'Aluguel, energia e água.'),
            ):
                cat = categoria_listar(empresa, tipo=tipo).filter(nome=nome).first()
                if cat is None:
                    cat = categoria_criar(
                        empresa=empresa,
                        nome=nome,
                        tipo=tipo,
                        descricao=descricao,
                        usuario=financeiro,
                    )
                    resumo['categorias'] += 1
                categorias[(nome, tipo)] = cat

            cat_vendas = categorias[('Vendas', CategoriaFinanceira.TIPO_RECEITA)]
            cat_forn = categorias[('Fornecedores', CategoriaFinanceira.TIPO_DESPESA)]
            cat_aluguel = categorias[('Aluguel e Utilidades', CategoriaFinanceira.TIPO_DESPESA)]

            contas_demo = [
                {
                    'documento': 'DEMO-PAG-001',
                    'tipo': Lancamento.TIPO_PAGAR,
                    'descricao': 'Reposição semanal - Distribuidora Meio-Norte',
                    'categoria': cat_forn,
                    'fornecedor': fornecedores['40506070000130'],
                    'valor': Decimal('1450.00'),
                    'data_emissao': hoje - timedelta(days=15),
                    'data_vencimento': hoje - timedelta(days=5),
                    'baixa': None,
                },
                {
                    'documento': 'DEMO-PAG-002',
                    'tipo': Lancamento.TIPO_PAGAR,
                    'descricao': 'Fardo de bebidas - Atacadão Bebidas Exemplo',
                    'categoria': cat_forn,
                    'fornecedor': fornecedores['50607080000116'],
                    'valor': Decimal('820.00'),
                    'data_emissao': hoje - timedelta(days=10),
                    'data_vencimento': hoje + timedelta(days=5),
                    'baixa': (Decimal('320.00'), hoje - timedelta(days=1), 'pix', 'Entrada parcial'),
                },
                {
                    'documento': 'DEMO-PAG-003',
                    'tipo': Lancamento.TIPO_PAGAR,
                    'descricao': 'Aluguel da loja',
                    'categoria': cat_aluguel,
                    'fornecedor': None,
                    'valor': Decimal('1800.00'),
                    'data_emissao': hoje - timedelta(days=20),
                    'data_vencimento': hoje - timedelta(days=2),
                    'baixa': (Decimal('1800.00'), hoje - timedelta(days=2), 'transferencia', 'Quitado'),
                },
                {
                    'documento': 'DEMO-REC-001',
                    'tipo': Lancamento.TIPO_RECEBER,
                    'descricao': 'Fornecimento a prazo - Lanchonete Sabor do Piauí',
                    'categoria': cat_vendas,
                    'cliente': clientes['20304050000170'],
                    'valor': Decimal('420.00'),
                    'data_emissao': hoje - timedelta(days=25),
                    'data_vencimento': hoje - timedelta(days=5),
                    'baixa': (Decimal('150.00'), hoje - timedelta(days=3), 'dinheiro', 'Pagamento parcial'),
                },
            ]
            for item in contas_demo:
                lanc_existente = (
                    Lancamento.objects.para_empresa(empresa)
                    .filter(documento=item['documento'])
                    .first()
                )
                if lanc_existente is None:
                    campos = {
                        'descricao': item['descricao'],
                        'categoria': item['categoria'],
                        'data_emissao': item['data_emissao'],
                        'data_vencimento': item['data_vencimento'],
                        'documento': item['documento'],
                    }
                    if 'fornecedor' in item:
                        campos['fornecedor'] = item['fornecedor']
                    if 'cliente' in item:
                        campos['cliente'] = item['cliente']
                    lanc = lancamento_criar(
                        empresa=empresa,
                        tipo=item['tipo'],
                        valor=item['valor'],
                        usuario=financeiro,
                        **campos,
                    )
                    if item['baixa'] is not None:
                        val_baixa, data_baixa, forma, obs = item['baixa']
                        lancamento_baixar(
                            empresa=empresa,
                            lancamento_id=lanc.pk,
                            valor=val_baixa,
                            data_baixa=data_baixa,
                            forma_pagamento=forma,
                            observacoes=obs,
                            usuario=financeiro,
                        )
                    resumo['lancamentos'] += 1
                else:
                    if (
                        lanc_existente.data_emissao != item['data_emissao']
                        or lanc_existente.data_vencimento != item['data_vencimento']
                    ):
                        lanc_existente.data_emissao = item['data_emissao']
                        lanc_existente.data_vencimento = item['data_vencimento']
                        lanc_existente.atualizado_por = financeiro
                        lanc_existente.save()
                        resumo['datas_atualizadas'] += 1
                    if item['baixa'] is not None:
                        _, data_baixa, _, obs = item['baixa']
                        baixa = lanc_existente.baixas.filter(observacoes=obs).first()
                        if baixa is not None and baixa.data_baixa != data_baixa:
                            baixa.data_baixa = data_baixa
                            baixa.atualizado_por = financeiro
                            baixa.save()
                            resumo['datas_atualizadas'] += 1

            # Pedidos de venda (identificados por marcador único em observacoes para idempotência)
            def _obter_pedido(marcador: str):
                return (
                    pedido_listar(empresa)
                    .filter(observacoes__contains=marcador)
                    .first()
                )

            def _atualizar_datas_pedido(
                pedido,
                data_pedido: date,
                dias_vencimento: int | None = None,
                data_baixa: date | None = None,
                obs_baixa: str = '',
            ):
                if pedido.data_pedido != data_pedido:
                    pedido.data_pedido = data_pedido
                    pedido.atualizado_por = vendedor
                    pedido.save()
                    resumo['datas_atualizadas'] += 1
                if dias_vencimento is not None and pedido.lancamento_receber_id is not None:
                    lanc = pedido.lancamento_receber
                    novo_venc = data_pedido + timedelta(days=dias_vencimento)
                    if lanc.data_emissao != data_pedido or lanc.data_vencimento != novo_venc:
                        lanc.data_emissao = data_pedido
                        lanc.data_vencimento = novo_venc
                        lanc.atualizado_por = financeiro
                        lanc.save()
                        resumo['datas_atualizadas'] += 1
                    if data_baixa is not None and obs_baixa:
                        baixa = lanc.baixas.filter(observacoes=obs_baixa).first()
                        if baixa is not None and baixa.data_baixa != data_baixa:
                            baixa.data_baixa = data_baixa
                            baixa.atualizado_por = financeiro
                            baixa.save()
                            resumo['datas_atualizadas'] += 1

            data_pv1 = hoje - timedelta(days=3)
            data_baixa_pv1 = hoje - timedelta(days=2)
            p1_existente = _obter_pedido('[DEMO-PV-001]')
            if p1_existente is None:
                p1 = pedido_criar(
                    empresa=empresa,
                    cliente=clientes['20304050000170'],
                    data_pedido=data_pv1,
                    desconto=Decimal('14.10'),
                    observacoes='[DEMO-PV-001] Pedido confirmado com recebimento parcial.',
                    usuario=vendedor,
                )
                item_adicionar(empresa=empresa, pedido_id=p1.pk, produto=produtos['ARR-5KG'], quantidade=Decimal('4.000'), usuario=vendedor)
                item_adicionar(empresa=empresa, pedido_id=p1.pk, produto=produtos['FEJ-1KG'], quantidade=Decimal('5.000'), usuario=vendedor)
                item_adicionar(empresa=empresa, pedido_id=p1.pk, produto=produtos['REF-2L'], quantidade=Decimal('6.000'), usuario=vendedor)
                p1 = pedido_confirmar(empresa=empresa, pedido_id=p1.pk, dias_vencimento=0, categoria=cat_vendas, usuario=vendedor)
                lancamento_baixar(
                    empresa=empresa,
                    lancamento_id=p1.lancamento_receber_id,
                    valor=Decimal('100.00'),
                    data_baixa=data_baixa_pv1,
                    forma_pagamento='pix',
                    observacoes='Sinal pago via PIX',
                    usuario=financeiro,
                )
                resumo['pedidos'] += 1
            else:
                _atualizar_datas_pedido(
                    p1_existente,
                    data_pv1,
                    dias_vencimento=0,
                    data_baixa=data_baixa_pv1,
                    obs_baixa='Sinal pago via PIX',
                )

            data_pv2 = hoje - timedelta(days=1)
            p2_existente = _obter_pedido('[DEMO-PV-002]')
            if p2_existente is None:
                p2 = pedido_criar(
                    empresa=empresa,
                    cliente=clientes['30405060000155'],
                    data_pedido=data_pv2,
                    desconto=Decimal('0.00'),
                    observacoes='[DEMO-PV-002] Pedido confirmado a prazo (30 dias).',
                    usuario=vendedor,
                )
                item_adicionar(empresa=empresa, pedido_id=p2.pk, produto=produtos['CAF-500'], quantidade=Decimal('5.000'), usuario=vendedor)
                item_adicionar(empresa=empresa, pedido_id=p2.pk, produto=produtos['ACU-1KG'], quantidade=Decimal('10.000'), usuario=vendedor)
                item_adicionar(empresa=empresa, pedido_id=p2.pk, produto=produtos['AGU-500'], quantidade=Decimal('4.000'), usuario=vendedor)
                pedido_confirmar(empresa=empresa, pedido_id=p2.pk, dias_vencimento=30, categoria=cat_vendas, usuario=vendedor)
                resumo['pedidos'] += 1
            else:
                _atualizar_datas_pedido(p2_existente, data_pv2, dias_vencimento=30)

            data_pv3 = hoje - timedelta(days=4)
            p3_existente = _obter_pedido('[DEMO-PV-003]')
            if p3_existente is None:
                p3 = pedido_criar(
                    empresa=empresa,
                    cliente=clientes['10020030088'],
                    data_pedido=data_pv3,
                    desconto=Decimal('0.00'),
                    observacoes='[DEMO-PV-003] Pedido confirmado e depois cancelado.',
                    usuario=vendedor,
                )
                item_adicionar(empresa=empresa, pedido_id=p3.pk, produto=produtos['ARR-5KG'], quantidade=Decimal('2.000'), usuario=vendedor)
                item_adicionar(empresa=empresa, pedido_id=p3.pk, produto=produtos['OLE-900'], quantidade=Decimal('3.000'), usuario=vendedor)
                pedido_confirmar(empresa=empresa, pedido_id=p3.pk, dias_vencimento=15, categoria=cat_vendas, usuario=vendedor)
                pedido_cancelar(empresa=empresa, pedido_id=p3.pk, motivo='Cliente desistiu da compra', usuario=vendedor)
                resumo['pedidos'] += 1
            else:
                _atualizar_datas_pedido(p3_existente, data_pv3, dias_vencimento=15)

            p4_existente = _obter_pedido('[DEMO-PV-004]')
            if p4_existente is None:
                p4 = pedido_criar(
                    empresa=empresa,
                    cliente=clientes['20030040094'],
                    data_pedido=hoje,
                    desconto=Decimal('0.00'),
                    observacoes='[DEMO-PV-004] Rascunho pronto para confirmar na apresentação.',
                    usuario=vendedor,
                )
                item_adicionar(empresa=empresa, pedido_id=p4.pk, produto=produtos['SAB-1KG'], quantidade=Decimal('2.000'), usuario=vendedor)
                item_adicionar(empresa=empresa, pedido_id=p4.pk, produto=produtos['FEJ-1KG'], quantidade=Decimal('3.000'), usuario=vendedor)
                resumo['pedidos'] += 1
            else:
                _atualizar_datas_pedido(p4_existente, hoje)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed LojaNoPonto concluído — empresa {'criada' if empresa_criada else 'existente'}: "
                f"{empresa.nome_fantasia} (CNPJ {empresa.cnpj})."
            )
        )
        self.stdout.write(
            f"Novos registros: usuários={len(resumo['usuarios_criados'])}, "
            f"clientes={resumo['clientes']}, fornecedores={resumo['fornecedores']}, "
            f"produtos={resumo['produtos']}, movimentações={resumo['movimentacoes']}, "
            f"categorias={resumo['categorias']}, lançamentos={resumo['lancamentos']}, "
            f"pedidos={resumo['pedidos']}, datas_atualizadas={resumo['datas_atualizadas']}."
        )
        self.stdout.write('Usuários de demonstração:')
        for dados in DEMO_USUARIOS:
            self.stdout.write(f"  - {dados['email']} ({dados['cargo']})")
        if resumo['usuarios_criados']:
            if senha_env:
                self.stdout.write(
                    'Senha inicial dos novos usuários definida pela variável DEMO_PASSWORD.'
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f'Senha gerada (exibida uma única vez para os usuários criados agora): {senha_gerada}'
                    )
                )
        else:
            self.stdout.write('Nenhum usuário novo criado; senhas existentes mantidas.')
