'''Cletus's page of the model and machine he runs on, read at call time from the live settings and this machine.

The model comes from ollama_client.MODEL() (LOCAL_MODEL). The graphics card, processor and memory come from the running
machine. Nothing is written by hand. A value that cannot be read, or that carries a host name, address, path or user name,
is left out. The page is built only when asked, and this module never calls the model.
'''
import getpass
import re
import socket
import subprocess

from ollama_client import MODEL

HEADING = 'WHAT I RUN ON (read from the live settings and this machine):'
_IPV4 = re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}\b')
_IPV6 = re.compile(r'\b(?:[0-9a-f]{1,4}:){2,}[0-9a-f]{0,4}\b', re.I)
_SEPARATORS = ('/', chr(92))


def _gpu():
    out = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'],
                         capture_output=True, text=True, timeout=5, check=True).stdout
    return out.strip().splitlines()[0] if out.strip() else None


def _cpu():
    with open('/proc/cpuinfo', encoding='utf-8') as f:
        for line in f:
            if line.startswith('model name'):
                return line.split(':', 1)[1].strip()
    return None


def _ram():
    with open('/proc/meminfo', encoding='utf-8') as f:
        for line in f:
            if line.startswith('MemTotal:'):
                return f'{int(line.split()[1]) / 1048576:.1f} GB'
    return None


def _private_words():
    words = []
    try:
        words.append(socket.gethostname())
    except OSError:
        pass
    try:
        words.append(getpass.getuser())
    except Exception:
        pass
    return [w for w in words if w and len(w) >= 3]


def _clean(value):
    '''The value with whitespace folded, or None when it carries a path, an address, or a host or user name.'''
    if not isinstance(value, str):
        return None
    value = ' '.join(value.split())
    if not value or any(sep in value for sep in _SEPARATORS):
        return None
    if _IPV4.search(value) or _IPV6.search(value):
        return None
    lowered = value.lower()
    for word in _private_words():
        if word.lower() in lowered:
            return None
    return value


def _read(reader):
    '''Run one reader; a reader that raises, returns nothing, or returns a scrubbed value gives None.'''
    try:
        return _clean(reader())
    except Exception:
        return None


def build_page(model=None, gpu=None, cpu=None, ram=None):
    '''The short plain page. Each argument is a zero-argument reader; None means the default reader for that field.'''
    readers = (
        ('Model', model or MODEL),
        ('Graphics card', gpu or _gpu),
        ('Processor', cpu or _cpu),
        ('Memory', ram or _ram),
    )
    lines = [HEADING]
    for label, reader in readers:
        value = _read(reader)
        if value:
            lines.append(f'{label}: {value}')
    return '\n'.join(lines)
