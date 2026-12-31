'''Cletus profile core: one JSON file per profile in profiles/, checked before a session uses it.

A profile file holds name, persona, tools, sources, sharing, allowedUrls and approval:
  persona      a .txt file name in profiles/, or {'ref': 'cletus_prompt'} to use the prompt in cletus_prompt.py by name
  tools        names from KNOWN_TOOLS (the six GitHub chat tools)
  sources      names from KNOWN_SOURCES
  sharing      the outgoing filter rule-set name, from KNOWN_SHARING ('closed' = nothing leaves the chat)
  allowedUrls  exact https URL prefixes
  approval     {'start': ..., 'send': ...} from KNOWN_APPROVAL_START / KNOWN_APPROVAL_SEND

Loading happens only when a session asks for a profile: no watcher, timer or poll. Nothing here changes the Property Forager
filters or the gateway. routes/cletus.py uses this module for its profile resolver and folder guard only; its ask route does not
use it yet (C9 makes that switch).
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
    'security': {'tools': [], 'sharing': 'closed'},
    'community-manager': {'tools': [], 'sharing': 'public-only'},
    'marketing': {'tools': [], 'sharing': 'public-only'},
    'customer-service': {'tools': [], 'sharing': 'closed', 'edits': 'off'},
    'shopkeeper': {'tools': [], 'sharing': 'closed', 'edits': 'off'},
    'accountant': {'tools': [], 'sharing': 'closed', 'edits': 'off'},
}

# The profession a chat starts as when none is chosen (and the one a profile that cannot be used falls back to). Choosing it for a chat
# or for Discord is wiring, which is not here: this only names it.
DEFAULT_PROFESSION = 'conversational'

REQUIRED_KEYS = ('name', 'persona', 'tools', 'sources', 'sharing', 'allowedUrls', 'approval')

# Profession fields (profession-per-chat): optional, so the profiles that have none (builder, property-forager, conversational) are unchanged.
#   skill               the skill the profession activates, by name, or a list of names when it has more than one; None when it has none. Whether the skill exists is checked by
#                       effective_profession(), because the skills live outside this repo.
#   folders             [{name, access}] the folders the profession sees, by name (the machine config maps names to paths); access from KNOWN_FOLDER_ACCESS
#   provider, model     the default provider ('local' or 'claude') and model name (None = the provider's default)
#   fallbackProvider    the provider used when the default provider's limits are hit (from KNOWN_PROVIDERS)
#   cloud               'owner-switch': a cloud lane only when the owner switches Cloud on; 'owner-account': the cloud model through the owner's account
#   edits               'off' or 'on': the default of the per-chat Edits toggle
#   mayDoWithoutAsking  names from KNOWN_ACTIONS
#   signInWhitelist     site names the profession may sign in to without asking
#   startingPages       titles of the context pages the profession starts with
PROFESSION_KEYS = ('skill', 'folders', 'provider', 'fallbackProvider', 'model', 'cloud', 'edits', 'mayDoWithoutAsking', 'signInWhitelist', 'startingPages')
# Optional version fields: version (positive integer, default 1), stability (default 'stable'), primary (default true).
OPTIONAL_KEYS = ('version', 'stability', 'primary')
STABILITY_VALUES = ('stable', 'experimental')
KNOWN_FOLDER_ACCESS = frozenset(['read-only', 'read-write'])
KNOWN_PROVIDERS = frozenset(['local', 'claude'])
KNOWN_CLOUD = frozenset(['owner-switch', 'owner-account'])
KNOWN_EDITS = frozenset(['off', 'on'])
# The things a profession may do without asking. Edit, file, post and delete are not here, so no profile can list them.
KNOWN_ACTIONS = frozenset(['read', 'search', 'run-scenarios', 'draft', 'preview'])
# Professions whose folders must all be read-only, whatever their file says.
READ_ONLY_FOLDER_PROFILES = frozenset(['security'])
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


def _skill_names(skill):
    '''The skill names a profile asks for, as a list: a name, a list of names, or None.'''
    if skill is None:
        return []
    return [skill] if isinstance(skill, str) else list(skill)


def _skill_names_ok(skill):
    names = [skill] if isinstance(skill, str) else skill
    return isinstance(names, list) and bool(names) and all(isinstance(n, str) and NAME_RE.match(n) for n in names)


def _validate_profession_fields(data, name):
    '''Check the optional profession fields that are present. Returns why it is refused, or None.'''
    if 'skill' in data and data['skill'] is not None and not _skill_names_ok(data['skill']):
        return 'skill must be a skill name, a list of skill names, or null'
    if 'folders' in data:
        folders = data['folders']
        if not isinstance(folders, list):
            return 'folders must be a list'
        for f in folders:
            if not isinstance(f, dict) or set(f) != {'name', 'access'} or not isinstance(f['name'], str) or not f['name'] \
                    or os.path.isabs(f['name']) or '/' in f['name'] or '..' in f['name']:
                return 'each folder must be {name, access} with a plain name, never a path'
            if f['access'] not in KNOWN_FOLDER_ACCESS:
                return 'folder access must be one of ' + ', '.join(sorted(KNOWN_FOLDER_ACCESS))
            if name in READ_ONLY_FOLDER_PROFILES and f['access'] != 'read-only':
                return 'profile ' + name + ' may only have read-only folders'
    if 'provider' in data and data['provider'] not in KNOWN_PROVIDERS:
        return 'provider must be one of ' + ', '.join(sorted(KNOWN_PROVIDERS))
    if 'fallbackProvider' in data and data['fallbackProvider'] not in KNOWN_PROVIDERS:
        return 'fallbackProvider must be one of ' + ', '.join(sorted(KNOWN_PROVIDERS))
    if 'model' in data and data['model'] is not None and (not isinstance(data['model'], str) or not data['model'].strip()):
        return 'model must be a model name or null'
    if 'cloud' in data and data['cloud'] not in KNOWN_CLOUD:
        return 'cloud must be one of ' + ', '.join(sorted(KNOWN_CLOUD))
    if 'edits' in data and data['edits'] not in KNOWN_EDITS:
        return 'edits must be one of ' + ', '.join(sorted(KNOWN_EDITS))
    for key, known in (('mayDoWithoutAsking', KNOWN_ACTIONS), ('signInWhitelist', None), ('startingPages', None)):
        if key in data:
            why = _check_names(data[key], key, known)
            if why:
                return why
    if 'startingPages' in data and not all(p.strip() for p in data['startingPages']):
        return 'startingPages must not hold an empty title'
    return None


def effective_profession(profile, available_skills):
    '''The profession a new chat starts as. A profile that names a skill that does not exist starts the chat as Conversational with a note
    for the first message. Returns {'profession': name, 'note': text or None}.'''
    missing = [n for n in _skill_names(profile.get('skill')) if n not in available_skills]
    if missing:
        return {'profession': 'conversational',
                'note': 'The ' + profile['name'] + ' profile names the skill ' + ', '.join(repr(n) for n in missing)
                        + ', which does not exist, so this chat started as Conversational.'}
    return {'profession': profile['name'], 'note': None}


def validate_profile(data, stem, profiles_dir):
    '''Check a loaded profile. Returns (profile, None) or (None, why it is refused).'''
    if not isinstance(data, dict):
        return None, 'profile must be a JSON object'
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        return None, 'missing key(s): ' + ', '.join(missing)
    extra = [k for k in data if k not in REQUIRED_KEYS and k not in PROFESSION_KEYS and k not in OPTIONAL_KEYS]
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
    why = _validate_profession_fields(data, name)
    if why:
        return None, why
    for key, required in RESTRICTED_PROFILES.get(name, {}).items():
        if data.get(key) != required:
            return None, 'profile ' + name + ' must have ' + key + ' = ' + json.dumps(required)
    if 'version' in data:
        v = data['version']
        if type(v) is not int or v <= 0:
            return None, 'version must be a positive integer (got ' + repr(v) + ')'
    if 'stability' in data and data['stability'] not in STABILITY_VALUES:
        return None, 'stability must be stable or experimental (got ' + repr(data['stability']) + ')'
    if 'primary' in data and not isinstance(data['primary'], bool):
        return None, 'primary must be true or false (got ' + repr(data['primary']) + ')'
    # Refused on purpose when only stability is set to experimental, because primary defaults to True.
    if data.get('primary', True) is True and data.get('stability', 'stable') == 'experimental':
        return None, 'a primary profile cannot be experimental (set primary false or stability stable)'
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


def _fallback_offer():
    '''What a chat is offered when its profile cannot be used: no tools, no sources, no urls, nothing shared, the strictest approval.'''
    return {'tools': [], 'sources': [], 'sharing': 'closed', 'allowedUrls': [],
            'approval': {'start': 'owner-starts', 'send': 'brief-approved-until-95'}}


def session_offer_or_fallback(profile_name, profiles_dir):
    '''Like session_offer, but a profile that is unknown, cannot be read or fails its checks never stops the chat: it starts with no
    tools as the default profession, with a note for the first message. Returns {'profession', 'offer', 'note'}; note is None when
    the profile loaded.'''
    try:
        return {'profession': profile_name, 'offer': session_offer(profile_name, profiles_dir), 'note': None}
    except ProfileError as e:
        return {'profession': DEFAULT_PROFESSION, 'offer': _fallback_offer(),
                'note': 'The profile for this chat could not be used (' + str(e) + '), so this chat started with no tools.'}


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
