import importlib
import sys
import types
from enum import Enum
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


def _install_indico_stubs():
    """Install minimal stubs for Indico/Flask/WTForms so plugin logic can be unit-tested standalone."""
    indico = types.ModuleType("indico")
    indico_core = types.ModuleType("indico.core")
    indico_signals = types.ModuleType("indico.core.signals")
    indico_signals.core = SimpleNamespace(
        import_tasks=object(),
        after_commit=object(),
        form_validated=object(),
    )
    indico_signals.event = SimpleNamespace(
        get_feature_definitions=object(),
    )

    indico_config_mod = types.ModuleType("indico.core.config")
    indico_config_mod.config = SimpleNamespace(BASE_URL="https://indico.pasj.jp")

    indico_db_mod = types.ModuleType("indico.core.db")
    indico_db_mod.db = SimpleNamespace(
        session=SimpleNamespace(
            add=MagicMock(),
            flush=MagicMock(),
            rollback=MagicMock(),
        )
    )

    class _FakePersonalToken:
        def __init__(self, user=None, name=None):
            self.user = user
            self.name = name
            self.scopes = set()

        def generate_token(self):
            return "indp_generated_token_123"

    indico_oauth_tokens = types.ModuleType("indico.core.oauth.models.personal_tokens")
    indico_oauth_tokens.PersonalToken = _FakePersonalToken

    indico_oauth_scopes = types.ModuleType("indico.core.oauth.scopes")
    indico_oauth_scopes.SCOPES = {
        "read:everything": "Read everything",
        "full:everything": "Full access",
    }

    class _FakeColumn:
        def __invert__(self):
            return self

        def __eq__(self, other):
            return self

    class _FakeUser:
        is_deleted = _FakeColumn()
        email = _FakeColumn()
        query = MagicMock()

        def __init__(self, email, is_admin=False):
            self.email = email
            self.is_admin = is_admin

    indico_users_mod = types.ModuleType("indico.modules.users")
    indico_users_mod.User = _FakeUser

    def _fake_create_user(email, data=None, identity=None):
        return _FakeUser(email=email, is_admin=False)

    def _fake_grant_admin(user):
        user.is_admin = True

    indico_users_ops = types.ModuleType("indico.modules.users.operations")
    indico_users_ops.create_user = MagicMock(side_effect=_fake_create_user)
    indico_users_ops.grant_admin = MagicMock(side_effect=_fake_grant_admin)

    indico_celery_mod = types.ModuleType("indico.core.celery")

    class _FakeCelery:
        def task(self, *args, **kwargs):
            def decorator(fn):
                class _TaskWrapper:
                    def __call__(self, *a, **kw):
                        return fn(self, *a, **kw)

                    def retry(self, exc=None):
                        raise RuntimeError("RETRY_TRIGGERED") from exc

                    delay = MagicMock()

                return _TaskWrapper()

            return decorator

    indico_celery_mod.celery = _FakeCelery()

    indico_plugins_mod = types.ModuleType("indico.core.plugins")

    class _FakeIndicoPlugin:
        settings = {}

        def init(self):
            pass

        def connect(self, *args, **kwargs):
            pass

    indico_plugins_mod.IndicoPlugin = _FakeIndicoPlugin

    indico_util = types.ModuleType("indico.util")
    indico_i18n = types.ModuleType("indico.util.i18n")
    indico_i18n.make_bound_gettext = lambda domain: (lambda s: s)

    class _EditableType(Enum):
        paper = 1
        poster = 2

    class _RevisionType(Enum):
        new = 1
        ready_for_review = 2
        replacement = 9
        changes_acceptance = 5

    class _EventType(Enum):
        conference = 1
        meeting = 2
        lecture = 3

    class _FakeEventFeature:
        name = None
        plugin = None
        friendly_name = None
        description = None
        requires = frozenset()

        @classmethod
        def is_default_for_event(cls, event):
            return False

        @classmethod
        def is_allowed_for_event(cls, event):
            return True

    indico_events_models = types.ModuleType("indico.modules.events.models")
    indico_events_models_events = types.ModuleType("indico.modules.events.models.events")
    indico_events_models_events.EventType = _EventType

    indico_events_features = types.ModuleType("indico.modules.events.features")
    indico_events_features_base = types.ModuleType("indico.modules.events.features.base")
    indico_events_features_base.EventFeature = _FakeEventFeature

    indico_editable = types.ModuleType("indico.modules.events.editing.models.editable")
    indico_editable.EditableType = _EditableType

    indico_revisions = types.ModuleType("indico.modules.events.editing.models.revisions")
    indico_revisions.EditingRevision = object()
    indico_revisions.RevisionType = _RevisionType

    indico_forms_base = types.ModuleType("indico.web.forms.base")
    indico_forms_base.IndicoForm = type("IndicoForm", (), {})

    indico_forms_fields = types.ModuleType("indico.web.forms.fields")
    indico_forms_fields.IndicoPasswordField = lambda *a, **kw: ("password", a, kw)

    flask_mod = types.ModuleType("flask")
    flask_mod.g = SimpleNamespace()
    flask_mod.flash = MagicMock()

    sa_mod = types.ModuleType("sqlalchemy")
    sa_mod.event = SimpleNamespace(listen=MagicMock())

    wtforms_mod = types.ModuleType("wtforms")
    wtforms_fields = types.ModuleType("wtforms.fields")
    wtforms_fields.BooleanField = lambda *a, **kw: ("bool", a, kw)
    wtforms_fields.StringField = lambda *a, **kw: ("str", a, kw)
    wtforms_validators = types.ModuleType("wtforms.validators")
    wtforms_validators.DataRequired = lambda *a, **kw: ("required", a, kw)

    modules = {
        "indico": indico,
        "indico.core": indico_core,
        "indico.core.config": indico_config_mod,
        "indico.core.db": indico_db_mod,
        "indico.core.oauth": types.ModuleType("indico.core.oauth"),
        "indico.core.oauth.models": types.ModuleType("indico.core.oauth.models"),
        "indico.core.oauth.models.personal_tokens": indico_oauth_tokens,
        "indico.core.oauth.scopes": indico_oauth_scopes,
        "indico.core.signals": indico_signals,
        "indico.core.celery": indico_celery_mod,
        "indico.core.plugins": indico_plugins_mod,
        "indico.util": indico_util,
        "indico.util.i18n": indico_i18n,
        "indico.modules": types.ModuleType("indico.modules"),
        "indico.modules.users": indico_users_mod,
        "indico.modules.users.operations": indico_users_ops,
        "indico.modules.events": types.ModuleType("indico.modules.events"),
        "indico.modules.events.models": indico_events_models,
        "indico.modules.events.models.events": indico_events_models_events,
        "indico.modules.events.features": indico_events_features,
        "indico.modules.events.features.base": indico_events_features_base,
        "indico.modules.events.editing": types.ModuleType("indico.modules.events.editing"),
        "indico.modules.events.editing.models": types.ModuleType("indico.modules.events.editing.models"),
        "indico.modules.events.editing.models.editable": indico_editable,
        "indico.modules.events.editing.models.revisions": indico_revisions,
        "indico.web": types.ModuleType("indico.web"),
        "indico.web.forms": types.ModuleType("indico.web.forms"),
        "indico.web.forms.base": indico_forms_base,
        "indico.web.forms.fields": indico_forms_fields,
        "flask": flask_mod,
        "sqlalchemy": sa_mod,
        "wtforms": wtforms_mod,
        "wtforms.fields": wtforms_fields,
        "wtforms.validators": wtforms_validators,
    }
    try:
        import requests  # noqa: F401
    except ModuleNotFoundError:
        requests_mod = types.ModuleType("requests")

        class _RequestException(Exception):
            pass

        class _HTTPError(_RequestException):
            pass

        requests_mod.RequestException = _RequestException
        requests_mod.HTTPError = _HTTPError
        requests_mod.get = MagicMock()
        requests_mod.post = MagicMock()
        modules["requests"] = requests_mod
    return modules


