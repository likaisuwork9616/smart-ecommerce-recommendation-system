"""Run unittest with empty Git settings preserved for Windows child processes."""

from contextlib import contextmanager
import os
import subprocess
import unittest
from unittest.mock import patch


@contextmanager
def preserve_git_config():
    empty_git_value = any(name.startswith('GIT_CONFIG_VALUE_') and not value for name, value in os.environ.items())
    if os.name != 'nt' or not empty_git_value:
        yield
        return

    original_run = subprocess.run

    def run(*args, **kwargs):
        command = args[0] if args else kwargs.get('args')
        if isinstance(command, (list, tuple)) and command and kwargs.get('env') is None:
            executable = kwargs.get('executable') or command[0]
            if os.path.basename(os.fsdecode(executable)).lower() in ('git', 'git.exe'):
                # Restoring os.environ on Windows can drop empty values from the
                # process environment while the Python mapping retains them.
                kwargs['env'] = os.environ.copy()
        return original_run(*args, **kwargs)

    with patch.object(subprocess, 'run', run):
        yield


if __name__ == '__main__':
    with preserve_git_config():
        unittest.main(module=None)
