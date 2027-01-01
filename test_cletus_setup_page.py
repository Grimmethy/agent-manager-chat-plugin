import os
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401
import cletus_handoff_claim as claim
import cletus_setup_page as page


def fake(value):
    return lambda: value


def raising():
    raise OSError('no driver')


class BuildPageTests(unittest.TestCase):
    def test_full_page_has_each_value_on_its_own_line(self):
        text = page.build_page(model=fake('qwen2.5:14b'),
                               gpu=fake('NVIDIA GeForce RTX 4090, 24564 MiB'),
                               cpu=fake('AMD Ryzen 9 7950X'),
                               ram=fake('62.8 GB'))
        lines = text.splitlines()
        self.assertIn('Model: qwen2.5:14b', lines)
        self.assertIn('Graphics card: NVIDIA GeForce RTX 4090, 24564 MiB', lines)
        self.assertIn('Processor: AMD Ryzen 9 7950X', lines)
        self.assertIn('Memory: 62.8 GB', lines)

    def test_missing_graphics_line_is_left_out(self):
        for gpu in (fake(None), raising):
            text = page.build_page(model=fake('qwen2.5:14b'), gpu=gpu,
                                   cpu=fake('AMD Ryzen 9 7950X'), ram=fake('62.8 GB'))
            self.assertNotIn('Graphics card', text)
            self.assertIn('Model: qwen2.5:14b', text)
            self.assertIn('Processor: AMD Ryzen 9 7950X', text)
            self.assertIn('Memory: 62.8 GB', text)

    def test_host_address_path_and_user_never_reach_the_page(self):
        with mock.patch('socket.gethostname', return_value='fakehostbox'), \
                mock.patch('getpass.getuser', return_value='fakeuserx'):
            text = page.build_page(model=fake('qwen2.5:14b'),
                                   gpu=fake('GPU fakehostbox 10.1.2.3 /home/fakeuserx/x'),
                                   cpu=fake('cpu fe80::1:2:3 fakeuserx'),
                                   ram=fake('16 GB at 192.168.0.5'))
        for secret in ('fakehostbox', 'fakeuserx', '10.1.2.3', '192.168.0.5', '/home/', 'fe80::1:2:3'):
            self.assertNotIn(secret, text)
        self.assertIn('Model: qwen2.5:14b', text.splitlines())

    def test_model_line_shows_local_model_from_env(self):
        with mock.patch.dict(os.environ, {'LOCAL_MODEL': 'qwen2.5:14b'}):
            text = page.build_page(gpu=fake(None), cpu=fake(None), ram=fake(None))
        self.assertIn('Model: qwen2.5:14b', text.splitlines())

    def test_unset_local_model_leaves_model_line_out(self):
        with mock.patch.dict(os.environ):
            os.environ.pop('LOCAL_MODEL', None)
            text = page.build_page(gpu=fake(None), cpu=fake(None), ram=fake(None))
        self.assertNotIn('Model:', text)

    def test_setup_note_for_model_question_and_not_for_unrelated(self):
        readers = {'model': fake('qwen2.5:14b'), 'gpu': fake(None), 'cpu': fake(None), 'ram': fake(None)}
        note = claim.setup_note('what model do you run on?', readers=readers)
        self.assertIn('Model: qwen2.5:14b', note.splitlines())
        self.assertEqual(claim.setup_note('how is the weather today', readers=readers), '')


if __name__ == '__main__':
    unittest.main()
