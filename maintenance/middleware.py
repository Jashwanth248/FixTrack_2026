import time
from django.contrib.auth import logout
from django.utils.cache import add_never_cache_headers

class IdleTimeoutMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        if request.user.is_authenticated:
            now = time.time()
            last = request.session.get('last_activity', now)
            if now - last >= 1800:
                logout(request)
            else:
                request.session['last_activity'] = now
        return self.get_response(request)


class NoStoreMiddleware:
    """SRS 3.1.4 / NFR-13: pages served to a signed-in user must never be cached.

    Without this, a browser could show a replaced worker or the next person at a shared
    computer an old copy of a request after access was removed or the user signed out.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated:
            add_never_cache_headers(response)
        return response