@pytest.fixture
def plugin_modules(monkeypatch):
    stubs = _install_indico_stubs()
    for name, mod in stubs.items():
        monkeypatch.setitem(sys.modules, name, mod)
    for mod_name in (
        "indico_catscan",
        "indico_catscan.integration",
        "indico_catscan.plugin",
        "indico_catscan.tasks",
    ):
        sys.modules.pop(mod_name, None)
    plugin_mod = importlib.import_module("indico_catscan.plugin")
    tasks_mod = importlib.import_module("indico_catscan.tasks")
    integration_mod = importlib.import_module("indico_catscan.integration")
    return plugin_mod, tasks_mod, integration_mod, stubs


def test_task_sends_bearer_token_and_returns_result(plugin_modules, monkeypatch):
    _, tasks_mod, _, _ = plugin_modules
    fake_resp = MagicMock(status_code=200)
    fake_resp.json.return_value = {"report_id": "abc123", "template": "pasj"}
    post_mock = MagicMock(return_value=fake_resp)
    monkeypatch.setattr(tasks_mod.requests, "post", post_mock)

    res = tasks_mod.trigger_catscan_scan("http://127.0.0.1:8001/", 5, 19, token="secret-tok")
    assert res["report_id"] == "abc123"
    _, kwargs = post_mock.call_args
    assert kwargs["headers"]["Authorization"] == "Bearer secret-tok"
    assert post_mock.call_args.args[0] == "http://127.0.0.1:8001/api/indico/events/5/contributions/19/scan"


