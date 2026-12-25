"""Preferences for the learner's private Anki collection and application.

Only the companion imports this module. The dictionary receives the values of
specific controls, never a serialized profile, password or session token.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit


# UI units match Anki's preferences form. Write only the requested fields:
# round-tripping the entire form could lose seconds or overwrite a recent sync.
COLLECTION_FIELDS = {
    'rollover': ('scheduling', 'rollover', (0, 23)),
    'learnAhead': ('scheduling', 'learn_ahead_secs', (0, 999)),
    'timeLimit': ('reviewing', 'time_limit_secs', (0, 9999)),
    'playButtons': ('reviewing', 'hide_audio_play_buttons', bool),
    'interrupt': ('reviewing', 'interrupt_audio_when_answering', bool),
    'intervals': ('reviewing', 'show_intervals_on_buttons', bool),
    'remaining': ('reviewing', 'show_remaining_due_counts', bool),
    'latex': ('editing', 'render_latex', bool),
    'pastePng': ('editing', 'paste_images_as_png', bool),
    'pastePlain': ('editing', 'paste_strips_formatting', bool),
    'currentDeck': ('editing', 'adding_defaults_to_current_deck', bool),
    'defaultSearch': ('editing', 'default_search_text', str),
    'ignoreAccents': ('editing', 'ignore_accents_in_search', bool),
    'backupMinutes': ('backups', 'minimum_interval_mins', (5, 9999)),
    'dailyBackups': ('backups', 'daily', (0, 9999)),
    'weeklyBackups': ('backups', 'weekly', (0, 9999)),
    'monthlyBackups': ('backups', 'monthly', (0, 9999)),
}
PROFILE_FIELDS = {
    'fourButtons': bool, 'language': str, 'videoDriver': str,
    'programUpdates': bool, 'addonUpdates': bool, 'theme': (0, 2),
    'style': (0, 1), 'uiScale': (100, 200), 'reduceMotion': bool,
    'minimalist': bool, 'hideTop': bool, 'hideBottom': bool,
    'hideTopMode': (0, 1), 'hideBottomMode': (0, 1),
    'spaceRates': bool, 'urlSchemes': str,
    'answer1': str, 'answer2': str, 'answer3': str, 'answer4': str,
    'syncMedia': bool, 'autoSync': bool, 'periodicMedia': bool,
    'fullSync': bool, 'timeout': (30, 99999), 'syncUrl': str,
    'svelteEditor': bool,
}
INVALID = 'Check the Anki preference and try again.'


def validate(name, value):
    spec = COLLECTION_FIELDS[name][2] if name in COLLECTION_FIELDS else PROFILE_FIELDS.get(name)
    if isinstance(spec, tuple):
        if type(value) is not int or not spec[0] <= value <= spec[1]:
            raise ValueError(INVALID)
    elif type(value) is not spec:
        raise ValueError(INVALID)
    elif spec is str and (len(value) > 4096 or any(ord(c) < 32 for c in value)):
        raise ValueError(INVALID)


def collection_values(col):
    prefs = col.get_preferences()
    values = {}
    for key, (section, field, _) in COLLECTION_FIELDS.items():
        value = getattr(getattr(prefs, section), field)
        if key in ('learnAhead', 'timeLimit'):
            value //= 60
        elif key == 'playButtons':
            value = not value
        values[key] = value
    return values


def update_collection(col, changes):
    prefs = col.get_preferences()
    for key, value in changes.items():
        if key not in COLLECTION_FIELDS:
            raise ValueError(INVALID)
        validate(key, value)
        section, field, _ = COLLECTION_FIELDS[key]
        if key in ('learnAhead', 'timeLimit'):
            value *= 60
        elif key == 'playButtons':
            value = not value
        setattr(getattr(prefs, section), field, value)
    col.set_preferences(prefs)


def review_values(pm):
    """The small subset needed while studying, outside the settings screen."""
    return dict(
        fourButtons=bool(pm.profile.get('ukijitenFourButtons')),
        uiScale=round(pm.uiScale() * 100), theme=int(pm.theme()),
        reduceMotion=bool(pm.reduce_motion()), minimalist=bool(pm.minimalist_mode()),
        hideTop=bool(pm.hide_top_bar()), hideBottom=bool(pm.hide_bottom_bar()),
        hideTopMode=int(pm.top_bar_hide_mode()), hideBottomMode=int(pm.bottom_bar_hide_mode()),
        spaceRates=bool(pm.spacebar_rates_card()),
        answerKeys=[pm.get_answer_key(i) or '' for i in range(1, 5)],
    )


def clean_server(value):
    """Allow Anki's self-hosted path, without embedding credentials in the URL."""
    value = value.strip()
    if not value:
        return ''
    try:
        parts = urlsplit(value)
        if (parts.scheme in ('http', 'https') and parts.hostname and parts.username is None
                and parts.password is None and not parts.query and not parts.fragment
                and parts.port != 0 and not re.search(r'[\s\\]', value)):
            return value
    except ValueError:
        pass
    raise ValueError('Enter an HTTP or HTTPS server address without credentials, a query or a fragment.')


