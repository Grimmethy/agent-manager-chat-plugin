'''Every Discord send in cletus_reply.py goes through outgoing_filter.guard_and_send(_async): no direct .send( call exists.

Reads the source with ast only: no Discord, no model, no network.
'''
import ast
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'cletus_reply.py')
GUARDS = ('guard_and_send', 'guard_and_send_async')


def _tree():
    with open(SOURCE, encoding='utf-8') as f:
        return ast.parse(f.read(), filename=SOURCE)


def _call_name(call):
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ''


def _inside_guard_args(node, parents):
    '''True when `node` sits in the arguments of a guard_and_send(_async) call, directly or inside one (e.g. functools.partial).'''
    child = node
    parent = parents.get(id(child))
    while parent is not None:
        if isinstance(parent, ast.Call) and _call_name(parent) in GUARDS and child is not parent.func:
            return True
        child = parent
        parent = parents.get(id(child))
    return False


class SendRoutingTests(unittest.TestCase):
    def test_no_direct_send_call_in_cletus_reply(self):
        calls = [n.lineno for n in ast.walk(_tree())
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'send']
        self.assertEqual(calls, [], 'direct .send( calls outside the outgoing guard at lines %s' % calls)

    def test_every_send_reference_is_inside_the_guard(self):
        tree = _tree()
        parents = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[id(child)] = parent
        refs = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == 'send']
        self.assertTrue(refs, 'expected cletus_reply.py to hand channel.send to the guard')
        outside = [n.lineno for n in refs if not _inside_guard_args(n, parents)]
        self.assertEqual(outside, [], '.send referenced outside guard_and_send(_async) at lines %s' % outside)


if __name__ == '__main__':
    unittest.main()
