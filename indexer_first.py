"""Bounded, sequential public-indexer stage before existing direct search."""
import configparser
import io
import os
import subprocess
import tempfile
from pathlib import Path
from parameter_snapshot import snapshot

ENGINES = ('nzbindex', 'nzbking', 'binsearch')
INDEXER_TIMEOUT = 60


def validate_settings(settings):
    enabled = settings.get('indexer_first', False)
    selected = settings.get('free_indexers', list(ENGINES))
    if not isinstance(enabled, bool):
        raise ValueError('Indexer-vor-Direktsuche muss ein Wahrheitswert sein.')
    if not isinstance(selected, list) or any(not isinstance(x,str) or x not in ENGINES for x in selected) or len(set(selected)) != len(selected):
        raise ValueError('Ungültige Auswahl freier Indexer.')
    if enabled and not selected:
        raise ValueError('Mindestens einen freien Indexer auswählen.')
    return enabled, selected


def search_indexers(store, binary, link, runner, record, log):
    enabled, selected = validate_settings(store.raw())
    if not enabled:
        return None
    # Frozen copy for all indexer attempts; never modify the live direct config.
    original = store.config_path.read_text()
    for number, engine in enumerate(selected, 1):
        config = configparser.ConfigParser(interpolation=None)
        config.read_string(original)
        for name in (*ENGINES, 'easynews', 'directsearch'):
            config.set('SEARCHENGINES', name, '1' if name == engine else '0')
        text = io.StringIO(); config.write(text); content = text.getvalue()
        log('search', 'Freier Indexer: '+engine+' wird abgefragt')
        before = {p:p.stat().st_mtime_ns for p in store.output_dir.glob('*.nzb')}
        with tempfile.TemporaryDirectory(prefix='indexer-',dir=store.data_dir) as directory:
            path = Path(directory)/'monkey.conf'
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as stream:stream.write(content)
            if record:
                params=snapshot(link,content,INDEXER_TIMEOUT,number)
                params.update(kind='indexer',engine=engine,search_window=None)
                record(params)
            try:
                result=runner([binary,'--config',str(path),link],cwd=directory,timeout=INDEXER_TIMEOUT)
            except subprocess.TimeoutExpired:
                log('search', 'Indexer '+engine+': Zeitlimit erreicht; nächster Suchweg')
                continue
        outputs=[p for p in store.output_dir.glob('*.nzb') if p not in before or p.stat().st_mtime_ns!=before[p]]
        if result.returncode==0 and len(outputs)==1:
            log('search','Indexer '+engine+': NZB gefunden; keine Direktsuche nötig')
            return 201, {'file':outputs[0].name}
        log('search','Indexer '+engine+': kein bestätigter NZB-Treffer; nächster Suchweg')
    log('search','Freie Indexer ohne bestätigten Treffer; direkte NNTP-Suche startet')
    return None
