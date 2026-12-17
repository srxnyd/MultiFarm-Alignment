"""Build the offline browser data from archived results and MultiFarm."""
import csv
import json
import sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from align import ANCESTOR_DECAY, Dataset  # noqa: E402

METHODS = [
    '名称', '名称＋固定混合', '名称＋保守重排',
    '名称＋两层祖先重排', '名称＋两层祖先自适应重排',
]
LABELS = ['仅名称', '固定混合', '直接父类保守', '两层祖先保守', '自适应权重']


def records(folder, filename):
    with (folder / filename).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def demo(folder):
    text = (folder / 'demo-data.js').read_text(encoding='utf-8')
    return {case['name']: case for case in json.loads(text.split(' = ', 1)[1].strip().rstrip(';'))}


def build():
    main = ROOT / 'results/hierarchy'
    adaptive = ROOT / 'results/hierarchy-adaptive'
    metrics = records(main, 'metrics.csv') + [
        row for row in records(adaptive, 'metrics.csv') if row['method'] == METHODS[4]
    ]
    moves = records(main, 'transitions.csv') + [
        row for row in records(adaptive, 'transitions.csv') if row['method'] == METHODS[4]
    ]
    cases = demo(main)
    variants = demo(adaptive)
    dataset = Dataset(ROOT / 'data/multifarm.zip')
    presets = {}
    for name, case in cases.items():
        left, right = [part.rsplit('-', 1)[0] for part in name.split(' → ')]
        source, target = dataset.classes(left, 'cn'), dataset.classes(right, 'en')
        gold = dataset.reference((left, right), source, target)
        case['nodes'] = [
            [{'uri': node.uri, 'label': node.label, 'parents': node.parents} for node in ontology.values()]
            for ontology in (source, target)
        ]
        other = {row['uri']: row for row in variants[name]['categories']}
        for index, row in enumerate(case['categories']):
            uri = row['uri']
            row['gold'] = sorted(b for a, b in gold if a == uri)
            row['rankings'].append(other[uri]['rankings'][3])
            for ranking in row['rankings']:
                for candidate in ranking:
                    assert candidate['target_uri'] in target
                    assert candidate['correct'] == ((uri, candidate['target_uri']) in gold)
                    if candidate['source_depth'] is not None:
                        for side, start, ontology in (
                            ('source', uri, source), ('target', candidate['target_uri'], target)
                        ):
                            path = candidate[side + '_path'].split(' → ')
                            assert path[0] == ontology[start].label
                            assert len(path) - 1 == candidate[side + '_depth']
                            frontier = {start}
                            for label in path[1:]:
                                frontier = {
                                    parent for node in frontier for parent in ontology[node].parents
                                    if parent in ontology and ontology[parent].label == label
                                }
                                assert frontier, (name, path)
                        exponent = candidate['source_depth'] + candidate['target_depth'] - 2
                        assert abs(candidate['ancestor_similarity'] * ANCESTOR_DECAY ** exponent
                                   - candidate['ancestor_score']) < 0.000002
            base, fixed, conservative, deep, _ = (ranking[0] for ranking in row['rankings'])
            if row['label'] == '程序委员会主席' and base['correct'] and base['accepted'] and not fixed['correct'] and fixed['accepted'] and conservative['correct'] and conservative['accepted']:
                presets['fixed'] = [name, index, 1, fixed['target_uri']]
                presets['safe'] = [name, index, 2, conservative['target_uri']]
            if (name.startswith('sigkdd-cn → confof-en') and row['label'] == '程序委员会成员'
                    and deep['adjustment'] > 0 and max(deep['source_depth'], deep['target_depth']) == 2
                    and deep['target_uri'] == base['target_uri'] and deep['accepted'] == base['accepted']):
                presets['deep'] = [name, index, 3, deep['target_uri']]
        case['metrics'] = [next(row for row in metrics if row['pair'] == name and row['method'] == method)
                           for method in METHODS]
        for method, row in enumerate(case['metrics']):
            outputs = [item['rankings'][method][0] for item in case['categories']
                       if item['rankings'][method][0]['accepted']]
            tp = sum(item['correct'] for item in outputs)
            assert (tp, len(outputs) - tp, len(gold) - tp) == tuple(int(row[k]) for k in ('tp', 'fp', 'fn'))
    assert set(presets) == {'fixed', 'safe', 'deep'}
    analysis = {}
    for split in ('新方向验证', '既有方向调参', '历史错例'):
        names = [name for name, case in cases.items() if case['split'] == split]
        methods = []
        for method in METHODS:
            selections = [row for row in metrics if row['pair'] in names and row['method'] == method]
            methods.append({
                **{k: mean(float(row[k]) for row in selections) for k in ('precision', 'recall', 'f1')},
                **{k: sum(int(row[k]) for row in selections) for k in ('tp', 'fp', 'fn')},
                'modes': {mode: {k: sum(int(row[k]) for row in moves if row['pair'] in names
                                        and row['method'] == method and row['against'] == METHODS[0]
                                        and row['mode'] == mode)
                                 for k in ('still_correct', 'introduced_error', 'corrected_error', 'still_wrong',
                                           'changed_all_sources', 'bonus_sources', 'two_level_bonus_sources')}
                          for mode in ('首选', '实际输出')},
            })
        analysis[split] = {'count': len(names), 'methods': methods}
    data = {'cases': cases, 'presets': presets, 'labels': LABELS, 'decay': ANCESTOR_DECAY, 'analysis': analysis}
    (HERE / 'data.js').write_text('window.SHOWCASE = ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ';\n', encoding='utf-8')
    print('Validated', len(cases), 'directions; built showcase/data.js')


if __name__ == '__main__':
    build()
