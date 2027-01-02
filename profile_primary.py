'''Resolve a profession to its primary, stable profile.

Each call reads profiles/<profession>.json once, through cletus_profiles.load_profile. There is no cache, no timer,
no file monitoring and no polling: the caller invokes this function on demand.
'''
import os

import cletus_profiles
import profession_select


def primary_profile(profession, profiles_dir=None):
    '''Return (profile, None) when the profession's profile is primary and stable, else (None, reason naming the profession).'''
    if profiles_dir is None:
        profiles_dir = str(profession_select.PROFILES_DIR)
    path = os.path.join(str(profiles_dir), profession + '.json')
    profile, why = cletus_profiles.load_profile(path)
    if profile is None:
        return None, profession + ': ' + str(why)
    # Same defaults as validate_profile: primary defaults to True, stability defaults to stable.
    if profile.get('primary', True) is True and profile.get('stability', 'stable') == 'stable':
        return profile, None
    return None, 'profession ' + repr(profession) + ' is not a primary stable profile'
