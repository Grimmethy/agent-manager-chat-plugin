'''Cletus profile core: one JSON file per profile in profiles/, checked before a session uses it.

A profile file holds name, persona, tools, sources, sharing, allowedUrls and approval:
  persona      a .txt file name in profiles/, or {'ref': 'cletus_prompt'} to use the prompt in cletus_prompt.py by name
  tools        names from KNOWN_TOOLS (the six GitHub chat tools)
  sources      names from KNOWN_SOURCES
  sharing      the outgoing filter rule-set name, from KNOWN_SHARING ('closed' = nothing leaves the chat)
  allowedUrls  exact https URL prefixes
  approval     {'start': ..., 'send': ...} from KNOWN_APPROVAL_START / KNOWN_APPROVAL_SEND

Loading happens only when a session asks for a profile: no watcher, timer or poll. Nothing here changes the Property Forager
filters or the gateway; routes/cletus.py does not use this module yet (C9 makes that switch).
'''
import json
import os
import re
from urllib.parse import urlparse

# Mirrors GITHUB_CHAT_TOOLS in agent-manager src/local-tool-client.js (line 265). That registry lives in the core repo,
# so keep this list in sync by hand.
KNOWN_TOOLS = frozenset([
    'github_search_repos',
    'github_repo_overview',
    'github_list_contents',
    'github_read_file',
    'github_search_code',
    'github_recent_commits',
])
# 'real-estate' is the one group name for what the Property Forager Cletus reads today: the lessons and property fields that
# cletus_prompt.py data_block() places inside the data fence. The rest are the builder's open-source sources (C1, C4, C8).
KNOWN_SOURCES = frozenset([
    'open-source-repos', 'scouted-leads', 'prior-art', 'project-descriptions', 'brain-dump', 'real-estate',
])
# 'public-only' is C1 with C2 rewrite-on-block. 'property-forager' names the existing Property Forager filter; the loader does not change it.
KNOWN_SHARING = frozenset(['public-only', 'property-forager', 'closed'])
# C5: the owner starts each builder conversation. 'client-session' is the Property Forager start that exists today.
KNOWN_APPROVAL_START = frozenset(['owner-starts', 'client-session'])
# C6: the opening brief is owner-approved until 95% go through unchanged. 'auto' is the Property Forager send that exists today.
KNOWN_APPROVAL_SEND = frozenset(['brief-approved-until-95', 'auto'])
KNOWN_PERSONA_REFS = frozenset(['cletus_prompt'])
# Profiles that can never be given tools, sources, outside links or an open sharing rule, whatever their file says: prompt text must
# not be able to file, edit or post for them. The id is the profession id in static/professions.json. Discord default wiring for
# 'conversational' waits for C9; this module only guarantees what the profile can hold.
RESTRICTED_PROFILES = {
    'conversational': {'tools': [], 'sources': [], 'allowedUrls': [], 'sharing': 'closed'},
}

REQUIRED_KEYS = ('name', 'persona', 'tools', 'sources', 'sharing', 'allowedUrls', 'approval')
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9-]*$')


class ProfileError(Exception):
    '''A profile is unknown or was refused when loaded.'''


def _check_names(value, label, known=None):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return label + ' must be a list of names'
    if len(set(value)) != len(value):
        return label + ' lists a name twice'
    if known is not None:
        for v in value:
            if v not in known:
                return label + ' has an unknown name: ' + v
    return None


def _validate_persona(persona, profiles_dir):
    if isinstance(persona, dict):
        if set(persona) != {'ref'} or not isinstance(persona['ref'], str) or persona['ref'] not in KNOWN_PERSONA_REFS:
            return 'persona reference must be {ref: one of ' + ', '.join(sorted(KNOWN_PERSONA_REFS)) + '}'
        return None
    if not isinstance(persona, str) or not persona.endswith('.txt'):
        return 'persona must be a .txt file name in profiles/ or a reference'
    if os.path.isabs(persona) or os.path.basename(persona) != persona:
        return 'persona file must be a plain file name inside profiles/'
    path = os.path.join(profiles_dir, persona)
    if not os.path.isfile(path):
        return 'persona file not found: ' + persona
    root = os.path.realpath(profiles_dir) + os.sep
    if not os.path.realpath(path).startswith(root):
        return 'persona file resolves outside profiles/'
    return None