def clean_schemes(value):
    schemes = list(dict.fromkeys(value.lower().split()))
    if any(not re.fullmatch(r'[a-z][a-z0-9+.-]*', scheme) for scheme in schemes):
        raise ValueError('Separate URL schemes with spaces and leave out the colon.')
    return schemes


def reset_window_sizes(pm):
    # Same profile keys as the native action. Never touch dictionary geometry.
    for key in list(pm.profile):
        if re.search(r'(Geom(etry)?|State|Splitter|Header)(\d+\.\d+)?$', key):
            del pm.profile[key]
    pm.save()


def settings_values(mw):
    from anki.collection import ExperimentFlag
    from aqt.profiles import VideoDriver

    pm = mw.pm
    values = collection_values(mw.col)
    values.update(review_values(pm))
    for i, key in enumerate(values.pop('answerKeys'), 1):
        values[f'answer{i}'] = key
    driver = pm.video_driver() or VideoDriver.default_for_platform()
    values.update(
        language=pm.meta.get('defaultLang') or 'en_US',
        videoDriver=driver.name, style=int(pm.get_widget_style()),
        programUpdates=bool(pm.check_for_updates()), addonUpdates=bool(pm.check_for_addon_updates()),
        urlSchemes=' '.join(pm.allowed_url_schemes()),
        autoSync=bool(pm.auto_syncing_enabled()), syncMedia=bool(pm.media_syncing_enabled()),
        periodicMedia=bool(pm.periodic_sync_media_minutes()),
        fullSync=bool(pm.profile.get('ukijitenForceFullSync')),
        timeout=pm.network_timeout(), syncUrl=pm.custom_sync_url() or '',
        svelteEditor=bool(mw.col._get_experiments_dirty().get(str(ExperimentFlag.SVELTE_EDITOR))),
    )
    return values


def apply_changes(mw, changes):
    from anki.collection import ExperimentFlag
    from anki.lang import langs
    from aqt.profiles import VideoDriver
    from aqt.qt import QKeySequence
    from aqt.theme import Theme, WidgetStyle
    from aqt.toolbar import HideMode
    from aqt.utils import is_win

    pm = mw.pm
    if not isinstance(changes, dict):
        raise ValueError(INVALID)
    drivers = {d.name: d for d in VideoDriver.all_for_platform()}
    # Validate the complete request before changing either store.
    for name, value in changes.items():
        validate(name, value)
        if name == 'language' and value not in {code for _, code in langs}:
            raise ValueError(INVALID)
        if name == 'videoDriver' and value not in drivers:
            raise ValueError(INVALID)
        if name == 'style' and is_win:
            raise ValueError(INVALID)
        if name == 'urlSchemes':
            clean_schemes(value)
        if name.startswith('answer') and value:
            if len(value) > 64 or not QKeySequence.fromString(value).toString():
                raise ValueError('Enter a shortcut such as 1, J or Shift+G, or clear it to disable it.')
        if name == 'syncUrl' and clean_server(value) != (pm.custom_sync_url() or ''):
            if pm.sync_auth():
                raise ValueError('Sign out before changing the sync server.')
            if mw.media_syncer.is_syncing():
                raise ValueError('Wait for the media sync to finish before changing servers.')
    collection = {k: v for k, v in changes.items() if k in COLLECTION_FIELDS}
    if collection:
        update_collection(mw.col, collection)
        mw.apply_collection_options()
    if 'svelteEditor' in changes:
        flags = mw.col._get_experiments_dirty()
        flags[str(ExperimentFlag.SVELTE_EDITOR)] = changes['svelteEditor']
        mw.col.set_config('experimentalFeatures', flags)
    setters = {
        'fourButtons': lambda v: pm.profile.update(ukijitenFourButtons=v),
        'language': pm.setLang, 'videoDriver': lambda v: pm.set_video_driver(drivers[v]),
        'programUpdates': pm.set_update_check, 'addonUpdates': pm.set_check_for_addon_updates,
        'theme': lambda v: mw.set_theme(Theme(v)),
        'style': lambda v: pm.set_widget_style(WidgetStyle(v)),
        'uiScale': lambda v: pm.setUiScale(v / 100),
        'reduceMotion': pm.set_reduce_motion, 'minimalist': pm.set_minimalist_mode,
        'hideTop': pm.set_hide_top_bar, 'hideBottom': pm.set_hide_bottom_bar,
        'hideTopMode': lambda v: pm.set_top_bar_hide_mode(HideMode(v)),
        'hideBottomMode': lambda v: pm.set_bottom_bar_hide_mode(HideMode(v)),
        'spaceRates': pm.set_spacebar_rates_card,
        'urlSchemes': lambda v: pm.set_allowed_url_schemes(clean_schemes(v)),
        'autoSync': lambda v: pm.profile.update(autoSync=v),
        'syncMedia': lambda v: pm.profile.update(syncMedia=v),
        'periodicMedia': lambda v: pm.set_periodic_sync_media_minutes(15 if v else 0),
        'fullSync': lambda v: pm.profile.update(ukijitenForceFullSync=v),
        'timeout': pm.set_network_timeout,
        'syncUrl': lambda v: pm.set_custom_sync_url(clean_server(v)),
    }
    for k, v in changes.items():
        if k.startswith('answer'):
            pm.set_answer_key(int(k[-1]), v)
        elif k in setters:
            setters[k](v)
    if changes.keys() & PROFILE_FIELDS.keys():
        pm.save()


