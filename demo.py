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


def run_spare_watch(results, site, sample):
    registration = request_json(results, 'setup', sample['setup'])
    project = registration['project']
    for reading in sample['readings']:
        request_json(results, 'prelim_read', {'project': project, **reading})
    published = request_json(results, 'publish', {'project': project, 'batch': sample['batch']})
    if published['state'] != 'confirmed':
        raise RuntimeError('Initial cards were not confirmed')

    def launch(group, request, lane_watches=None):
        body = {'project': project, 'group': group,
                'card': request_json(site, 'current_card', {'project': project, 'group': group})['card'],
                'request': request}
        if lane_watches is not None:
            body['lane_watches'] = lane_watches
        return request_json(site, 'launch', body)

    designated = launch(1, 'spare-L1', sample['lane_watches'])
    ordinary = launch(2, 'spare-L2')
    for run, marks in zip((designated, ordinary), sample['finishes'], strict=True):
        for mark in marks:
            request_json(results, 'finish', {'run_id': run['run_id'], **mark})
    signature = request_json(site, 'sign_offsets', {'project': project, 'run_id': designated['run_id'],
                                                    'signature': sample['signature'],
                                                    'offsets': sample['offsets']})
    book = request_json(results, 'close', {'project': project, 'book': sample['book']})
    replay = request_json(results, 'book', {'project': project, 'book': sample['book']})
    if book != replay:
        raise AssertionError('Frozen book changed on retrieval')

    designated_heat = book['heats'][0]
    ordinary_heat = book['heats'][1]
    timing_expected = {'timing': 'watch_offsets',
                       'swimmers': list('ABC'),
                       'raw': [10000, 10000, 10500],
                       'watches': ['W1', 'W1', 'W2'],
                       'places': [[1, 2], [1, 2], [1, 3]],
                       'place': [None, None, None]}
    timing_actual = {'timing': designated_heat.get('timing'),
                     'swimmers': [lane['competitor'] for lane in designated_heat['lanes']],
                     'raw': [lane['ms'] for lane in designated_heat['lanes']],
                     'watches': [lane['watch'] for lane in designated_heat['lanes']],
                     'places': [lane['places'] for lane in designated_heat['lanes']],
                     'place': [lane['place'] for lane in designated_heat['lanes']]}
    exact_expected = {'swimmers': list('DEF'), 'place': [1, 2, 3]}
    exact_actual = {'swimmers': [lane['competitor'] for lane in ordinary_heat['lanes']],
                    'place': [lane['place'] for lane in ordinary_heat['lanes']]}
    if timing_actual != timing_expected or exact_actual != exact_expected:
        raise AssertionError({'timing': timing_actual, 'exact': exact_actual})
    if signature != request_json(site, 'signature', {'project': project,
                                                     'signature': sample['signature']}):
        raise AssertionError('Signature receipt changed on replay')
    print('POINTWISE_SCENARIO ' + dump({
        'case_id': 'v5.spare_watch',
        'input': sample,
        'expected': timing_expected,
        'actual': timing_actual,
        'downstream_expected': exact_expected,
        'downstream_actual': exact_actual,
        'code_paths': ['start/watches.py', 'start/launch.py', 'start/evidence.py',
                       'close/watch_rank.py', 'close/program.py'],
        'oracle': 'A、B 同用 W1 且原始报时相同，偏移同加，二人永远并列；C 用 W2，只可能第一或第三，'
                  '名次集合在第二处留缺。普通组 D、E、F 仍按原始整数毫秒精确排为 1、2、3。',
    }))
    print(json.dumps(book, ensure_ascii=False, indent=2))


def main():
    root = Path(__file__).resolve().parent / 'samples'
    sample = json.loads((root / 'green-bank.json').read_text(encoding='utf-8'))
    spare = json.loads((root / 'spare-watch.json').read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        with running(serve_start(path / 'site.sqlite')) as site:
            with running(serve_results(path / 'results.sqlite', site)) as results:
                run_meet(results, site, sample)
        with running(serve_start(path / 'spare-site.sqlite')) as site:
            with running(serve_results(path / 'spare-results.sqlite', site)) as results:
                run_spare_watch(results, site, spare)


if __name__ == '__main__':
    main()
