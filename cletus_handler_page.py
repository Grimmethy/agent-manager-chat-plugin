'''The handler's page for a chat whose profession is cletus-handler: the persona text, the open requests waiting for the
handler, and any errors. Read only: nothing is cached at module level and nothing is written.'''
import os

import cletus_profiles
import cletus_requests

HANDLER_PROFESSION = 'cletus-handler'
_ROOT = os.path.dirname(os.path.abspath(__file__))
PROFILES_DIR = os.path.join(_ROOT, 'profiles')
PROFILE_PATH = os.path.join(_ROOT, 'profiles/cletus-handler.json')


def is_handler_chat(session):
    '''True when the session's profession is the handler profession. A session with no profession is not a handler chat.'''
    try:
        profession = session.get('profession')
    except AttributeError:
        return False
    return profession == HANDLER_PROFESSION


def handler_page():
    '''Returns {'page', 'waiting', 'errors'}. page is the persona text ('' on failure); waiting is the open requests in
    cletus_requests order, each {id, asker, asker_id, words, since}; errors is a list of one line per failure.'''
    out = {'page': '', 'waiting': [], 'errors': []}

    profile, why = cletus_profiles.load_profile(PROFILE_PATH)
    if why or profile is None:
        out['errors'].append('handler profile: ' + str(why))
    else:
        try:
            out['page'] = cletus_profiles.resolve_persona(profile, PROFILES_DIR)
        except (OSError, UnicodeDecodeError) as e:
            out['errors'].append('handler persona: ' + str(e))

    try:
        found = cletus_requests.open_requests()
    except OSError as e:
        out['errors'].append('requests: ' + str(e))
    else:
        out['waiting'] = [
            {'id': r.get('id'), 'asker': r.get('asker'), 'asker_id': r.get('asker_id'),
             'words': r.get('words'), 'since': r.get('at')}
            for r in found
        ]
    return out
