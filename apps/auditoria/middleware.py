import ipaddress

from .signals import clear_audit_context, set_audit_request


class AuditoriaMiddleware:
    """Middleware que captura usuário, IP e User-Agent da requisição para auditoria."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.ip_address = self._get_client_ip(request)
        request.user_agent = request.META.get('HTTP_USER_AGENT', '')
        set_audit_request(request)
        try:
            return self.get_response(request)
        finally:
            clear_audit_context()

    def _get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        candidato = (
            x_forwarded_for.split(',')[0].strip()
            if x_forwarded_for
            else request.META.get('REMOTE_ADDR')
        )
        if not candidato:
            return None
        try:
            return str(ipaddress.ip_address(candidato))
        except ValueError:
            return None
