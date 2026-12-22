from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render

from .forms import ClienteForm, FornecedorForm, ImportacaoCSVForm, ProdutoForm
from .selectors import (
    cliente_listar,
    cliente_obter_por_id,
    fornecedor_listar,
    fornecedor_obter_por_id,
    produto_listar,
    produto_obter_por_id,
)
from .services import (
    cliente_atualizar,
    cliente_criar,
    cliente_desativar,
    clientes_importar_csv,
    fornecedor_atualizar,
    fornecedor_criar,
    fornecedor_desativar,
    produto_atualizar,
    produto_criar,
    produto_desativar,
    produtos_importar_csv,
)


def requer_modulo(campo_modulo: str, campo_permissao: str):
    """Exige usuário logado com empresa ativa, módulo habilitado e permissão."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            empresa = getattr(request.user, 'empresa', None)
            if empresa is None or not empresa.ativo:
                raise PermissionDenied('Usuário sem empresa ativa vinculada.')
            if not getattr(empresa, campo_modulo, False):
                raise PermissionDenied('Este módulo está desativado para a sua empresa.')
            if not (
                request.user.is_superuser
                or getattr(request.user, campo_permissao, False)
            ):
                raise PermissionDenied('Você não tem permissão para acessar este módulo.')
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def _mensagem_erro(exc: ValidationError) -> str:
    if hasattr(exc, 'messages') and exc.messages:
        return '; '.join(exc.messages)
    return str(exc)


# --- Clientes ---


@requer_modulo('modulo_vendas', 'pode_vender')
def cliente_lista(request):
    empresa = request.user.empresa
    busca = request.GET.get('q', '').strip()
    clientes = cliente_listar(empresa, busca=busca)
    return render(
        request,
        'cadastros/clientes_lista.html',
        {'clientes': clientes, 'busca': busca, 'empresa': empresa},
    )


@requer_modulo('modulo_vendas', 'pode_vender')
def cliente_criar_view(request):
    empresa = request.user.empresa
    if request.method == 'POST':
        form = ClienteForm(request.POST, empresa=empresa)
        if form.is_valid():
            try:
                cliente = cliente_criar(
                    empresa=empresa,
                    usuario=request.user,
                    **form.cleaned_data,
                )
                messages.success(request, f'Cliente "{cliente}" criado com sucesso!')
                return redirect('cadastros:cliente_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = ClienteForm(empresa=empresa)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': 'Novo Cliente',
            'icone': 'bi-person-plus',
            'voltar_url': 'cadastros:cliente_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_vendas', 'pode_vender')
def cliente_editar_view(request, pk):
    empresa = request.user.empresa
    cliente = cliente_obter_por_id(empresa, pk)
    if cliente is None:
        raise Http404('Cliente não encontrado.')

    if request.method == 'POST':
        form = ClienteForm(request.POST, instance=cliente)
        if form.is_valid():
            try:
                cliente_atualizar(cliente, usuario=request.user, **form.cleaned_data)
                messages.success(request, 'Cliente atualizado com sucesso!')
                return redirect('cadastros:cliente_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = ClienteForm(instance=cliente)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': 'Editar Cliente',
            'icone': 'bi-person-lines-fill',
            'voltar_url': 'cadastros:cliente_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_vendas', 'pode_vender')
def cliente_desativar_view(request, pk):
    empresa = request.user.empresa
    cliente = cliente_obter_por_id(empresa, pk)
    if cliente is None:
        raise Http404('Cliente não encontrado.')

    if request.method == 'POST':
        cliente_desativar(cliente, usuario=request.user)
        messages.success(request, 'Cliente desativado com sucesso.')
        return redirect('cadastros:cliente_lista')

    return render(
        request,
        'cadastros/confirmar_desativar.html',
        {
            'objeto': cliente,
            'tipo': 'cliente',
            'voltar_url': 'cadastros:cliente_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_vendas', 'pode_vender')
def cliente_importar_csv_view(request):
    empresa = request.user.empresa
    resultado = None
    if request.method == 'POST':
        form = ImportacaoCSVForm(request.POST, request.FILES)
        if form.is_valid():
            resultado = clientes_importar_csv(
                form.cleaned_data['arquivo'],
                empresa=empresa,
                usuario=request.user,
            )
            if resultado['importados'] and not resultado['erros']:
                messages.success(
                    request,
                    f"{resultado['importados']} cliente(s) importado(s) com sucesso.",
                )
            elif resultado['importados'] and resultado['erros']:
                messages.warning(
                    request,
                    f"{resultado['importados']} cliente(s) importado(s), {len(resultado['erros'])} linha(s) com erro.",
                )
            else:
                messages.error(request, 'Nenhum cliente foi importado. Verifique os erros abaixo.')
    else:
        form = ImportacaoCSVForm()

    return render(
        request,
        'cadastros/importar_csv.html',
        {
            'form': form,
            'resultado': resultado,
            'titulo': 'Importar Clientes (CSV)',
            'voltar_url': 'cadastros:cliente_lista',
            'colunas_obrigatorias': 'nome, tipo_pessoa (PF ou PJ), cpf_cnpj',
            'colunas_opcionais': (
                'nome_fantasia, inscricao_estadual, telefone, celular, email, site, '
                'cep, logradouro, numero, complemento, bairro, cidade, estado, observacoes'
            ),
            'exemplo_csv': 'nome;tipo_pessoa;cpf_cnpj;email;cidade;estado\nMaria Silva;PF;52998224725;maria@exemplo.com;São Paulo;SP',
            'empresa': empresa,
        },
    )


# --- Fornecedores ---


@requer_modulo('modulo_compras', 'pode_comprar')
def fornecedor_lista(request):
    empresa = request.user.empresa
    busca = request.GET.get('q', '').strip()
    fornecedores = fornecedor_listar(empresa, busca=busca)
    return render(
        request,
        'cadastros/fornecedores_lista.html',
        {'fornecedores': fornecedores, 'busca': busca, 'empresa': empresa},
    )


@requer_modulo('modulo_compras', 'pode_comprar')
def fornecedor_criar_view(request):
    empresa = request.user.empresa
    if request.method == 'POST':
        form = FornecedorForm(request.POST, empresa=empresa)
        if form.is_valid():
            try:
                fornecedor = fornecedor_criar(
                    empresa=empresa,
                    usuario=request.user,
                    **form.cleaned_data,
                )
                messages.success(request, f'Fornecedor "{fornecedor}" criado com sucesso!')
                return redirect('cadastros:fornecedor_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = FornecedorForm(empresa=empresa)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': 'Novo Fornecedor',
            'icone': 'bi-truck',
            'voltar_url': 'cadastros:fornecedor_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_compras', 'pode_comprar')
def fornecedor_editar_view(request, pk):
    empresa = request.user.empresa
    fornecedor = fornecedor_obter_por_id(empresa, pk)
    if fornecedor is None:
        raise Http404('Fornecedor não encontrado.')

    if request.method == 'POST':
        form = FornecedorForm(request.POST, instance=fornecedor)
        if form.is_valid():
            try:
                fornecedor_atualizar(fornecedor, usuario=request.user, **form.cleaned_data)
                messages.success(request, 'Fornecedor atualizado com sucesso!')
                return redirect('cadastros:fornecedor_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = FornecedorForm(instance=fornecedor)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': 'Editar Fornecedor',
            'icone': 'bi-truck',
            'voltar_url': 'cadastros:fornecedor_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_compras', 'pode_comprar')
def fornecedor_desativar_view(request, pk):
    empresa = request.user.empresa
    fornecedor = fornecedor_obter_por_id(empresa, pk)
    if fornecedor is None:
        raise Http404('Fornecedor não encontrado.')

    if request.method == 'POST':
        fornecedor_desativar(fornecedor, usuario=request.user)
        messages.success(request, 'Fornecedor desativado com sucesso.')
        return redirect('cadastros:fornecedor_lista')

    return render(
        request,
        'cadastros/confirmar_desativar.html',
        {
            'objeto': fornecedor,
            'tipo': 'fornecedor',
            'voltar_url': 'cadastros:fornecedor_lista',
            'empresa': empresa,
        },
    )


# --- Produtos ---


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def produto_lista(request):
    empresa = request.user.empresa
    busca = request.GET.get('q', '').strip()
    produtos = produto_listar(empresa, busca=busca)
    return render(
        request,
        'cadastros/produtos_lista.html',
        {'produtos': produtos, 'busca': busca, 'empresa': empresa},
    )


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def produto_criar_view(request):
    empresa = request.user.empresa
    if request.method == 'POST':
        form = ProdutoForm(request.POST, empresa=empresa)
        if form.is_valid():
            try:
                produto = produto_criar(
                    empresa=empresa,
                    usuario=request.user,
                    **form.cleaned_data,
                )
                messages.success(request, f'Produto "{produto}" criado com sucesso!')
                return redirect('cadastros:produto_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = ProdutoForm(empresa=empresa)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': 'Novo Produto',
            'icone': 'bi-box-seam',
            'voltar_url': 'cadastros:produto_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def produto_editar_view(request, pk):
    empresa = request.user.empresa
    produto = produto_obter_por_id(empresa, pk)
    if produto is None:
        raise Http404('Produto não encontrado.')

    if request.method == 'POST':
        form = ProdutoForm(request.POST, instance=produto)
        if form.is_valid():
            try:
                produto_atualizar(produto, usuario=request.user, **form.cleaned_data)
                messages.success(request, 'Produto atualizado com sucesso!')
                return redirect('cadastros:produto_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = ProdutoForm(instance=produto)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': 'Editar Produto',
            'icone': 'bi-box-seam',
            'voltar_url': 'cadastros:produto_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def produto_desativar_view(request, pk):
    empresa = request.user.empresa
    produto = produto_obter_por_id(empresa, pk)
    if produto is None:
        raise Http404('Produto não encontrado.')

    if request.method == 'POST':
        produto_desativar(produto, usuario=request.user)
        messages.success(request, 'Produto desativado com sucesso.')
        return redirect('cadastros:produto_lista')

    return render(
        request,
        'cadastros/confirmar_desativar.html',
        {
            'objeto': produto,
            'tipo': 'produto',
            'voltar_url': 'cadastros:produto_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def produto_importar_csv_view(request):
    empresa = request.user.empresa
    resultado = None
    if request.method == 'POST':
        form = ImportacaoCSVForm(request.POST, request.FILES)
        if form.is_valid():
            resultado = produtos_importar_csv(
                form.cleaned_data['arquivo'],
                empresa=empresa,
                usuario=request.user,
            )
            if resultado['importados'] and not resultado['erros']:
                messages.success(
                    request,
                    f"{resultado['importados']} produto(s) importado(s) com sucesso.",
                )
            elif resultado['importados'] and resultado['erros']:
                messages.warning(
                    request,
                    f"{resultado['importados']} produto(s) importado(s), {len(resultado['erros'])} linha(s) com erro.",
                )
            else:
                messages.error(request, 'Nenhum produto foi importado. Verifique os erros abaixo.')
    else:
        form = ImportacaoCSVForm()

    return render(
        request,
        'cadastros/importar_csv.html',
        {
            'form': form,
            'resultado': resultado,
            'titulo': 'Importar Produtos (CSV)',
            'voltar_url': 'cadastros:produto_lista',
            'colunas_obrigatorias': 'codigo, nome, preco_venda',
            'colunas_opcionais': 'descricao, unidade_medida (padrão UN), preco_custo, estoque_minimo, ativo',
            'exemplo_csv': 'codigo;nome;unidade_medida;preco_venda;preco_custo;estoque_minimo\nPROD-001;Parafuso M6;UN;1,50;0,80;100',
            'empresa': empresa,
        },
    )
