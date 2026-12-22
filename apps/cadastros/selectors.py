"""
Repository Pattern - Consultas de Cadastros Base.
Toda consulta exige empresa e filtra estritamente pelo tenant.
"""

from django.db.models import Q, QuerySet

from .models import Cliente, Fornecedor, Produto


def _filtrar_pessoa(model, empresa, busca: str = '', incluir_inativos: bool = False):
    qs = model.objects.para_empresa(empresa)
    if not incluir_inativos:
        qs = qs.filter(ativo=True)
    termo = (busca or '').strip()
    if termo:
        digitos = ''.join(filter(str.isdigit, termo))
        filtro = (
            Q(nome__icontains=termo)
            | Q(nome_fantasia__icontains=termo)
            | Q(cpf_cnpj__icontains=termo)
            | Q(email__icontains=termo)
        )
        if digitos:
            filtro |= Q(cpf_cnpj__icontains=digitos)
        qs = qs.filter(filtro)
    return qs


def cliente_listar(
    empresa, busca: str = '', incluir_inativos: bool = False
) -> QuerySet[Cliente]:
    return _filtrar_pessoa(Cliente, empresa, busca=busca, incluir_inativos=incluir_inativos)


def cliente_obter_por_id(
    empresa, cliente_id, incluir_inativos: bool = False
) -> Cliente | None:
    qs = Cliente.objects.para_empresa(empresa)
    if not incluir_inativos:
        qs = qs.filter(ativo=True)
    return qs.filter(pk=cliente_id).first()


def cliente_obter_por_documento(empresa, cpf_cnpj: str) -> Cliente | None:
    digitos = ''.join(filter(str.isdigit, str(cpf_cnpj or '')))
    return Cliente.objects.para_empresa(empresa).filter(cpf_cnpj=digitos).first()


def fornecedor_listar(
    empresa, busca: str = '', incluir_inativos: bool = False
) -> QuerySet[Fornecedor]:
    return _filtrar_pessoa(
        Fornecedor, empresa, busca=busca, incluir_inativos=incluir_inativos
    )


def fornecedor_obter_por_id(
    empresa, fornecedor_id, incluir_inativos: bool = False
) -> Fornecedor | None:
    qs = Fornecedor.objects.para_empresa(empresa)
    if not incluir_inativos:
        qs = qs.filter(ativo=True)
    return qs.filter(pk=fornecedor_id).first()


def fornecedor_obter_por_documento(empresa, cpf_cnpj: str) -> Fornecedor | None:
    digitos = ''.join(filter(str.isdigit, str(cpf_cnpj or '')))
    return Fornecedor.objects.para_empresa(empresa).filter(cpf_cnpj=digitos).first()


def produto_listar(
    empresa, busca: str = '', incluir_inativos: bool = False
) -> QuerySet[Produto]:
    qs = Produto.objects.para_empresa(empresa)
    if not incluir_inativos:
        qs = qs.filter(ativo=True)
    termo = (busca or '').strip()
    if termo:
        qs = qs.filter(
            Q(codigo__icontains=termo)
            | Q(nome__icontains=termo)
            | Q(descricao__icontains=termo)
        )
    return qs


def produto_obter_por_id(
    empresa, produto_id, incluir_inativos: bool = False
) -> Produto | None:
    qs = Produto.objects.para_empresa(empresa)
    if not incluir_inativos:
        qs = qs.filter(ativo=True)
    return qs.filter(pk=produto_id).first()


def produto_obter_por_codigo(empresa, codigo: str) -> Produto | None:
    return (
        Produto.objects.para_empresa(empresa)
        .filter(codigo=(codigo or '').strip())
        .first()
    )
