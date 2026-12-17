'''Test helper: lets a test that drives a real Cletus send path run without the host's denylist file.

outgoing_filter.guard_and_send fails closed when the denylist, its private_topic_keywords list or its private_line is missing, and the
fingerprint index is a host file too. A test that is about something else (a reply, a ping, the community profile) calls
hermetic_guard(self) from its setUp, or hermetic_guard_module() from its setUpModule: the filter then reads a temporary denylist with
empty lists and a private_line, an empty fingerprint list, and a log path in the temp folder. The production filter is untouched:
tests/test_outgoing_private_topics.py tests the closed paths with their own files.
'''
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import outgoing_filter

PRIVATE_LINE = 'That is not something I can talk about here.'


def _start(folder):
    d = Path(folder)
    (d / 'denylist.json').write_text(json.dumps({'names': [], 'client_keywords': [], 'private_topic_keywords': [],
                                                 'private_line': PRIVATE_LINE}), encoding='utf-8')
    (d / 'fingerprints.json').write_text(json.dumps({'window': 8, 'hashes': []}), encoding='utf-8')
    patches = [mock.patch.object(outgoing_filter, 'DENYLIST_PATH', str(d / 'denylist.json')),
               mock.patch.object(outgoing_filter, 'FINGERPRINT_INDEX', str(d / 'fingerprints.json')),
               mock.patch.object(outgoing_filter, 'ATTRIBUTION_INDEX', str(d / 'none.json')),
               mock.patch.object(outgoing_filter, 'LOG_PATH', str(d / 'log.jsonl'))]
    outgoing_filter._cache.clear()
    for patch in patches:
        patch.start()

    def stop():
        for patch in reversed(patches):
            patch.stop()
        outgoing_filter._cache.clear()
    return stop


def hermetic_guard(testcase):
    '''For a setUp: the filter reads temporary settings until the test ends.'''
    folder = tempfile.TemporaryDirectory()
    testcase.addCleanup(folder.cleanup)
    testcase.addCleanup(_start(folder.name))


def hermetic_guard_module():
    '''For a setUpModule: the filter reads temporary settings until the module's tests end.'''
    folder = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(folder.cleanup)
    unittest.addModuleCleanup(_start(folder.name))
