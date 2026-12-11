"""One preceding-day retry, preserving all other raw NZBLNK parameters."""
from datetime import datetime, timedelta
from urllib.parse import unquote_plus, quote_plus


def previous_day_link(link):
    prefix, separator, query = link.partition('?')
    if not separator:
        raise ValueError('Suchdatum fehlt.')
    raw_query, fragment_separator, fragment = query.partition('#')
    fields = raw_query.split('&')
    dates = [i for i, field in enumerate(fields) if unquote_plus(field.partition('=')[0]) == 'd']
    if len(dates) != 1:
        raise ValueError('Ein eindeutiges Suchdatum ist erforderlich.')
    index = dates[0]
    key, _, raw = fields[index].partition('=')
    value = unquote_plus(raw)
    try:
        if '.' in value:
            earlier = (datetime.strptime(value, '%d.%m.%Y') - timedelta(days=1)).strftime('%d.%m.%Y')
        else:
            earlier = str(int(value) - 86400)
    except (ValueError, OverflowError):
        raise ValueError('Suchdatum kann nicht um einen Tag verschoben werden.') from None
    fields[index] = key + '=' + quote_plus(earlier)
    return prefix + '?' + '&'.join(fields) + (fragment_separator + fragment if fragment_separator else '')
