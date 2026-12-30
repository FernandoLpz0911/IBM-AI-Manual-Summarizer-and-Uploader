import logging
from functools import wraps

from django.http import JsonResponse
from firebase_admin import auth

logger = logging.getLogger(__name__)


def firebase_auth_required(view_func):
    """Check the Firebase token and put the user's id on the request."""
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        scheme, _, token = request.headers.get('Authorization', '').partition(' ')
        if scheme != 'Bearer' or not token:
            return JsonResponse({'error': 'Please sign in first'}, status=401)
        try:
            request.user_id = auth.verify_id_token(token)['uid']
        except (auth.ExpiredIdTokenError, auth.InvalidIdTokenError):
            return JsonResponse({'error': 'Your sign-in has expired. Please sign in again.'}, status=401)
        except Exception:
            logger.exception('Could not check a sign-in token')
            return JsonResponse({'error': 'Could not check your sign-in'}, status=401)
        return view_func(request, *args, **kwargs)

    return wrapped