def settings_page(mw):
    """Read labels and platform choices from this installation of Anki."""
    from anki.lang import langs
    from aqt.preferences import video_driver_name_for_platform
    from aqt.profiles import VideoDriver
    from aqt.utils import is_win, tr

    pm = mw.pm
    labels = {
        'appearance': 'appearance', 'general': 'general', 'language': 'language',
        'videoDriver': 'video_driver', 'updates': 'updates', 'programUpdates': 'check_for_updates',
        'addonUpdates': 'check_for_addon_updates', 'interface': 'user_interface',
        'theme': 'theme', 'style': 'style', 'uiScale': 'user_interface_size',
        'resetWindows': 'reset_window_sizes', 'distractions': 'distractions',
        'hideTop': 'hide_top_bar_during_review', 'hideBottom': 'hide_bottom_bar_during_review',
        'reduceMotion': 'reduce_motion', 'minimalist': 'minimalist_mode',
        'review': 'review', 'scheduler': 'scheduler', 'rollover': 'next_day_starts_at',
        'learnAhead': 'learn_ahead_limit', 'timeLimit': 'timebox_time_limit',
        'playButtons': 'show_play_buttons_on_cards_with',
        'interrupt': 'interrupt_current_audio_when_answering',
        'remaining': 'show_remaining_card_count', 'intervals': 'show_next_review_time_above_answer',
        'spaceRates': 'spacebar_rates_card', 'latex': 'generate_latex_images_automatically',
        'urlSchemes': 'url_schemes', 'answerKeys': 'answer_keys',
        'editing': 'editing', 'pastePng': 'paste_clipboard_images_as_png',
        'pastePlain': 'paste_without_shift_key_strips_formatting', 'currentDeck': 'default_deck',
        'browsing': 'browsing', 'defaultSearch': 'default_search_text',
        'ignoreAccents': 'ignore_accents_in_search', 'syncing': 'network',
        'syncOptions': 'tab_synchronisation', 'syncMedia': 'synchronize_audio_and_images_too',
        'autoSync': 'automatically_sync_on_profile_openclose', 'periodicMedia': 'periodically_sync_media',
        'fullSync': 'on_next_sync_force_changes_in', 'timeout': 'network_timeout',
        'account': 'account', 'syncUrl': 'custom_sync_url', 'backups': 'backups',
        'backupMinutes': 'minutes_between_backups', 'dailyBackups': 'daily_backups',
        'weeklyBackups': 'weekly_backups', 'monthlyBackups': 'monthly_backups',
        'backupNote': 'media_is_not_backed_up', 'services': 'third_party_services',
        'experiments': 'experimental_features_tab',
    }
    labels = {key: getattr(tr, 'preferences_' + suffix)().rstrip(':') for key, suffix in labels.items()}
    labels.update(answer1=tr.studying_again(), answer2=tr.studying_hard(),
                  answer3=tr.studying_good(), answer4=tr.studying_easy(),
                  login=tr.sync_log_in_button(), logout=tr.sync_log_out_button(),
                  mediaLog=tr.sync_media_log_button())
    hide = [tr.preferences_full_screen_only(), tr.preferences_always()]
    choices = dict(
        language=[[code, label] for label, code in langs],
        videoDriver=[[d.name, video_driver_name_for_platform(d)] for d in VideoDriver.all_for_platform()],
        theme=list(enumerate([tr.preferences_theme_follow_system(), tr.preferences_theme_light(),
                              tr.preferences_theme_dark()])),
        hideTopMode=list(enumerate(hide)), hideBottomMode=list(enumerate(hide)),
        currentDeck=[[True, tr.preferences_when_adding_default_to_current_deck()],
                     [False, tr.preferences_change_deck_depending_on_note_type()]],
    )
    if not is_win:
        choices['style'] = [[0, 'Anki'], [1, 'Native']]
    limits = {name: spec for name, (_, _, spec) in COLLECTION_FIELDS.items() if isinstance(spec, tuple)}
    limits.update({name: spec for name, spec in PROFILE_FIELDS.items() if isinstance(spec, tuple)})
    return dict(values=settings_values(mw), labels=labels, choices=choices, limits=limits,
                user=pm.profile.get('syncUser') or '' if pm.sync_auth() else '',
                hubConnected=bool(pm.ankihub_token()), hubUser=pm.ankihub_username() or '',
                mediaLog=mw.media_syncer.last_progress or '')
