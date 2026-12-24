import logging
from threading import Event, Thread, current_thread

from .configloader import FILE_LOCK


_log = logging.getLogger('mapres')


class ConfigWatcher:
    '''Reloads a config when its file changes. Created by config.watch().'''
    def __init__(self, config, on_change=None, on_error=None, interval=1.0):
        if interval <= 0:
            raise ValueError('interval must be positive')
        self._config = config
        self._on_change = on_change
        self._on_error = on_error
        self._interval = interval
        self._stopped = Event()
        self._thread = Thread(target=self._run, name='mapres-config-watcher', daemon=True)
        self._thread.start()

    def stop(self):
        '''Stop watching, and wait until a running reload is finished.'''
        self._stopped.set()
        if self._thread is not current_thread():
            self._thread.join()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.stop()

    def _read(self):
        try:
            with FILE_LOCK, open(self._config._config_editor.runtime_path, 'rb') as file:
                return file.read()
        except OSError:
            return None  # editors may delete the file for a moment

    def _run(self):
        handled = None  # content that was already found to be invalid
        while not self._stopped.wait(self._interval):
            content = self._read()
            if content in (None, handled, self._config._config_editor.content):
                continue
            # wait until the file is written completely, or save() is finished
            if self._stopped.wait(min(self._interval, 0.1)):
                return
            if self._read() != content or content == self._config._config_editor.content:
                continue
            handled = content
            try:
                self._config.reload()
            except Exception as exc:
                self._report(exc)
            else:
                handled = None
                self._call(self._on_change, self._config)

    def _report(self, error):
        if self._on_error is None:
            _log.warning('The config was not reloaded: %s', error)
        else:
            self._call(self._on_error, error)

    def _call(self, function, argument):
        if function is None:
            return
        try:
            function(argument)
        except Exception:
            _log.exception('A callback of config.watch() failed')
