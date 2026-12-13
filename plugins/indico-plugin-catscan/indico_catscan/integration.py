"""Helpers for one-click CatScan backend initialization from Indico admin settings."""
import secrets
from urllib.parse import urlparse

import requests

from indico_catscan import _


class CatScanSetupError(RuntimeError):
    """Raised when initializing the CatScan backend connection fails."""


def _build_bot_email(indico_base_url: str) -> str:
    parsed = urlparse(indico_base_url)
    host = parsed.hostname or 'localhost'
    return f'catscan-bot@{host}'


def _ensure_bot_user_and_token(bot_email: str) -> str:
    """Find or create the CatScan admin bot user and issue a PersonalToken."""
    from indico.core.db import db
    from indico.core.oauth.models.personal_tokens import PersonalToken
    from indico.core.oauth.scopes import SCOPES
    from indico.modules.users import User
    from indico.modules.users.operations import create_user, grant_admin

    user = User.query.filter(~User.is_deleted, User.email == bot_email).first()
    if not user:
        user = create_user(
            email=bot_email,
            data={'first_name': 'CatScan', 'last_name': 'Bot'},
            identity=None,
        )
        grant_admin(user)
        db.session.add(user)
        db.session.flush()
    elif not user.is_admin:
        grant_admin(user)
        db.session.flush()

    token = PersonalToken(user=user, name='CatScan Automated Paper Reviewer')
    valid_scopes = set(SCOPES.keys())
    desired = {'read:everything', 'full:everything', 'read:legacy_api', 'write:legacy_api'}
    matched = desired & valid_scopes
    token.scopes = matched if matched else valid_scopes
    raw_token = token.generate_token()
    db.session.add(token)
    db.session.flush()
    return raw_token


def initialize_catscan_integration(api_url: str, timeout: float = 15.0) -> str:
    """
    Create or reuse the CatScan Bot user in Indico, issue a PersonalToken,
    generate a shared internal Bearer token, and push both to CatScan's TOFU
    `/api/indico/setup` endpoint. Returns the generated internal Bearer token.
    """
    from indico.core.config import config
    from indico.core.db import db

    base_api_url = (api_url or '').strip().rstrip('/')
    parsed_api = urlparse(base_api_url)
    if parsed_api.scheme not in ('http', 'https') or not parsed_api.netloc:
        raise CatScanSetupError(_('CatScan Internal API URL must be a valid http(s) URL.'))

    status_url = f'{base_api_url}/api/indico/setup/status'
    try:
        status_resp = requests.get(status_url, timeout=timeout)
    except requests.RequestException as exc:
        raise CatScanSetupError(_('Could not reach CatScan backend at {}: {}').format(status_url, exc)) from exc

    if status_resp.status_code != 200:
        raise CatScanSetupError(
            _('CatScan status check failed with HTTP {}: {}').format(status_resp.status_code, status_resp.text)
        )

    if status_resp.json().get('initialized'):
        raise CatScanSetupError(
            _('CatScan backend is already initialized. Remove indico-integration.json on the CatScan host to reset.')
        )

    indico_base_url = (config.BASE_URL or '').strip().rstrip('/')
    if not indico_base_url:
        raise CatScanSetupError(_('Indico BASE_URL is not configured.'))

    internal_token = secrets.token_hex(32)
    try:
        indico_api_token = _ensure_bot_user_and_token(_build_bot_email(indico_base_url))
        setup_url = f'{base_api_url}/api/indico/setup'
        setup_resp = requests.post(
            setup_url,
            json={
                'indico_base_url': indico_base_url,
                'indico_api_token': indico_api_token,
                'internal_api_token': internal_token,
            },
            timeout=timeout,
        )
    except requests.RequestException as exc:
        db.session.rollback()
        raise CatScanSetupError(_('Failed to send setup request to CatScan backend: {}').format(exc)) from exc
    except Exception:
        db.session.rollback()
        raise

    if setup_resp.status_code == 409:
        db.session.rollback()
        raise CatScanSetupError(
            _('CatScan backend is already initialized. Remove indico-integration.json on the CatScan host to reset.')
        )
    if setup_resp.status_code != 200:
        db.session.rollback()
        raise CatScanSetupError(
            _('CatScan setup failed with HTTP {}: {}').format(setup_resp.status_code, setup_resp.text)
        )

    return internal_token
