import pytest

from apps.empresas.models import Empresa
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
