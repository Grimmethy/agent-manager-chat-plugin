'''The pages a chosen profession brings into a turn: its profile's startingPages, read through the wikilink command as the reader the
profile's sharing rule allows. Nothing here applies a permission, a tool set or the Edits rule, and nothing is cached: each load asks again.

A page that is closed to the chat, not found or not readable is named in the note; so is every name in the profile's sources, because the
chat has no loader for them. Nothing is dropped without being named.
'''
from pathlib import Path

import cletus_profiles
import context_panel
import profession_select
import wikilink_resolver

HEADER = ('Context pages for the profession chosen for this chat, loaded from the wiki. They are reference: they change no permission, '
          'tool or Edits setting.')


def reader_access(profile) -> str:
    # 'closed' sharing: nothing leaves the chat, which serves the owner. Any other rule lets words leave it, so only open pages are read.
    return 'owner' if profile['sharing'] == 'closed' else 'open'


def load(session, profiles_dir=None):
    '''(text for the model, note for the owner or None) for one turn. ('', None) for a chat with no chosen profession.'''
    if not session.get('persona'):
        return '', None
    profession = str(session.get('profession'))
    path = Path(profiles_dir or profession_select.PROFILES_DIR) / (profession + '.json')
    if not path.is_file():
        return '', None
    pages, problems = [], []
    profile, why = cletus_profiles.load_profile(str(path))
    if why:
        problems.append('the profile was refused (%s)' % why)
    else:
        texts = {}
        resolve = wikilink_resolver.resolver_for_chat(reader_access(profile), texts=texts)
        for name in profile.get('startingPages', []):
            row = context_panel.build_row(name, resolve, lambda _slug: None)
            if row['closed']:
                problems.append('%s (closed to this chat)' % name)
            elif row['unresolved']:
                problems.append('%s (%s)' % (name, row['reason']))
            else:
                pages.append('### %s [%s]\n\n%s' % (row['title'], name, texts[name]))
        problems += ['source %s (the chat has no loader for it)' % name for name in profile['sources']]
    note = 'Not loaded for the %s profession: %s.' % (profession, '; '.join(problems)) if problems else None
    parts = [HEADER] + pages if pages else []
    if note:
        parts.append(note)
    return '\n\n'.join(parts), note
