from django.utils.cache import add_never_cache_headers, patch_cache_control


class PrivatePagesNotStoredMiddleware:
    """
    Tell browsers not to store pages shown to a signed-in player. On a shared computer, the back
    button would otherwise show the last player's library or friends after they log out.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated:
            add_never_cache_headers(response)
            patch_cache_control(response, private=True)
        return response