def validate_profile(data, stem, profiles_dir):
    '''Check a loaded profile. Returns (profile, None) or (None, why it is refused).'''
    if not isinstance(data, dict):
        return None, 'profile must be a JSON object'
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        return None, 'missing key(s): ' + ', '.join(missing)
    extra = [k for k in data if k not in REQUIRED_KEYS]
    if extra:
        return None, 'unknown key(s): ' + ', '.join(str(k) for k in extra)
    name = data['name']
    if not isinstance(name, str) or not NAME_RE.match(name):
        return None, 'name must be lowercase letters, digits and dashes'
    if name != stem:
        return None, 'name ' + repr(name) + ' does not match the file name ' + repr(stem)
    why = _validate_persona(data['persona'], profiles_dir)
    if why:
        return None, why
    why = _check_names(data['tools'], 'tools', KNOWN_TOOLS) or _check_names(data['sources'], 'sources', KNOWN_SOURCES)
    if why:
        return None, why
    if not isinstance(data['sharing'], str) or data['sharing'] not in KNOWN_SHARING:
        return None, 'sharing must be one of ' + ', '.join(sorted(KNOWN_SHARING))
    why = _check_names(data['allowedUrls'], 'allowedUrls')
    if why:
        return None, why
    for url in data['allowedUrls']:
        if not url.startswith('https://') or any(c.isspace() for c in url) or not urlparse(url).netloc:
            return None, 'allowedUrls entry must be an https URL with a host and no spaces: ' + repr(url)
    approval = data['approval']
    if not isinstance(approval, dict) or set(approval) != {'start', 'send'}:
        return None, 'approval must have exactly start and send'
    start, send = approval['start'], approval['send']
    if not isinstance(start, str) or start not in KNOWN_APPROVAL_START:
        return None, 'approval start must be one of ' + ', '.join(sorted(KNOWN_APPROVAL_START))
    if not isinstance(send, str) or send not in KNOWN_APPROVAL_SEND:
        return None, 'approval send must be one of ' + ', '.join(sorted(KNOWN_APPROVAL_SEND))
    for key, required in RESTRICTED_PROFILES.get(name, {}).items():
        if data[key] != required:
            return None, 'profile ' + name + ' must have ' + key + ' = ' + json.dumps(required)
    return dict(data), None


def load_profile(path):
    '''Read and check one profile file. Returns (profile, None) or (None, why it is refused).'''
    stem = os.path.splitext(os.path.basename(path))[0]
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except ValueError as e:
        return None, 'invalid JSON: ' + str(e)
    except OSError as e:
        return None, 'cannot read the file: ' + (e.strerror or type(e).__name__)
    return validate_profile(data, stem, os.path.dirname(os.path.abspath(path)))


def load_profiles(profiles_dir):
    '''Load every profiles/*.json file. Returns ({name: profile}, [(file name, why it is refused)]).'''
    profiles, refused = {}, []
    if not os.path.isdir(profiles_dir):
        return profiles, [(profiles_dir, 'folder not found')]
    for fn in sorted(os.listdir(profiles_dir)):
        if not fn.endswith('.json'):
            continue
        profile, why = load_profile(os.path.join(profiles_dir, fn))
        if why:
            refused.append((fn, why))
        else:
            profiles[profile['name']] = profile
    return profiles, refused


def resolve_persona(profile, profiles_dir):
    '''The persona text: a reference resolves to the prompt in cletus_prompt.py, a file to its text inside profiles/.'''
    persona = profile['persona']
    if isinstance(persona, dict):
        import cletus_prompt  # imported only for a reference, so loading profiles needs no prompt
        return cletus_prompt.system_message()['content']
    with open(os.path.join(profiles_dir, persona), encoding='utf-8') as f:
        return f.read()


def offered_tools(profile):
    '''The tools a session with this profile is offered, in profile order.'''
    return [t for t in profile['tools'] if t in KNOWN_TOOLS]


def session_offer(profile_name, profiles_dir):
    '''What a session started with this profile is offered. Raises ProfileError for an unknown or refused profile.'''
    if not isinstance(profile_name, str) or not NAME_RE.match(profile_name):
        raise ProfileError('no profile named ' + repr(profile_name))
    path = os.path.join(profiles_dir, profile_name + '.json')
    if not os.path.isfile(path):
        raise ProfileError('no profile named ' + repr(profile_name))
    profile, why = load_profile(path)
    if why:
        raise ProfileError('profile ' + repr(profile_name) + ' refused: ' + why)
    return {
        'tools': offered_tools(profile),
        'sources': list(profile['sources']),
        'sharing': profile['sharing'],
        'allowedUrls': list(profile['allowedUrls']),
        'approval': dict(profile['approval']),
    }
