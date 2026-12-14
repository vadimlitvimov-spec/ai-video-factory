"""Publishing platforms (official APIs only — owner 11.10 wanted an anti-detect browser, we agreed on the APIs).

get('instagram') / get('youtube') return the module with FORMATS, publish() and check_access(); NET_FAKE_PLATFORMS=1
(the dry run, tests) gives the fake one that answers without the network.
"""
import importlib
import os

NAMES = ('instagram', 'youtube')


def get(name):
    if name not in NAMES:
        raise ValueError(f'unknown platform {name}')
    if os.environ.get('NET_FAKE_PLATFORMS') == '1':
        from network.platforms import fake
        return fake.Platform(name)
    return importlib.import_module(f'network.platforms.{name}')
