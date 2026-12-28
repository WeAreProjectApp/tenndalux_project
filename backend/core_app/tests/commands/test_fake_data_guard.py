"""The fake-data commands run only where the box says it is disposable (commands/_guards.py)."""
from io import StringIO

import pytest
from core_app.management.commands import create_fake_data
from decouple import Config, RepositoryEmpty, config
from django.core.management import call_command, get_commands
from django.core.management.base import CommandError

# Every command of the app, read from Django, so that one added without the guard fails
# here. One that never writes fake data goes in the set, with its reason.
WITHOUT_FAKE_DATA = frozenset({
    'check_client_delivery',  # only reads: it reports whether the site is ready for its client
})
FAKE_DATA_COMMANDS = sorted(
    name for name, app in get_commands().items()
    if app == 'core_app' and name not in WITHOUT_FAKE_DATA
)


@pytest.fixture
def box_says(monkeypatch):
    """Set what the box says about itself; ``None`` is a box that says nothing, whatever a local .env says."""
    monkeypatch.setattr(config, 'config', Config(RepositoryEmpty()))

    def say(environment):
        if environment is None:
            monkeypatch.delenv('DJANGO_ENV', raising=False)
        else:
            monkeypatch.setenv('DJANGO_ENV', environment)

    return say


def test_command_list_sees_the_whole_folder():
    """Fails if the list goes blind, which would leave the refusals below without cases."""
    some = {'create_fake_data', 'create_fake_site_settings', 'create_fake_users', 'delete_fake_data'}

    assert some <= set(FAKE_DATA_COMMANDS)


@pytest.mark.parametrize('environment', [
    'production',
    'staging',
    pytest.param('produccion', id='unknown'),
    pytest.param('', id='empty'),
    pytest.param(None, id='undeclared'),
])
@pytest.mark.parametrize('name', FAKE_DATA_COMMANDS)
def test_command_refuses_unless_the_box_is_disposable(box_says, name, environment):
    """Fails if a command gets as far as the database of a published site.

    Without the django_db mark on purpose: a command that does not refuse dies there.
    """
    box_says(environment)

    with pytest.raises(CommandError, match='refuses to run'):
        call_command(name)


@pytest.mark.parametrize(('environment', 'said'), [
    ('production', "DJANGO_ENV is 'production', not development"),
    (None, 'DJANGO_ENV is not declared'),
])
def test_refusal_says_why_and_which_database_was_next(box_says, settings, environment, said):
    """Fails if whoever ran it cannot tell what stopped it or what was about to be written."""
    box_says(environment)

    with pytest.raises(CommandError) as refusal:
        call_command('create_fake_users')

    message = str(refusal.value)
    assert message.startswith(f'create_fake_users refuses to run: {said}')
    assert repr(str(settings.DATABASES['default']['NAME'])) in message


@pytest.mark.parametrize(('environment', 'options'), [
    ('development', {}),
    ('test', {}),
    ('production', {'allow_production': True}),
    (None, {'allow_production': True}),
])
def test_command_goes_ahead_when_disposable_or_told_to(box_says, environment, options):
    """Fails if the guard also stops a developer, or a refresh made on purpose.

    Without --confirm the teardown stops at its own question, which comes after the guard.
    """
    box_says(environment)
    out = StringIO()

    call_command('delete_fake_data', stdout=out, **options)

    assert 'Run with --confirm to proceed' in out.getvalue()


def test_permission_reaches_every_step_of_the_orchestrator(box_says, monkeypatch):
    """Fails if a step does not get the permission: each one refuses on its own, and the orchestrator goes on."""
    box_says('production')
    permission = {}
    monkeypatch.setattr(
        create_fake_data, 'call_command',
        lambda name, **options: permission.update({name: options.get('allow_production')}),
    )

    call_command('create_fake_data', allow_production=True, stdout=StringIO())

    steps = set(FAKE_DATA_COMMANDS) - {'create_fake_data', 'delete_fake_data'}
    assert permission == dict.fromkeys(steps, True)
