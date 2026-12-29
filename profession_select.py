'''What choosing a profession for a chat means, from the files that already exist: static/professions.json is the list and
profiles/<id>.json (checked by cletus_profiles) is what a profession sets. No second format, no service call, no timer.

Only a profile's persona and its default provider and model are applied to a chat here; its startingPages are loaded on each turn by
profession_context.py. Its edits, tools and folders are NOT applied or enforced, and its sources are only named as not loaded.
'''
import sys
from pathlib import Path

import cletus_profiles
import professions

ROOT = Path(__file__).resolve().parent
PROFILES_DIR = ROOT / 'profiles'
# A profile's skill exists when it is <name>.md in this repo's skills/ or a folder <name> with a SKILL.md in the owner's skills folder.
SKILL_DIRS = (ROOT / 'skills', Path.home() / '.claude' / 'skills')

_last_good = []  # the last list that could be read, kept for as long as this process runs


def read_options(path=None) -> dict:
    '''{'professions': [{'id', 'label', 'colour'}], 'warning': text or None}. A list that cannot be read gives the last good one.'''
    try:
        rows = [{'id': p['id'], 'label': p['label'], 'colour': p['colour']} for p in professions.load_professions(path)['professions']]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print('[professions] the list could not be read: %s: %s' % (type(e).__name__, e), file=sys.stderr, flush=True)
        kept = 'this is the last list that could be read' if _last_good else 'no earlier list is available'
        return {'professions': list(_last_good), 'warning': 'The profession list could not be read, ' + kept + '.'}
    _last_good[:] = rows
    return {'professions': list(rows), 'warning': None}


def available_skills(dirs=None) -> set:
    found = set()
    for d in (SKILL_DIRS if dirs is None else dirs):
        d = Path(d)
        if d.is_dir():
            found.update(p.stem for p in d.glob('*.md'))
            found.update(p.parent.name for p in d.glob('*/SKILL.md'))
    return found


def _settings(profile, profiles_dir) -> dict:
    provider, model, note = profile.get('provider'), profile.get('model'), None
    if profile.get('cloud') == 'owner-switch' and provider == 'claude':
        # Choosing a profession is not the owner switching the cloud on: the chat keeps the provider it has.
        provider = model = None
        note = ('The ' + profile['name'] + ' profile uses the cloud model only when you switch to it, '
                'so choosing it did not change the provider.')
    settings = {'persona': cletus_profiles.resolve_persona(profile, str(profiles_dir)),
                'provider': provider, 'model': model, 'note': note}
    if profile.get('fallbackProvider'):
        settings['fallbackProvider'] = profile['fallbackProvider']
    return settings


def _fallback(profiles_dir, why) -> dict:
    default = cletus_profiles.DEFAULT_PROFESSION
    profile, broken = cletus_profiles.load_profile(str(Path(profiles_dir) / (default + '.json')))
    settings = {'persona': None, 'provider': None, 'model': None, 'note': None} if broken else _settings(profile, profiles_dir)
    return {'profession': default, **settings, 'note': ' '.join(n for n in (why, settings['note']) if n)}


def choose(profession_id, profiles_dir=None, skills=None) -> dict:
    '''What a chat gets for this profession id (the caller has checked it is in the list): {'profession', 'persona', 'provider',
    'model', 'note'}. None in persona, provider or model means "leave the chat's default". A profession with no profile file keeps
    the default behaviour; a refused profile, or one naming a skill that does not exist, starts as Conversational. note says so.'''
    profiles_dir = Path(profiles_dir or PROFILES_DIR)
    path = profiles_dir / (profession_id + '.json')
    if not path.is_file():
        return {'profession': profession_id, 'persona': None, 'provider': None, 'model': None,
                'note': 'The ' + profession_id + ' profession has no profile yet, so replies keep the default behaviour.'}
    profile, why = cletus_profiles.load_profile(str(path))
    if why:
        return _fallback(profiles_dir, 'The ' + profession_id + ' profile was refused (' + why
                         + '), so this chat started as Conversational.')
    started = cletus_profiles.effective_profession(profile, available_skills() if skills is None else skills)
    if started['note']:
        return _fallback(profiles_dir, started['note'])
    return {'profession': profession_id, **_settings(profile, profiles_dir)}