def test_task_does_not_retry_on_400_client_error(plugin_modules, monkeypatch):
    _, tasks_mod, _, _ = plugin_modules
    fake_resp = MagicMock(status_code=400, text="No editable Word or LaTeX file")
    monkeypatch.setattr(tasks_mod.requests, "post", MagicMock(return_value=fake_resp))

    res = tasks_mod.trigger_catscan_scan("http://127.0.0.1:8001", 5, 19, token="secret-tok")
    assert res["status"] == "skipped"
    assert res["http_status"] == 400


def test_task_retries_on_503_server_error(plugin_modules, monkeypatch):
    _, tasks_mod, _, _ = plugin_modules
    fake_resp = MagicMock(status_code=503, text="Service unavailable")
    fake_resp.raise_for_status.side_effect = tasks_mod.requests.HTTPError("503")
    monkeypatch.setattr(tasks_mod.requests, "post", MagicMock(return_value=fake_resp))

    with pytest.raises(RuntimeError, match="RETRY_TRIGGERED"):
        tasks_mod.trigger_catscan_scan("http://127.0.0.1:8001", 5, 19)


def test_revision_insert_queues_only_paper_submissions(plugin_modules):
    plugin_mod, _, _, stubs = plugin_modules
    EditableType = stubs["indico.modules.events.editing.models.editable"].EditableType
    RevisionType = stubs["indico.modules.events.editing.models.revisions"].RevisionType
    flask_g = stubs["flask"].g

    plugin = plugin_mod.CatScanPlugin()
    plugin.settings = {"auto_scan": True, "api_url": "http://127.0.0.1:8001", "token": "tok"}

    # Non-paper editable should be ignored
    enabled_event = SimpleNamespace(has_feature=lambda name: name == "catscan")
    poster_target = SimpleNamespace(
        id=1,
        type=RevisionType.new,
        editable=SimpleNamespace(
            type=EditableType.poster,
            contribution=SimpleNamespace(event_id=1, id=2, event=enabled_event),
        ),
    )
    plugin._on_revision_insert(None, None, poster_target)
    assert not hasattr(flask_g, "_catscan_pending_scans")

    # Non-submission revision type should be ignored
    comment_rev = SimpleNamespace(
        id=2,
        type=RevisionType.changes_acceptance,
        editable=SimpleNamespace(
            type=EditableType.paper,
            contribution=SimpleNamespace(event_id=1, id=2, event=enabled_event),
        ),
    )
    plugin._on_revision_insert(None, None, comment_rev)
    assert not hasattr(flask_g, "_catscan_pending_scans")

    # Event without catscan feature enabled should be ignored
    disabled_event = SimpleNamespace(has_feature=lambda name: False)
    disabled_rev = SimpleNamespace(
        id=3,
        type=RevisionType.new,
        editable=SimpleNamespace(
            type=EditableType.paper,
            contribution=SimpleNamespace(event_id=7, id=41, event=disabled_event),
        ),
    )
    plugin._on_revision_insert(None, None, disabled_rev)
    assert not hasattr(flask_g, "_catscan_pending_scans")

    # Valid paper submission on catscan-enabled event should be queued
    valid_rev = SimpleNamespace(
        id=4,
        type=RevisionType.ready_for_review,
        editable=SimpleNamespace(
            type=EditableType.paper,
            contribution=SimpleNamespace(event_id=7, id=42, event=enabled_event),
        ),
    )
    plugin._on_revision_insert(None, None, valid_rev)
    assert flask_g._catscan_pending_scans == {(7, 42)}


def test_catscan_event_feature_definition(plugin_modules):
    plugin_mod, _, _, stubs = plugin_modules
    EventType = stubs["indico.modules.events.models.events"].EventType

    plugin = plugin_mod.CatScanPlugin()
    feature = plugin._get_feature_definitions(None)
    assert feature is plugin_mod.CatScanFeature
    assert feature.name == "catscan"
    assert feature.requires == {"editing"}
    assert feature.is_default_for_event(SimpleNamespace(type_=EventType.conference)) is False
    assert feature.is_allowed_for_event(SimpleNamespace(type_=EventType.conference)) is True
    assert feature.is_allowed_for_event(SimpleNamespace(type_=EventType.meeting)) is False


