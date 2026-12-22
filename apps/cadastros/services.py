"""
Service Layer - Regras de Negócio de Cadastros Base e Importação CSV.
"""

import csv
import io
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction

from apps.core.utils import limpar_e_validar_documento

from .models import Cliente, Fornecedor, Produto
from .selectors import (
    cliente_obter_por_documento,
    fornecedor_obter_por_documento,
    produto_obter_por_codigo,
)

CAMPOS_PESSOA_PERMITIDOS = {
    'nome',
    'nome_fantasia',
    'tipo_pessoa',
    'cpf_cnpj',
    'inscricao_estadual',
    'telefone',
    'celular',
    'email',
    'site',
    'cep',
    'logradouro',
    'numero',
    'complemento',
    'bairro',
    'cidade',
    'estado',
    'observacoes',
}

CAMPOS_PRODUTO_PERMITIDOS = {
    'codigo',
    'nome',
    'descricao',
    'unidade_medida',
    'preco_venda',
    'preco_custo',
    'estoque_minimo',
    'ativo',
}

UNIDADES_VALIDAS = {codigo for codigo, _ in Produto.UNIDADE_CHOICES}


def _exigir_empresa(empresa):
    if empresa is None:
        raise ValidationError('Empresa é obrigatória.')


def _para_decimal(valor, campo: str) -> Decimal:
    if isinstance(valor, bool) or isinstance(valor, float):
        raise ValidationError(
            f'O campo "{campo}" deve usar Decimal (string, int ou Decimal), nunca float.'
        )
    if isinstance(valor, Decimal):
        resultado = valor
    elif isinstance(valor, int):
        resultado = Decimal(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace(' ', '')
        if not texto:
            raise ValidationError(f'O campo "{campo}" não pode ficar vazio.')
        if ',' in texto and '.' in texto:
            if texto.rfind(',') > texto.rfind('.'):
                texto = texto.replace('.', '').replace(',', '.')
            else:
                texto = texto.replace(',', '')
        elif ',' in texto:
            texto = texto.replace(',', '.')
        try:
            resultado = Decimal(texto)
        except InvalidOperation as exc:
            raise ValidationError(
                f'Valor decimal inválido para "{campo}": "{valor}".'
            ) from exc
    else:
        raise ValidationError(f'Valor inválido para "{campo}".')

    if not resultado.is_finite() or resultado < Decimal('0'):
        raise ValidationError(f'O campo "{campo}" não pode ser negativo.')
    return resultado


def _criar_pessoa(
    model,
    buscar_por_documento,
    *,
    empresa,
    nome: str,
    tipo_pessoa: str,
    cpf_cnpj: str,
    usuario=None,
    **kwargs,
):
    _exigir_empresa(empresa)
    nome_limpo = (nome or '').strip()
    if not nome_limpo:
        raise ValidationError('Nome / Razão Social é obrigatório.')

    tipo = (tipo_pessoa or '').strip().upper()
    try:
        documento = limpar_e_validar_documento(cpf_cnpj, tipo)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    if buscar_por_documento(empresa, documento):
        raise ValidationError(
            f'Já existe um cadastro com este CPF/CNPJ nesta empresa.'
        )

    extras = {k: v for k, v in kwargs.items() if k in CAMPOS_PESSOA_PERMITIDOS}
    extras.pop('empresa', None)
    return model.objects.create(
        empresa=empresa,
        nome=nome_limpo,
        tipo_pessoa=tipo,
        cpf_cnpj=documento,
        criado_por=usuario,
        atualizado_por=usuario,
        **extras,
    )


def _atualizar_pessoa(instance, buscar_por_documento, *, usuario=None, **dados):
    empresa = instance.empresa
    _exigir_empresa(empresa)

    tipo = str(dados.get('tipo_pessoa', instance.tipo_pessoa)).strip().upper()
    doc_bruto = dados.get('cpf_cnpj', instance.cpf_cnpj)
    try:
        documento = limpar_e_validar_documento(doc_bruto, tipo)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    existente = buscar_por_documento(empresa, documento)
    if existente and existente.pk != instance.pk:
        raise ValidationError('CPF/CNPJ já está em uso por outro cadastro nesta empresa.')

    if 'nome' in dados:
        nome_limpo = (dados['nome'] or '').strip()
        if not nome_limpo:
            raise ValidationError('Nome / Razão Social é obrigatório.')
        instance.nome = nome_limpo

    instance.tipo_pessoa = tipo
    instance.cpf_cnpj = documento

    for campo, valor in dados.items():
        if campo in CAMPOS_PESSOA_PERMITIDOS and campo not in {
            'nome',
            'tipo_pessoa',
            'cpf_cnpj',
        }:
            setattr(instance, campo, valor)

    if usuario is not None:
        instance.atualizado_por = usuario
    instance.save()
    return instance


def _desativar_registro(instance, *, usuario=None):
    instance.ativo = False
    if usuario is not None:
        instance.atualizado_por = usuario
        instance.save(update_fields=['ativo', 'atualizado_por', 'atualizado_em'])
    else:
        instance.save(update_fields=['ativo', 'atualizado_em'])


# --- Clientes ---


def cliente_criar(
    *, empresa, nome: str, tipo_pessoa: str, cpf_cnpj: str, usuario=None, **kwargs
) -> Cliente:
    return _criar_pessoa(
        Cliente,
        cliente_obter_por_documento,
        empresa=empresa,
        nome=nome,
        tipo_pessoa=tipo_pessoa,
        cpf_cnpj=cpf_cnpj,
        usuario=usuario,
        **kwargs,
    )


def cliente_atualizar(cliente: Cliente, *, usuario=None, **dados) -> Cliente:
    return _atualizar_pessoa(
        cliente, cliente_obter_por_documento, usuario=usuario, **dados
    )


def cliente_desativar(cliente: Cliente, *, usuario=None) -> None:
    _desativar_registro(cliente, usuario=usuario)


# --- Fornecedores ---


def fornecedor_criar(
    *, empresa, nome: str, tipo_pessoa: str, cpf_cnpj: str, usuario=None, **kwargs
) -> Fornecedor:
    return _criar_pessoa(
        Fornecedor,
        fornecedor_obter_por_documento,
        empresa=empresa,
        nome=nome,
        tipo_pessoa=tipo_pessoa,
        cpf_cnpj=cpf_cnpj,
        usuario=usuario,
        **kwargs,
    )


def fornecedor_atualizar(fornecedor: Fornecedor, *, usuario=None, **dados) -> Fornecedor:
    return _atualizar_pessoa(
        fornecedor, fornecedor_obter_por_documento, usuario=usuario, **dados
    )


def fornecedor_desativar(fornecedor: Fornecedor, *, usuario=None) -> None:
    _desativar_registro(fornecedor, usuario=usuario)


# --- Produtos ---


def produto_criar(
    *,
    empresa,
    codigo: str,
    nome: str,
    preco_venda,
    preco_custo=Decimal('0.00'),
    estoque_minimo=Decimal('0.000'),
    unidade_medida: str = 'UN',
    descricao: str = '',
    ativo: bool = True,
    usuario=None,
) -> Produto:
    _exigir_empresa(empresa)
    codigo_limpo = (codigo or '').strip()
    nome_limpo = (nome or '').strip()
    if not codigo_limpo:
        raise ValidationError('Código interno é obrigatório.')
    if not nome_limpo:
        raise ValidationError('Nome do produto é obrigatório.')

    unidade = (unidade_medida or 'UN').strip().upper()
    if unidade not in UNIDADES_VALIDAS:
        raise ValidationError(f'Unidade de medida inválida: "{unidade_medida}".')

    if produto_obter_por_codigo(empresa, codigo_limpo):
        raise ValidationError('Já existe um produto com este código nesta empresa.')

    return Produto.objects.create(
        empresa=empresa,
        codigo=codigo_limpo,
        nome=nome_limpo,
        descricao=(descricao or '').strip(),
        unidade_medida=unidade,
        preco_venda=_para_decimal(preco_venda, 'preco_venda'),
        preco_custo=_para_decimal(preco_custo, 'preco_custo'),
        estoque_minimo=_para_decimal(estoque_minimo, 'estoque_minimo'),
        ativo=bool(ativo),
        criado_por=usuario,
        atualizado_por=usuario,
    )


def produto_atualizar(produto: Produto, *, usuario=None, **dados) -> Produto:
    _exigir_empresa(produto.empresa)

    if 'codigo' in dados:
        codigo_limpo = (dados['codigo'] or '').strip()
        if not codigo_limpo:
            raise ValidationError('Código interno é obrigatório.')
        existente = produto_obter_por_codigo(produto.empresa, codigo_limpo)
        if existente and existente.pk != produto.pk:
            raise ValidationError('Já existe um produto com este código nesta empresa.')
        produto.codigo = codigo_limpo

    if 'nome' in dados:
        nome_limpo = (dados['nome'] or '').strip()
        if not nome_limpo:
            raise ValidationError('Nome do produto é obrigatório.')
        produto.nome = nome_limpo

    if 'unidade_medida' in dados:
        unidade = (dados['unidade_medida'] or '').strip().upper()
        if unidade not in UNIDADES_VALIDAS:
            raise ValidationError(
                f'Unidade de medida inválida: "{dados["unidade_medida"]}".'
            )
        produto.unidade_medida = unidade

    for campo_decimal in ('preco_venda', 'preco_custo', 'estoque_minimo'):
        if campo_decimal in dados:
            setattr(
                produto,
                campo_decimal,
                _para_decimal(dados[campo_decimal], campo_decimal),
            )

    if 'descricao' in dados:
        produto.descricao = (dados['descricao'] or '').strip()

    if 'ativo' in dados:
        produto.ativo = bool(dados['ativo'])

    if usuario is not None:
        produto.atualizado_por = usuario
    produto.save()
    return produto


def produto_desativar(produto: Produto, *, usuario=None) -> None:
    _desativar_registro(produto, usuario=usuario)


# --- Importação CSV ---


def _ler_csv(arquivo) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    conteudo_bruto = arquivo.read()
    if isinstance(conteudo_bruto, bytes):
        try:
            texto = conteudo_bruto.decode('utf-8-sig')
        except UnicodeDecodeError:
            texto = conteudo_bruto.decode('latin-1')
    else:
        texto = conteudo_bruto

    linhas_texto = texto.splitlines()
    if not linhas_texto:
        return [], []

    cabecalho_bruto = linhas_texto[0]
    delimitador = ';' if cabecalho_bruto.count(';') > cabecalho_bruto.count(',') else ','
    reader = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
    if not reader.fieldnames:
        return [], []

    cabecalhos = [campo.strip().lower() for campo in reader.fieldnames if campo]
    linhas = []
    for num_linha, row in enumerate(reader, start=2):
        normalizada = {
            (k.strip().lower() if k else ''): (v.strip() if isinstance(v, str) else '')
            for k, v in row.items()
            if k
        }
        if not any(normalizada.values()):
            continue
        linhas.append((num_linha, normalizada))
    return cabecalhos, linhas


def _formatar_erro(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        if hasattr(exc, 'messages') and exc.messages:
            return '; '.join(exc.messages)
    return str(exc)


def _interpretar_booleano(valor: str, default: bool = True) -> bool:
    texto = (valor or '').strip().lower()
    if not texto:
        return default
    if texto in {'1', 'true', 'sim', 's', 'ativo', 'yes'}:
        return True
    if texto in {'0', 'false', 'nao', 'não', 'n', 'inativo', 'no'}:
        return False
    raise ValidationError(f'Valor booleano inválido para "ativo": "{valor}".')


def clientes_importar_csv(arquivo, *, empresa, usuario=None) -> dict:
    """Importa clientes de CSV com validação linha a linha dentro da empresa."""
    _exigir_empresa(empresa)
    cabecalhos, linhas = _ler_csv(arquivo)
    obrigatorios = {'nome', 'tipo_pessoa', 'cpf_cnpj'}
    faltantes = sorted(obrigatorios - set(cabecalhos))
    if not cabecalhos:
        return {
            'total_linhas': 0,
            'importados': 0,
            'erros': [{'linha': 1, 'erro': 'Arquivo CSV vazio ou sem cabeçalho.'}],
        }
    if faltantes:
        return {
            'total_linhas': 0,
            'importados': 0,
            'erros': [
                {
                    'linha': 1,
                    'erro': f'Colunas obrigatórias ausentes: {", ".join(faltantes)}.',
                }
            ],
        }

    importados = 0
    erros = []

    for num_linha, row in linhas:
        try:
            with transaction.atomic():
                email = row.get('email', '')
                if email:
                    validate_email(email)
                estado = row.get('estado', '').upper()
                if estado and len(estado) != 2:
                    raise ValidationError('UF deve conter 2 caracteres.')

                extras = {
                    campo: row.get(campo, '')
                    for campo in CAMPOS_PESSOA_PERMITIDOS
                    if campo not in {'nome', 'tipo_pessoa', 'cpf_cnpj', 'email', 'estado'}
                    and campo in row
                }
                cliente_criar(
                    empresa=empresa,
                    nome=row.get('nome', ''),
                    tipo_pessoa=row.get('tipo_pessoa', ''),
                    cpf_cnpj=row.get('cpf_cnpj', ''),
                    email=email,
                    estado=estado,
                    usuario=usuario,
                    **extras,
                )
            importados += 1
        except (ValidationError, ValueError, IntegrityError) as exc:
            erros.append({'linha': num_linha, 'erro': _formatar_erro(exc)})

    return {
        'total_linhas': len(linhas),
        'importados': importados,
        'erros': erros,
    }


def produtos_importar_csv(arquivo, *, empresa, usuario=None) -> dict:
    """Importa produtos de CSV com validação linha a linha dentro da empresa."""
    _exigir_empresa(empresa)
    cabecalhos, linhas = _ler_csv(arquivo)
    obrigatorios = {'codigo', 'nome', 'preco_venda'}
    faltantes = sorted(obrigatorios - set(cabecalhos))
    if not cabecalhos:
        return {
            'total_linhas': 0,
            'importados': 0,
            'erros': [{'linha': 1, 'erro': 'Arquivo CSV vazio ou sem cabeçalho.'}],
        }
    if faltantes:
        return {
            'total_linhas': 0,
            'importados': 0,
            'erros': [
                {
                    'linha': 1,
                    'erro': f'Colunas obrigatórias ausentes: {", ".join(faltantes)}.',
                }
            ],
        }

    importados = 0
    erros = []

    for num_linha, row in linhas:
        try:
            with transaction.atomic():
                produto_criar(
                    empresa=empresa,
                    codigo=row.get('codigo', ''),
                    nome=row.get('nome', ''),
                    descricao=row.get('descricao', ''),
                    unidade_medida=row.get('unidade_medida') or 'UN',
                    preco_venda=row.get('preco_venda', ''),
                    preco_custo=row.get('preco_custo') or '0.00',
                    estoque_minimo=row.get('estoque_minimo') or '0.000',
                    ativo=_interpretar_booleano(row.get('ativo', ''), default=True),
                    usuario=usuario,
                )
            importados += 1
        except (ValidationError, ValueError, IntegrityError) as exc:
            erros.append({'linha': num_linha, 'erro': _formatar_erro(exc)})

    return {
        'total_linhas': len(linhas),
        'importados': importados,
        'erros': erros,
    }
