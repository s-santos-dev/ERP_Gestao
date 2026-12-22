# apps/core/utils.py (novo arquivo utilitário)
def limpar_cnpj(cnpj: str) -> str:
    """Remove pontuação e valida os 14 dígitos do CNPJ."""
    cnpj_limpo = ''.join(filter(str.isdigit, cnpj))
    if len(cnpj_limpo) != 14:
        raise ValueError('CNPJ deve conter 14 dígitos.')
    return cnpj_limpo


def validar_cpf(cpf: str) -> str:
    """Remove pontuação e valida os 11 dígitos e dígitos verificadores do CPF."""
    digitos = ''.join(filter(str.isdigit, str(cpf or '')))
    if len(digitos) != 11 or len(set(digitos)) == 1:
        raise ValueError('CPF inválido.')

    soma_1 = sum(int(digitos[i]) * (10 - i) for i in range(9))
    dv_1 = (soma_1 * 10) % 11
    dv_1 = 0 if dv_1 == 10 else dv_1
    if dv_1 != int(digitos[9]):
        raise ValueError('CPF inválido.')

    soma_2 = sum(int(digitos[i]) * (11 - i) for i in range(10))
    dv_2 = (soma_2 * 10) % 11
    dv_2 = 0 if dv_2 == 10 else dv_2
    if dv_2 != int(digitos[10]):
        raise ValueError('CPF inválido.')

    return digitos


def validar_cnpj(cnpj: str) -> str:
    """Remove pontuação e valida os 14 dígitos e dígitos verificadores do CNPJ."""
    digitos = ''.join(filter(str.isdigit, str(cnpj or '')))
    if len(digitos) != 14 or len(set(digitos)) == 1:
        raise ValueError('CNPJ inválido.')

    pesos_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    resto_1 = sum(int(digitos[i]) * pesos_1[i] for i in range(12)) % 11
    dv_1 = 0 if resto_1 < 2 else 11 - resto_1
    if dv_1 != int(digitos[12]):
        raise ValueError('CNPJ inválido.')

    pesos_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    resto_2 = sum(int(digitos[i]) * pesos_2[i] for i in range(13)) % 11
    dv_2 = 0 if resto_2 < 2 else 11 - resto_2
    if dv_2 != int(digitos[13]):
        raise ValueError('CNPJ inválido.')

    return digitos


def limpar_e_validar_documento(documento: str, tipo_pessoa: str) -> str:
    """Limpa e valida CPF (PF) ou CNPJ (PJ)."""
    if tipo_pessoa == 'PF':
        return validar_cpf(documento)
    if tipo_pessoa == 'PJ':
        return validar_cnpj(documento)
    raise ValueError('Tipo de pessoa inválido. Use PF ou PJ.')