"""Evaluate normalized lexical evidence and reverse competition on MultiFarm."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from pathlib import Path
import re
from statistics import mean
from typing import Optional

from align import (
    CANDIDATE_LIMIT, HIERARCHY, LINEAR, MAX_NAME_GAP, NAME, PARENT_MINIMUM, ROOT, TEST,
    Dataset, calibrated_settings, calibration, csv_file, experiments, load_translations,
    pair_name, score, tfidf,
)
from hierarchy_eval import VALIDATION

NORMALIZED = '规范化名称'
RETUNED = '旧名称＋细网格阈值'
SAME_THRESHOLD = '旧名称＋规范化方法阈值'
RECIPROCAL = '双向竞争'
STRUCTURAL = '双向竞争＋祖先证据'
DEV_LABEL = '既有八方向调参'
EVAL_LABEL = '已观察六方向复测'
THRESHOLDS = tuple(step / 20 for step in range(4, 19))
STOPWORDS = frozenset(('a', 'an', 'of', 'the', 'for', 'in', 'on', 'to'))


def normalized_label(text):
    words = re.findall(r'[a-z0-9]+', text.casefold())
    if words == ['null']:
        return ''
    tokens = []
    for word in words:
        if word in STOPWORDS:
            continue
        if len(word) > 4 and word.endswith('ies'):
            word = word[:-3] + 'y'
        elif len(word) > 3 and word.endswith('s') and not word.endswith(('ss', 'us', 'is')):
            word = word[:-1]
        tokens.append(word)
    return ' '.join(sorted(tokens))


@dataclass(frozen=True, order=True)
class Weights:
    normalized: float
    reverse: float
    ancestor: float


@dataclass(frozen=True)
class Match:
    target: str
    name: float
    normalized: float
    lexical: float
    reverse_gap: float
    ancestor: Optional[float]
    bonus: float
    confidence: float


class Evidence:
    def __init__(self, experiment, translations):
        self.experiment = experiment
        labels = {uri: normalized_label(translations[node.label])
                  for uri, node in experiment.source.items()}
        labels.update({uri: normalized_label(node.label) for uri, node in experiment.target.items()})
        vectors = tfidf(labels)
        self.options = {}
        for source, candidates in experiment.candidates.items():
            vector = vectors[source]
            self.options[source] = [
                (row, min(1.0, sum(v * vectors[row.uri].get(gram, 0) for gram, v in vector.items()))
                 if labels[source] and labels[row.uri] else 0.0)
                for row in candidates
            ]

    @lru_cache(maxsize=None)
    def lexical(self, weight):
        by_source, by_target = {}, defaultdict(float)
        for source, options in self.options.items():
            scores = []
            for row, norm in options:
                lexical = (1 - weight) * row.name + weight * norm
                scores.append((row, norm, lexical))
                by_target[row.uri] = max(by_target[row.uri], lexical)
            by_source[source] = (max(value for _, _, value in scores), scores)
        return by_source, by_target

    @lru_cache(maxsize=None)
    def ranked(self, weights):
        by_source, by_target = self.lexical(weights.normalized)
        ranked = {}
        for source, (best_source, options) in by_source.items():
            matches = []
            for row, norm, lexical in options:
                if lexical <= 0:
                    continue
                gap = by_target[row.uri] - lexical
                ancestor = row.ancestor.score if row.ancestor else None
                bonus = 0.0
                if ancestor is not None and best_source - lexical <= MAX_NAME_GAP:
                    bonus = weights.ancestor * max(0.0, ancestor - PARENT_MINIMUM)
                confidence = max(0.0, min(1.0, lexical - weights.reverse * gap + bonus))
                matches.append(Match(row.uri, row.name, norm, lexical, gap, ancestor, bonus, confidence))
            ranked[source] = sorted(
                matches, key=lambda item: (-item.confidence, -item.lexical, item.target)
            )[:CANDIDATE_LIMIT]
        return ranked

    def predict(self, weights, threshold):
        return {(uri, rows[0].target) for uri, rows in self.ranked(weights).items()
                if rows and rows[0].confidence >= threshold}


def tune(items, weights):
    """Tune on the eight development directions, preferring simpler settings in ties."""
    trials = []
    for config, threshold in product(weights, THRESHOLDS):
        macro = mean(score(item.predict(config, threshold), item.experiment.gold)['f1'] for item in items)
        trials.append((macro, -sum(vars(config).values()), threshold, config))
    _, _, threshold, config = max(trials)
    return config, threshold


def metric(split, exp, method, predicted, threshold, weights):
    result = score(predicted, exp.gold)
    return {'split': split, 'pair': pair_name(exp.pair), 'method': method, 'threshold': threshold,
            'weights': ' / '.join(map(str, weights)), **result,
            'tp': result['correct'], 'fp': result['predicted'] - result['correct'],
            'fn': result['reference'] - result['correct']}


def write_report(output, rows, configs):
    lines = ['# 规范化名称与双向竞争实验', '',
             '在既有八个方向上按宏平均 F1 选择权重和阈值。该组与六个复测方向的无序本体组合分离。'
             '六个方向已在上一版计分，属于历史复测。参考映射用于调参和计分。', '',
             '规范化名称保留内容词，做简单复数处理并按词排序。双向竞争比较同一英文候选在不同中文源类别上的名称分。'
             '若另一个中文类的名称分更高，就按分差降低当前候选的置信分。允许留空和多对一。', '',
             '|新方法|规范化权重|竞争权重|祖先权重|输出阈值|',
             '|---|---:|---:|---:|---:|']
    for method, (weights, threshold) in configs.items():
        lines.append(f'|{method}|{weights.normalized:.2f}|{weights.reverse:.2f}|{weights.ancestor:.2f}|{threshold:.2f}|')
    for split in (EVAL_LABEL, DEV_LABEL):
        lines += ['', f'## {split}', '',
                  '|方法|Precision 宏平均|Recall 宏平均|F1 宏平均|TP|FP|FN|F1 微平均|',
                  '|---|---:|---:|---:|---:|---:|---:|---:|']
        methods = dict.fromkeys(row['method'] for row in rows if row['split'] == split)
        for method in methods:
            selected = [row for row in rows if row['split'] == split and row['method'] == method]
            precision, recall, f1 = (mean(row[field] for row in selected)
                                     for field in ('precision', 'recall', 'f1'))
            tp, fp, fn = (sum(row[field] for row in selected) for field in ('tp', 'fp', 'fn'))
            lines.append(f'|{method}|{precision:.3f}|{recall:.3f}|{f1:.3f}|{tp}|{fp}|{fn}|{2*tp/(2*tp+fp+fn):.3f}|')
    lines += ['', 'metrics.csv 包含逐方向结果。changed_pairs.csv 列出相对旧名称基线新增和移除的配对。'
              'candidates.csv 保存复测中各新方法的前三候选及分数。']
    (output / 'summary.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def write_results(output, development, evaluation, legacy, configs, retuned_threshold):
    output.mkdir(parents=True, exist_ok=True)
    rows, changes, candidates = [], [], []
    for split, items in ((DEV_LABEL, development), (EVAL_LABEL, evaluation)):
        for evidence in items:
            exp = evidence.experiment
            pair = pair_name(exp.pair)
            baseline = exp.predict(NAME, *legacy[NAME])
            for method in (NAME, LINEAR, HIERARCHY):
                weight, threshold = legacy[method]
                rows.append(metric(split, exp, method, exp.predict(method, weight, threshold), threshold, (weight,)))
            for method, threshold in ((RETUNED, retuned_threshold), (SAME_THRESHOLD, configs[NORMALIZED][1])):
                rows.append(metric(split, exp, method, exp.predict(NAME, 0, threshold), threshold, (0,)))
            for method, (config, threshold) in configs.items():
                predicted = evidence.predict(config, threshold)
                rows.append(metric(split, exp, method, predicted, threshold, vars(config).values()))
                if split != EVAL_LABEL:
                    continue
                for event, pairs in (('新增输出', predicted - baseline), ('移除输出', baseline - predicted)):
                    for left, right in sorted(pairs):
                        changes.append({'pair': pair, 'method': method, 'event': event,
                                        'source_uri': left, 'target_uri': right, 'source': exp.source[left].label,
                                        'target': exp.target[right].label, 'correct': (left, right) in exp.gold})
                for uri, options in sorted(evidence.ranked(config).items()):
                    for rank, option in enumerate(options, 1):
                        key = (uri, option.target)
                        candidates.append({
                            'pair': pair, 'method': method, 'source_uri': uri, 'source': exp.source[uri].label,
                            'target_uri': option.target, 'target': exp.target[option.target].label, 'rank': rank,
                            **{field: getattr(option, field) for field in
                               ('name', 'normalized', 'lexical', 'reverse_gap', 'ancestor', 'bonus', 'confidence')},
                            'accepted': key in predicted, 'correct': key in exp.gold,
                        })
    csv_file(output / 'metrics.csv', list(rows[0]), rows)
    csv_file(output / 'changed_pairs.csv',
             ('pair', 'method', 'event', 'source_uri', 'target_uri', 'source', 'target', 'correct'), changes)
    csv_file(output / 'candidates.csv', list(candidates[0]), candidates)
    write_report(output, rows, configs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'results' / 'reciprocal')
    args = parser.parse_args()
    assert not set(map(frozenset, TEST)).intersection(map(frozenset, VALIDATION))
    translations = load_translations(ROOT / 'data' / 'translations.csv')
    dataset = Dataset(ROOT / 'data' / 'multifarm.zip')
    try:
        development = [Evidence(item, translations) for item in
                       experiments(dataset, TEST, translations, include_ancestors=True)]
        dev_experiments = [item.experiment for item in development]
        legacy = calibrated_settings(dev_experiments)
        legacy[HIERARCHY] = calibration(dev_experiments, HIERARCHY, (0.10, 0.20))
        retuned_threshold = max(THRESHOLDS, key=lambda threshold: (
            mean(score(item.predict(NAME, 0, threshold), item.gold)['f1'] for item in dev_experiments),
            threshold,
        ))
        normalization = (0.25, 0.50, 0.75, 1.0)
        competition = (0.25, 0.50, 0.75, 1.0)
        configs = {
            NORMALIZED: tune(development, (Weights(a, 0, 0) for a in normalization)),
            RECIPROCAL: tune(development, (Weights(a, b, 0) for a, b in product((0.0, *normalization), competition))),
            STRUCTURAL: tune(development, (Weights(a, b, c) for a, b, c in
                                          product((0.0, *normalization), competition, (0.10, 0.20)))),
        }
        evaluation = (Evidence(item, translations) for item in
                      experiments(dataset, VALIDATION, translations, include_ancestors=True))
        write_results(args.output, development, evaluation, legacy, configs, retuned_threshold)
    finally:
        dataset.zip.close()
    print(f'Wrote experiment to {args.output}')


if __name__ == '__main__':
    main()