def _make_settings_form(plugin_mod, api_url="http://127.0.0.1:8002/", auto_scan=True, initialize=False, token=""):
    form = plugin_mod.SettingsForm()
    form.api_url = SimpleNamespace(data=api_url, errors=[])
    form.auto_scan = SimpleNamespace(data=auto_scan, errors=[])
    form.initialize_integration = SimpleNamespace(data=initialize, errors=[])
    form.token = SimpleNamespace(data=token, errors=[])
    return form


def test_form_validated_initializes_bot_and_pushes_tokens(plugin_modules, monkeypatch):
    plugin_mod, _, integration_mod, stubs = plugin_modules
    user_cls = stubs["indico.modules.users"].User
    user_cls.query.filter.return_value.first.return_value = None
    db_session = stubs["indico.core.db"].db.session

    get_mock = MagicMock(return_value=MagicMock(status_code=200, json=lambda: {"initialized": False}))
    post_mock = MagicMock(return_value=MagicMock(status_code=200, json=lambda: {"status": "initialized"}))
    monkeypatch.setattr(integration_mod.requests, "get", get_mock)
    monkeypatch.setattr(integration_mod.requests, "post", post_mock)

    plugin = plugin_mod.CatScanPlugin()
    plugin.settings = {}
    form = _make_settings_form(plugin_mod, initialize=True)

    result = plugin._on_form_validated(form)
    assert result is True
    assert form.api_url.data == "http://127.0.0.1:8002"
    assert form.initialize_integration.data is False
    assert len(form.token.data) == 64

    stubs["indico.modules.users.operations"].create_user.assert_called_once()
    stubs["indico.modules.users.operations"].grant_admin.assert_called_once()
    assert get_mock.call_args.args[0] == "http://127.0.0.1:8002/api/indico/setup/status"
    assert post_mock.call_args.args[0] == "http://127.0.0.1:8002/api/indico/setup"
    sent_json = post_mock.call_args.kwargs["json"]
    assert sent_json["indico_base_url"] == "https://indico.pasj.jp"
    assert sent_json["indico_api_token"] == "indp_generated_token_123"
    assert sent_json["internal_api_token"] == form.token.data
    db_session.rollback.assert_not_called()
    stubs["flask"].flash.assert_called_once()


def test_form_validated_aborts_if_catscan_already_initialized(plugin_modules, monkeypatch):
    plugin_mod, _, integration_mod, stubs = plugin_modules
    get_mock = MagicMock(return_value=MagicMock(status_code=200, json=lambda: {"initialized": True}))
    post_mock = MagicMock()
    monkeypatch.setattr(integration_mod.requests, "get", get_mock)
    monkeypatch.setattr(integration_mod.requests, "post", post_mock)

    plugin = plugin_mod.CatScanPlugin()
    plugin.settings = {}
    form = _make_settings_form(plugin_mod, initialize=True)

    result = plugin._on_form_validated(form)
    assert result is False
    assert len(form.initialize_integration.errors) == 1
    post_mock.assert_not_called()
    stubs["indico.modules.users.operations"].create_user.assert_not_called()


def test_form_validated_rolls_back_db_on_setup_conflict_or_error(plugin_modules, monkeypatch):
    plugin_mod, _, integration_mod, stubs = plugin_modules
    user_cls = stubs["indico.modules.users"].User
    user_cls.query.filter.return_value.first.return_value = SimpleNamespace(email="catscan-bot@indico.pasj.jp", is_admin=True)
    db_session = stubs["indico.core.db"].db.session

    get_mock = MagicMock(return_value=MagicMock(status_code=200, json=lambda: {"initialized": False}))
    post_mock = MagicMock(return_value=MagicMock(status_code=409, text="Already initialized"))
    monkeypatch.setattr(integration_mod.requests, "get", get_mock)
    monkeypatch.setattr(integration_mod.requests, "post", post_mock)

    plugin = plugin_mod.CatScanPlugin()
    plugin.settings = {}
    form = _make_settings_form(plugin_mod, initialize=True)

    result = plugin._on_form_validated(form)
    assert result is False
    assert len(form.initialize_integration.errors) == 1
    db_session.rollback.assert_called_once()


def test_form_validated_preserves_existing_token_when_saving_other_options(plugin_modules):
    plugin_mod, _, _, _ = plugin_modules
    plugin = plugin_mod.CatScanPlugin()
    plugin.settings = {"token": "existing-internal-token"}
    form = _make_settings_form(plugin_mod, auto_scan=False, initialize=False, token="")

    result = plugin._on_form_validated(form)
    assert result is True
    assert form.token.data == "existing-internal-token"
