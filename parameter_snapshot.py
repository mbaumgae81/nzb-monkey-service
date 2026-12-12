"""Safe run metadata; never persist raw command lines or credentials here."""
import configparser
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit


def snapshot(link, config_text, timeout, attempt):
    query = parse_qs(urlsplit(link).query, keep_blank_values=True)
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(config_text)
    # The generated INI is trusted, but future credential fields default to redaction.
    sections = {}
    for section in config.sections():
        sections[section] = {}
        for key, value in config.items(section):
            secret = any(word in key.lower() for word in ('password','username','token','key','secret','credential'))
            sections[section][key] = '[geschützt]' if secret else value
    date = query.get('d', [''])[0]
    try:
        anchor = datetime.strptime(date, '%d.%m.%Y').timestamp() if '.' in date else int(date)
        ds = sections['DIRECTSEARCH']
        start = anchor - int(ds['hours'])*3600
        end = anchor + int(ds['forward_hours'])*3600 + (86400 if '.' in date else 0)
        window = {'start_utc':datetime.fromtimestamp(start,timezone.utc).isoformat(), 'end_utc':datetime.fromtimestamp(end,timezone.utc).isoformat()}
    except (ValueError, KeyError, OverflowError, OSError):
        window = None
    return {'attempt':attempt, 'kind':'original' if attempt==1 else 'previous_day',
            'link_parameters':{key:query[key] for key in ('h','g','d','t') if key in query},
            'extraction_password_present':bool(query.get('p',[''])[0]),
            'configuration':sections, 'search_window':window,
            'timezone':str(datetime.now().astimezone().tzinfo), 'timeout_seconds':timeout}
