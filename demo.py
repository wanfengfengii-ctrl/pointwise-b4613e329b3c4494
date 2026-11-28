import json
import tempfile
from pathlib import Path

from meet.service import serve_results
from start.service import serve_start
from swimcore import dump, request_json
from tests.support import running


def run_meet(results, site, sample):
    registration = request_json(results, 'setup', sample['setup'])
    project = registration['project']
    for reading in sample['readings']:
        request_json(results, 'prelim_read', {'project': project, **reading})
    initial = request_json(results, 'publish', {'project': project, 'batch': sample['batch']})
    if initial['state'] != 'confirmed':
        raise RuntimeError('Initial cards were not confirmed')
    initial_order = [row['competitor'] for row in initial['official']['rows']]
    if initial_order != list('ABCDE'):
        raise AssertionError(initial_order)

    def launch(group, card):
        return request_json(site, 'launch', {'project': project, 'group': group,
                                             'card': card, 'request': f'demo-L{group}'})

    first = launch(1, initial['installation']['cards'][0]['card'])
    correction = request_json(results, 'correct', {'project': project, **sample['correction']})
    if correction['state'] != 'confirmed':
        raise RuntimeError('Correction was not confirmed')
    second = launch(2, correction['installation']['cards'][1]['card'])
    for run, marks in zip((first, second), sample['finishes'], strict=True):
        for mark in marks:
            request_json(results, 'finish', {'run_id': run['run_id'], **mark})
    book = request_json(results, 'close', {'project': project, 'book': sample['book']})
    replay = request_json(results, 'book', {'project': project, 'book': sample['book']})
    if book != replay:
        raise AssertionError('Frozen book changed on retrieval')
    expected = {'ranking': list('EABCD'), 'installed': [list('AB'), list('EC')]}
    actual = {'ranking': [row['competitor'] for row in correction['official']['rows']],
              'installed': [[lane['competitor'] for lane in card['lanes']]
                            for card in correction['installation']['cards']]}
    downstream_expected = {'groups': [1, 2], 'swimmers': [list('AB'), list('EC')],
                           'places': [[2, 1], [1, None]]}
    downstream_actual = {'groups': [heat['group'] for heat in book['heats']],
                         'swimmers': [[lane['competitor'] for lane in heat['lanes']] for heat in book['heats']],
                         'places': [[lane['place'] for lane in heat['lanes']] for heat in book['heats']]}
    if actual != expected or downstream_actual != downstream_expected:
        raise AssertionError({'actual': actual, 'downstream': downstream_actual})
    print('POINTWISE_SCENARIO ' + dump({
        'case_id': 'v4.single_correction', 'input': sample, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': ['qualification/ranking.py', 'qualification/revisions.py', 'start/installation.py',
                       'start/launch.py', 'close/standings.py', 'close/program.py'],
        'oracle': 'E 变为 29000 毫秒并升到第一。实跑 A、B 占位后余序为 E、C、D。第一组第二道快于第一道，第二组只有第一道完赛。',
    }))
    print(json.dumps(book, ensure_ascii=False, indent=2))


def main():
    sample_path = Path(__file__).resolve().parent / 'samples' / 'green-bank.json'
    sample = json.loads(sample_path.read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        with running(serve_start(path / 'site.sqlite')) as site:
            with running(serve_results(path / 'results.sqlite', site)) as results:
                run_meet(results, site, sample)


if __name__ == '__main__':
    main()
