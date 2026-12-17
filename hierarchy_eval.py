"""Evaluate the two-level hierarchy extension without overwriting the original experiment."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
from statistics import mean

from align import (
    ADAPTIVE_HIERARCHY, DEV, DIAGNOSTIC, HIERARCHY, LINEAR, NAME, RERANK, ROOT, TEST,
    Dataset, calibrated_settings, calibration, csv_file, experiments, load_translations,
    pair_name, write_outputs,
)


# The previous report contained 14 directions. Reserve the six reverse directions
# whose results it did not include, and keep both directions of their families out of tuning.
VALIDATION = tuple((right, left) for left, right in DEV + DIAGNOSTIC)
VALIDATION_LABEL = '新方向验证'
TRANSITIONS = ('still_correct', 'introduced_error', 'corrected_error', 'still_wrong')
STATES = {
    (True, True): 'still_correct', (True, False): 'introduced_error',
    (False, True): 'corrected_error', (False, False): 'still_wrong',
}


def analyze_changes(experiment, settings):
    references = defaultdict(set)
    for source, target in experiment.gold:
        references[source].add(target)
    ranks = {method: experiment.ranked(method, weight) for method, (weight, _) in settings.items()}
    emitted = {method: dict(experiment.predict(method, *config)) for method, config in settings.items()}
    rows, cases = [], []
    for method in tuple(settings)[1:]:
        baseline_methods = (NAME, RERANK) if method == next(reversed(settings)) else (NAME,)
        for baseline in baseline_methods:
            top_before = {uri: options[0].candidate.uri for uri, options in ranks[baseline].items()}
            top_after = {uri: options[0].candidate.uri for uri, options in ranks[method].items()}
            raised = [[row for row in options if row.score > row.candidate.name] for options in ranks[method].values()]
            for mode, before, after in (
                ('首选', top_before, top_after), ('实际输出', emitted[baseline], emitted[method]),
            ):
                counts = Counter()
                for uri, gold in references.items():
                    first, second = before.get(uri), after.get(uri)
                    state = STATES[first in gold, second in gold]
                    counts[state] += 1
                    if state in ('corrected_error', 'introduced_error'):
                        cases.append({
                            'pair': pair_name(experiment.pair), 'method': method, 'against': baseline, 'mode': mode,
                            'change': state, 'source_uri': uri, 'source': experiment.source[uri].label,
                            'before': experiment.target[first].label if first else '留空',
                            'after': experiment.target[second].label if second else '留空',
                            'reference': ' | '.join(sorted(experiment.target[target].label for target in gold)),
                        })
                rows.append({
                    'pair': pair_name(experiment.pair), 'method': method, 'against': baseline, 'mode': mode,
                    'all_sources': len(experiment.source), 'reference_sources': len(references),
                    **{key: counts[key] for key in TRANSITIONS},
                    'changed_all_sources': sum(before.get(uri) != after.get(uri) for uri in experiment.source),
                    'bonus_sources': sum(bool(options) for options in raised),
                    'two_level_bonus_sources': sum(any(
                        row.candidate.ancestor and max(len(row.candidate.ancestor.source_path),
                                                       len(row.candidate.ancestor.target_path)) > 2
                        for row in options
                    ) for options in raised) if method in (HIERARCHY, ADAPTIVE_HIERARCHY) else 0,
                })
    return rows, cases


def previous_results(path):
    if not path.is_file():
        return []
    with path.open(encoding='utf-8-sig', newline='') as file:
        return [row for row in csv.DictReader(file) if row['split'] == '新留出测试']


def write_report(path, rows, changes, methods, previous):
    validation = [row for row in rows if row['split'] == VALIDATION_LABEL]
    lines = [
        '# 两层祖先结构消融实验', '',
        '用既有报告中的八个方向调参。六个新方向在本轮首次计分。新方向所在的无序本体组合全部排除在调参集合之外，'
        '上一版已经展示过这些组合的相反语言方向。', '',
        '## 新方向验证结果', '',
        '|方法|Precision 宏平均|Recall 宏平均|F1 宏平均|TP|FP|FN|F1 微平均|首选匹配命中|同量输出匹配命中|',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for method in methods:
        selected = [row for row in validation if row['method'] == method]
        precision, recall, f1 = (mean(row[key] for row in selected) for key in ('precision', 'recall', 'f1'))
        tp, fp, fn = (sum(row[key] for row in selected) for key in ('tp', 'fp', 'fn'))
        top1 = sum(row['top1_correct'] for row in selected)
        budget = sum(row['budget'] for row in selected)
        budget_correct = sum(row['budget_correct'] for row in selected)
        lines.append(
            f'|{method}|{precision:.3f}|{recall:.3f}|{f1:.3f}|{tp}|{fp}|{fn}|'
            f'{2 * tp / (2 * tp + fp + fn):.3f}|{top1}/{tp + fn}|{budget_correct}/{budget}|'
        )
    lines.extend([
        '', 'TP、FP 和 FN 按输出匹配对计数。宏平均按方向等权，微平均先合计各方向的匹配对。',
        '首选命中忽略输出阈值，同量输出以名称法在各方向的输出数量为准。', '',
        '## 正确性变化与加分触发', '',
        '四类变化只统计参考答案中有匹配的中文类别。留空和选择错误候选均计作未命中。'
        '加分触发按六个方向的全部中文类别统计，候选前三中有任一实际获得正加分即计一次。', '',
        '|方法|参照|口径|仍正确|引入错误|纠正错误|仍错误|结果变化的类别数|加分类别数|其中使用祖父类|',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|',
    ])
    keys = (*TRANSITIONS, 'changed_all_sources', 'bonus_sources', 'two_level_bonus_sources')
    groups = defaultdict(Counter)
    for row in changes:
        groups[row['method'], row['against'], row['mode']].update({key: row[key] for key in keys})
    for labels, counts in groups.items():
        lines.append('|' + '|'.join((*labels, *(str(counts[key]) for key in keys))) + '|')
    if previous:
        lines.extend([
            '', '## 上一版八个方向的 F1 拆解', '',
            '|方法|输出条数|TP|FP|FN|Precision 宏平均|Recall 宏平均|F1 宏平均|',
            '|---|---:|---:|---:|---:|---:|---:|---:|',
        ])
        for method in (NAME, LINEAR):
            selected = [row for row in previous if row['method'] == method]
            predicted, tp, expected = (sum(int(row[key]) for row in selected) for key in ('predicted', 'correct', 'reference'))
            precision, recall, f1 = (mean(float(row[key]) for row in selected) for key in ('precision', 'recall', 'f1'))
            lines.append(f'|{method}|{predicted}|{tp}|{predicted - tp}|{expected - tp}|{precision:.3f}|{recall:.3f}|{f1:.3f}|')
        baseline = {row['pair']: float(row['f1']) for row in previous if row['method'] == NAME}
        differences = [float(row['f1']) - baseline[row['pair']] for row in previous if row['method'] == LINEAR]
        improved = sum(value > 0 for value in differences)
        worse = sum(value < 0 for value in differences)
        equal = len(differences) - improved - worse
        lines.extend([
            '', f'固定混合在 {improved} 个方向的 F1 上升，{worse} 个下降，{equal} 个持平。'
            '逐方向 F1 的平均值反映了精确率和召回率的共同变化。',
        ])
    lines.extend(['', '逐方向指标见 `metrics.csv`，可追溯案例见 `changed_cases.csv`。'])
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adaptive-weight', action='store_true', help='以名称分差调整第四种方法的层级权重')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    folder = 'hierarchy-adaptive' if args.adaptive_weight else 'hierarchy'
    output = args.output or ROOT / 'results' / folder
    method = ADAPTIVE_HIERARCHY if args.adaptive_weight else HIERARCHY
    observed = set(DEV + DIAGNOSTIC + TEST)
    assert not observed.intersection(VALIDATION)
    assert not set(map(frozenset, TEST)).intersection(map(frozenset, VALIDATION))

    dataset = Dataset(ROOT / 'data' / 'multifarm.zip')
    try:
        translations = load_translations(ROOT / 'data' / 'translations.csv')
        calibration_items = list(experiments(dataset, TEST, translations, include_ancestors=True))
        settings = calibrated_settings(calibration_items)
        settings[method] = calibration(calibration_items, method, (0.10, 0.20))
        validation_items = list(experiments(dataset, VALIDATION, translations, include_ancestors=True))
        diagnostics = list(experiments(dataset, (('confof', 'cmt'),), translations, include_ancestors=True))
        items = calibration_items + validation_items + diagnostics
        splits = {item.pair: '既有方向调参' for item in calibration_items}
        splits.update({item.pair: VALIDATION_LABEL for item in validation_items})
        splits.update({item.pair: '历史错例' for item in diagnostics})
        metrics = write_outputs(output, items, settings, translations, True, splits=splits)
        stats, cases = [], []
        for item in validation_items:
            rows, examples = analyze_changes(item, settings)
            stats.extend(rows)
            cases.extend(examples)
        csv_file(output / 'transitions.csv', list(stats[0]), stats)
        csv_file(output / 'changed_cases.csv', ('pair', 'method', 'against', 'mode', 'change', 'source_uri',
                                              'source', 'before', 'after', 'reference'), cases)
        write_report(output / 'summary.md', metrics, stats, settings, previous_results(ROOT / 'results' / 'metrics.csv'))
        result = (output / 'demo-data.js').read_text(encoding='utf-8').replace('<', r'\u003c')
        demo = (ROOT / 'demo.html').read_text(encoding='utf-8')
        (output / 'index.html').write_text(demo.replace('<script src="results/demo-data.js"></script>',
                                                      f'<script>{result}</script>'), encoding='utf-8')
    finally:
        dataset.zip.close()
    print(f'四种方法已评测，结果保存在 {output}')


if __name__ == '__main__':
    main()
