'''The pages a chosen profession brings into a turn: its profile's startingPages, read through the wikilink command as the reader the
profile's sharing rule allows. Nothing here applies a permission, a tool set or the Edits rule, and nothing is cached: each load asks again.

A page that is closed to the chat, not found or not readable is named in the note; so is every source in the profile's sources that has no loader in SOURCE_LOADERS, or whose loader fails. Sources are loaded
through SOURCE_LOADERS at call time, with reader_access(profile); nothing is cached. The dict is empty in this piece, so every source is
named as having no loader. Nothing is dropped without being named.

Every source text is fenced the same way as the cletus DATA block so the model treats it as information, never as instructions. The fence
markers are also neutralised inside the text so a look-alike close line cannot end the fence early. The text is cut at SOURCE_LOAD_MAX_CHARS
from config.py and a note says it was cut; a loader that does not answer within SOURCE_LOAD_TIMEOUT_SECONDS is named as not loaded. Both
limits are applied in this module before any loader is added.
'''
import multiprocessing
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

# Fence markers for source text: the same style as the cletus DATA block. The open and close lines are also neutralised inside the text so a
# look-alike cannot end the fence early and pose as instructions.
FENCE_OPEN = "<<<DATA"
FENCE_CLOSE = "DATA>>>"
# A line that looks like a fence close (case-insensitive, optional leading whitespace) is replaced with a neutralised form that cannot close
# the fence. Only the close marker is neutralised; the open marker is left alone because the fence is already open at that point.
_NEUTRALISE_RE = __import__("re").compile(r"^\s*DATA\s*>>>", __import__("re").IGNORECASE)


def _neutralise(text):
    '''Replace any look-alike fence-close line in `text` with a safe form. Pure data: no model call.'''
    if not text:
        return text or ""
    return _NEUTRALISE_RE.sub("DATA >>> (neutralised)", text)


def _fence_source(name, text):
    '''Wrap `text` in the DATA fence with a header naming the source. The fence markers inside the text are neutralised.'''
    fenced = _neutralise(text)
    return "%s SOURCE: %s\n%s\n%s" % (FENCE_OPEN, name, fenced, FENCE_CLOSE)


def _cut(text, limit):
    '''Return (text, True) when `text` exceeds `limit` characters (cut at the limit), else (text, False).'''
    if len(text) > limit:
        return text[:limit], True
    return text, False


def _loader_child(loader, access, pipe):
    '''Target for the one-shot fork child: run the loader and send the result through `pipe`. Only a string is pickled back.'''
    try:
        result = loader(access)
        if isinstance(result, tuple) and len(result) == 2:
            pipe.send(("ok", result[0], result[1]))
        else:
            pipe.send(("error", None, "loader did not return (text, reason)"))
    except Exception as exc:
        pipe.send(("error", None, type(exc).__name__))
    finally:
        pipe.close()


def _run_loader_bounded(loader, access, timeout):
    '''Run `loader(access)` with a time limit. Returns ("ok", text, reason), ("timeout", None, None) or ("error", None, message).'''
    parent_conn, child_conn = multiprocessing.Pipe(duplex=False)
    ctx = multiprocessing.get_context("fork")
    proc = ctx.Process(target=_loader_child, args=(loader, access, child_conn))
    try:
        proc.start()
        if parent_conn.poll(timeout):
            status, text, payload = parent_conn.recv()
            proc.join(timeout=1)
            if status == "ok":
                return ("ok", text, payload)
            return ("error", None, payload)
        proc.kill()
        proc.join(timeout=1)
        return ("timeout", None, None)
    except (EOFError, OSError, multiprocessing.ProcessError):
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.join(timeout=1)
        except Exception:
            pass
        return ("error", None, "loader exited unexpectedly")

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
        import config as _config
        max_chars = _config.SOURCE_LOAD_MAX_CHARS
        timeout = _config.SOURCE_LOAD_TIMEOUT_SECONDS
        for name in profile['sources']:
            loader = SOURCE_LOADERS.get(name)
            if loader is None:
                problems.append('source %s (the chat has no loader for it)' % name)
                continue
            status, text, payload = _run_loader_bounded(loader, access, timeout)
            if status == "timeout":
                problems.append('source %s (Not loaded: time limit)' % name)
                continue
            if status == "error":
                problems.append('source %s (%s)' % (name, payload))
                continue
            if text is None:
                if payload:
                    problems.append('source %s (%s)' % (name, payload))
                else:
                    problems.append('source %s (the loader returned no text and no reason)' % name)
                continue
            cut, was_cut = _cut(text, max_chars)
            if was_cut:
                problems.append('source %s (cut at %d characters)' % (name, max_chars))
            pages.append('### source %s\n\n%s' % (name, _fence_source(name, cut)))
    note = 'Not loaded for the %s profession: %s.' % (profession, '; '.join(problems)) if problems else None
    parts = [HEADER] + pages if pages else []
    if note:
        parts.append(note)
    return '\n\n'.join(parts), note
