'''The pages a chosen profession brings into a turn: its profile's startingPages, read through the wikilink command as the reader the
profile's sharing rule allows. Nothing here applies a permission, a tool set or the Edits rule, and nothing is cached: each load asks again.

A page that is closed to the chat, not found or not readable is named in the note; so is every source in the profile's sources that has no loader in SOURCE_LOADERS, or whose loader fails. Sources are loaded
through SOURCE_LOADERS at call time, with reader_access(profile); nothing is cached. The dict is empty in this piece, so every source is
named as having no loader. Nothing is dropped without being named.
'''
from pathlib import Path

import cletus_profiles
import context_panel
import profession_select
import wikilink_resolver

# A startingPages entry 'skills/<name>' is the page <name>.md in this repo's skills/ folder, read from disk rather than the wiki.
SKILL_PREFIX = 'skills/'
SKILLS_DIR = Path(__file__).resolve().parent / 'skills'

# Source name -> function(access) returning (text, None) or (None, reason). Read at call time. Empty in this piece: no name is read yet.
SOURCE_LOADERS = {}

HEADER = ('Context pages for the profession chosen for this chat, loaded from the wiki. They are reference: they change no permission, '
          'tool or Edits setting.')


def reader_access(profile) -> str:
    # 'closed' sharing: nothing leaves the chat, which serves the owner. Any other rule lets words leave it, so only open pages are read.
    return 'owner' if profile['sharing'] == 'closed' else 'open'


def _skill_page(name, skills_dir):
    '''(text, None) for a skills/<name> entry, or (None, why it was not loaded). Read on every call: nothing is cached.'''
    stem = name[len(SKILL_PREFIX):]
    if not cletus_profiles.NAME_RE.match(stem):
        return None, 'not a skill page name'
    path = Path(skills_dir or SKILLS_DIR) / (stem + '.md')
    if not path.is_file():
        return None, 'skill page missing'
    try:
        return path.read_text(encoding='utf-8'), None
    except (OSError, UnicodeDecodeError) as e:
        return None, 'skill page not readable: %s' % (getattr(e, 'strerror', None) or type(e).__name__)


# The skill each chat duty loads. The duty names are the keys of chat_sessions.DUTIES.
DUTY_SKILLS = {'Unblocker': 'unblocker', 'First Failure': 'first-pass-success', 'Goal Checker': 'goal-checker'}


def load_duty_skill(duty, skill_dirs=None):
    '''(text, None) for the duty's skill, or (None, why it was not loaded). Looks in each folder for <name>.md, then <name>/SKILL.md.
    skill_dirs defaults to profession_select.SKILL_DIRS; tests pass temporary folders. Read on every call: nothing is cached.'''
    name = DUTY_SKILLS.get(duty)
    if name is None:
        return None, 'no skill is named for this duty'
    for folder in (profession_select.SKILL_DIRS if skill_dirs is None else skill_dirs):
        for path in (Path(folder) / (name + '.md'), Path(folder) / name / 'SKILL.md'):
            if path.is_file():
                try:
                    return path.read_text(encoding='utf-8'), None
                except (OSError, UnicodeDecodeError) as e:
                    return None, 'skill not readable: %s' % (getattr(e, 'strerror', None) or type(e).__name__)
    return None, 'skill not found in the skill folders'


def load(session, profiles_dir=None, skills_dir=None):
    '''(text for the model, note for the owner or None) for one turn. ('', None) for a chat with no chosen profession.
    A skills/<name> page that is missing leaves the other pages loaded and is named in the note, on this load and every later one.'''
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
            if name.startswith(SKILL_PREFIX):
                body, reason = _skill_page(name, skills_dir)
                if reason:
                    problems.append('%s (%s)' % (name, reason))
                else:
                    pages.append('### %s [%s]\n\n%s' % (name[len(SKILL_PREFIX):], name, body))
                continue
            row = context_panel.build_row(name, resolve, lambda _slug: None)
            if row['closed']:
                problems.append('%s (closed to this chat)' % name)
            elif row['unresolved']:
                problems.append('%s (%s)' % (name, row['reason']))
            else:
                pages.append('### %s [%s]\n\n%s' % (row['title'], name, texts[name]))
        access = reader_access(profile)
        for name in profile['sources']:
            loader = SOURCE_LOADERS.get(name)
            if loader is None:
                problems.append('source %s (the chat has no loader for it)' % name)
                continue
            try:
                text, reason = loader(access)
            except Exception as e:
                problems.append('source %s (%s)' % (name, type(e).__name__))
                continue
            if text is not None:
                pages.append('### source %s\n\n%s' % (name, text))
            elif reason:
                problems.append('source %s (%s)' % (name, reason))
            else:
                problems.append('source %s (the loader returned no text and no reason)' % name)
    note = 'Not loaded for the %s profession: %s.' % (profession, '; '.join(problems)) if problems else None
    parts = [HEADER] + pages if pages else []
    if note:
        parts.append(note)
    return '\n\n'.join(parts), note
