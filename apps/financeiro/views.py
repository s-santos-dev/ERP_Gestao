from datetime import date
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render

from .forms import (
    BaixaForm,
    CancelamentoForm,
    CategoriaForm,
    LancamentoForm,
    PeriodoForm,
)
from .models import Lancamento
from .selectors import (
    categoria_listar,
    fluxo_caixa,
    lancamento_listar,
    lancamento_obter_por_id,
)
from .services import (
    categoria_criar,
    lancamento_baixar,
    lancamento_cancelar,
    lancamento_criar,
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


TITULOS = {
    Lancamento.TIPO_PAGAR: 'Contas a Pagar',
    Lancamento.TIPO_RECEBER: 'Contas a Receber',
}
ROTAS_LISTA = {
    Lancamento.TIPO_PAGAR: 'financeiro:pagar_lista',
    Lancamento.TIPO_RECEBER: 'financeiro:receber_lista',
}


def _lista(request, tipo):
    empresa = request.user.empresa
    status = request.GET.get('status', '').strip()
    if status not in dict(Lancamento.STATUS_CHOICES):
        status = ''
    return render(
        request,
        'financeiro/lancamentos_lista.html',
        {
            'lancamentos': lancamento_listar(empresa, tipo, status or None),
            'status': status,
            'status_choices': Lancamento.STATUS_CHOICES,
            'titulo': TITULOS[tipo],
            'tipo': tipo,
            'rota_lista': ROTAS_LISTA[tipo],
            'rota_criar': (
                'financeiro:pagar_criar'
                if tipo == Lancamento.TIPO_PAGAR
                else 'financeiro:receber_criar'
            ),
            'hoje': date.today(),
            'empresa': empresa,
        },
    )


def _criar(request, tipo):
    empresa = request.user.empresa
    if request.method == 'POST':
        form = LancamentoForm(request.POST, empresa=empresa, tipo=tipo)
        if form.is_valid():
            try:
                lancamento_criar(
                    empresa=empresa, tipo=tipo, usuario=request.user, **form.cleaned_data
                )
                messages.success(request, 'Lançamento criado com sucesso!')
                return redirect(ROTAS_LISTA[tipo])
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = LancamentoForm(empresa=empresa, tipo=tipo)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': f'Nova - {TITULOS[tipo]}',
            'icone': 'bi-cash-stack',
            'voltar_url': ROTAS_LISTA[tipo],
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def pagar_lista(request):
    return _lista(request, Lancamento.TIPO_PAGAR)


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def receber_lista(request):
    return _lista(request, Lancamento.TIPO_RECEBER)


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def pagar_criar_view(request):
    return _criar(request, Lancamento.TIPO_PAGAR)


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def receber_criar_view(request):
    return _criar(request, Lancamento.TIPO_RECEBER)


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def baixar_view(request, pk):
    empresa = request.user.empresa
    lancamento = lancamento_obter_por_id(empresa, pk)
    if lancamento is None:
        raise Http404('Lançamento não encontrado.')
    rota = ROTAS_LISTA[lancamento.tipo]
    if request.method == 'POST':
        form = BaixaForm(request.POST)
        if form.is_valid():
            try:
                lancamento_baixar(
                    empresa=empresa,
                    lancamento_id=lancamento.pk,
                    usuario=request.user,
                    **form.cleaned_data,
                )
                messages.success(request, 'Baixa registrada com sucesso!')
                return redirect(rota)
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = BaixaForm(initial={'valor': lancamento.saldo})
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': f'Baixar: {lancamento.descricao} (saldo {lancamento.saldo})',
            'icone': 'bi-check2-circle',
            'voltar_url': rota,
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def cancelar_view(request, pk):
    empresa = request.user.empresa
    lancamento = lancamento_obter_por_id(empresa, pk)
    if lancamento is None:
        raise Http404('Lançamento não encontrado.')
    rota = ROTAS_LISTA[lancamento.tipo]
    if request.method == 'POST':
        form = CancelamentoForm(request.POST)
        if form.is_valid():
            try:
                lancamento_cancelar(
                    empresa=empresa,
                    lancamento_id=lancamento.pk,
                    motivo=form.cleaned_data.get('motivo', ''),
                    usuario=request.user,
                )
                messages.success(request, 'Lançamento cancelado com sucesso!')
                return redirect(rota)
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = CancelamentoForm()
    return render(
        request,
        'financeiro/confirmar_cancelar.html',
        {
            'lancamento': lancamento,
            'form': form,
            'voltar_url': rota,
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def categoria_lista(request):
    empresa = request.user.empresa
    return render(
        request,
        'financeiro/categorias_lista.html',
        {'categorias': categoria_listar(empresa), 'empresa': empresa},
    )


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def categoria_criar_view(request):
    empresa = request.user.empresa
    if request.method == 'POST':
        form = CategoriaForm(request.POST, empresa=empresa)
        if form.is_valid():
            try:
                categoria_criar(
                    empresa=empresa, usuario=request.user, **form.cleaned_data
                )
                messages.success(request, 'Categoria criada com sucesso!')
                return redirect('financeiro:categoria_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = CategoriaForm(empresa=empresa)
    return render(
        request,
        'cadastros/form.html',
        {
            'form': form,
            'titulo': 'Nova Categoria Financeira',
            'icone': 'bi-tags',
            'voltar_url': 'financeiro:categoria_lista',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_financeiro', 'pode_ver_financeiro')
def fluxo_caixa_view(request):
    empresa = request.user.empresa
    hoje = date.today()
    padrao = {'inicio': hoje.replace(day=1), 'fim': hoje}
    form = PeriodoForm(request.GET or None, initial=padrao)
    inicio, fim = padrao['inicio'], padrao['fim']
    if request.GET and form.is_valid():
        inicio, fim = form.cleaned_data['inicio'], form.cleaned_data['fim']
        if fim < inicio:
            messages.error(request, 'A data final não pode ser anterior à inicial.')
            inicio, fim = padrao['inicio'], padrao['fim']
    return render(
        request,
        'financeiro/fluxo_caixa.html',
        {'fluxo': fluxo_caixa(empresa, inicio, fim), 'form': form, 'empresa': empresa},
    )
