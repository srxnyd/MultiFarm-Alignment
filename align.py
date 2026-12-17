"""Run a class-only Chinese–English ontology alignment experiment on MultiFarm."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass, field
from functools import lru_cache
import json
import math
from pathlib import Path
import re
from statistics import mean
from typing import Optional, Tuple
from urllib.parse import urljoin
from xml.etree import ElementTree as ET
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
OWL = '{http://www.w3.org/2002/07/owl#}'
RDF = '{http://www.w3.org/1999/02/22-rdf-syntax-ns#}'
RDFS = '{http://www.w3.org/2000/01/rdf-schema#}'
XML = '{http://www.w3.org/XML/1998/namespace}'
ALIGN = 'http://knowledgeweb.semanticweb.org/heterogeneity/alignment'
DEV = (('cmt', 'conference'), ('confof', 'sigkdd'))
DIAGNOSTIC = (('cmt', 'iasted'), ('conference', 'sigkdd'), ('confof', 'cmt'), ('iasted', 'conference'))
TEST_GROUPS = (('cmt', 'sigkdd'), ('conference', 'confof'), ('confof', 'iasted'), ('iasted', 'sigkdd'))
TEST = tuple(pair for a, b in TEST_GROUPS for pair in ((a, b), (b, a)))
METHODS = ('名称', '名称＋固定混合', '名称＋保守重排')
NAME, LINEAR, RERANK = METHODS
HIERARCHY = '名称＋两层祖先重排'
ADAPTIVE_HIERARCHY = '名称＋两层祖先自适应重排'
HIERARCHY_METHODS = (HIERARCHY, ADAPTIVE_HIERARCHY)
MAX_NAME_GAP = 0.05
PARENT_MINIMUM = 0.60
CANDIDATE_LIMIT = 3
ANCESTOR_DECAY = 0.85
ADAPTIVE_GAP_LIMIT = 0.10
OWL_THING = 'http://www.w3.org/2002/07/owl#Thing'


@dataclass(frozen=True)
class Category:
    uri: str
    label: str
    parents: Tuple[str, ...]


class Dataset:
    def __init__(self, path):
        self.zip = ZipFile(path)
        self.names = {name.lower(): name for name in self.zip.namelist()}

    def xml(self, path):
        path = path.lower()
        matches = [name for key, name in self.names.items() if key == path or key.endswith('/' + path)]
        if not matches:
            raise FileNotFoundError(f'数据包内没有 {path}')
        if len(matches) > 1:
            raise ValueError(f'数据包内有多个 {path}')
        return ET.fromstring(self.zip.read(matches[0]))

    @lru_cache(maxsize=None)
    def classes(self, name, language):
        root = self.xml(f'ont/{language}/{name}-{language}.owl')
        base = root.get(XML + 'base', '')
        categories = {}
        languages = {'zh', 'cn'} if language == 'cn' else {'en'}
        for node in root:
            node_base = urljoin(base, node.get(XML + 'base', ''))
            named_class = any(
                item.get(RDF + 'resource') == 'http://www.w3.org/2002/07/owl#Class'
                for item in node.findall(RDF + 'type')
            )
            uri = resource_id(node, node_base)
            if (node.tag != OWL + 'Class' and not named_class) or not uri:
                continue
            labels = [label for label in node.findall(RDFS + 'label') if (label.text or '').strip()]
            preferred = [label for label in labels if label.get(XML + 'lang', '').lower().split('-')[0] in languages]
            unnamed = [label for label in labels if not label.get(XML + 'lang')]
            if not (preferred or unnamed):
                continue
            label = (preferred or unnamed)[0].text.strip()
            parents = []
            for edge in node.findall(RDFS + 'subClassOf'):
                edge_base = urljoin(node_base, edge.get(XML + 'base', ''))
                target = edge.get(RDF + 'resource')
                if target:
                    parents.append(urljoin(edge_base, target))
                else:
                    nested = edge.find(OWL + 'Class')
                    if nested is not None and (parent := resource_id(nested, edge_base)):
                        parents.append(parent)
            categories[uri] = Category(uri, label, tuple(dict.fromkeys(parents)))
        if not categories:
            raise ValueError(f'{name}-{language}：未找到带标签的类别')
        return categories

    def reference(self, pair, source, target):
        try:
            root = self.xml(f'ref/cn-en/{pair[0]}-{pair[1]}-cn-en.rdf')
        except FileNotFoundError:
            root = self.xml(f'ref/cn-en/{pair[1]}-{pair[0]}-en-cn.rdf')
        gold = set()
        for namespace in (f'{{{ALIGN}}}', f'{{{ALIGN}#}}'):
            for cell in root.iter(namespace + 'Cell'):
                if cell.findtext(namespace + 'relation', '').strip() != '=':
                    continue
                left = cell.find(namespace + 'entity1').get(RDF + 'resource')
                right = cell.find(namespace + 'entity2').get(RDF + 'resource')
                if left in source and right in target:
                    gold.add((left, right))
                elif right in source and left in target:
                    gold.add((right, left))
        if not gold:
            raise ValueError(f'{pair_name(pair)}：参考文件没有可评测的类别等价关系')
        return gold


def resource_id(node, base):
    about = node.get(RDF + 'about')
    element_id = node.get(RDF + 'ID')
    if about is not None:
        return urljoin(base, about)
    return urljoin(base, '#' + element_id) if element_id else None


def ngrams(text):
    if text.casefold() == 'null':
        return Counter()
    text = ' ' + ' '.join(re.findall(r'\w+', text.casefold())) + ' '
    return Counter(text[offset:offset + size] for size in (2, 3, 4) for offset in range(len(text) - size + 1))


def tfidf(texts):
    bags = {key: ngrams(text) for key, text in texts.items()}
    frequency = Counter(gram for bag in bags.values() for gram in bag)
    idf = {gram: 1 + math.log((len(bags) + 1) / (count + 1)) for gram, count in frequency.items()}
    vectors = {}
    for key, bag in bags.items():
        values = {gram: count * idf[gram] for gram, count in bag.items()}
        norm = math.sqrt(sum(value * value for value in values.values())) or 1
        vectors[key] = {gram: value / norm for gram, value in values.items()}
    return vectors


@dataclass(frozen=True)
class AncestorEvidence:
    score: float
    similarity: float
    source_path: Tuple[str, ...]
    target_path: Tuple[str, ...]


@dataclass(frozen=True)
class Candidate:
    uri: str
    name: float
    parent: Optional[float]
    evidence: Optional[Tuple[str, str]]
    ancestor: Optional[AncestorEvidence] = None

    def score(self, weight):
        return self.name if self.parent is None else (1 - weight) * self.name + weight * self.parent


@dataclass(frozen=True)
class RankedCandidate:
    candidate: Candidate
    score: float
    confidence: float


@dataclass
class Experiment:
    pair: Tuple[str, str]
    source: dict
    target: dict
    gold: set
    candidates: dict
    rankings: dict = field(default_factory=dict, init=False, repr=False)

    def ranked(self, method, weight):
        key = (method, weight)
        if key in self.rankings:
            return self.rankings[key]
        if method == RERANK or method in HIERARCHY_METHODS:
            ranked = {}
            for uri, options in self.ranked(NAME, 0).items():
                best_name = options[0].candidate.name
                effective_weight = weight
                if method == ADAPTIVE_HIERARCHY and len(options) > 1:
                    gap = best_name - options[1].candidate.name
                    effective_weight *= max(0.0, 1 - gap / ADAPTIVE_GAP_LIMIT)
                rows = [rerank(option.candidate, best_name, effective_weight, method) for option in options]
                ranked[uri] = sorted(rows, key=rank_key)
        else:
            ranked = {}
            for uri, candidates in self.candidates.items():
                rows = []
                for candidate in candidates:
                    score = candidate.score(weight) if method == LINEAR else candidate.name
                    rows.append(RankedCandidate(candidate, score, score))
                ranked[uri] = sorted(rows, key=rank_key)[:CANDIDATE_LIMIT]
        self.rankings[key] = ranked
        return ranked

    def predict(self, method, weight, threshold):
        return {
            (uri, candidates[0].candidate.uri)
            for uri, candidates in self.ranked(method, weight).items()
            if candidates[0].confidence >= threshold
        }

    def at_budget(self, method, weight, budget):
        winners = [(uri, rows[0]) for uri, rows in self.ranked(method, weight).items()]
        winners.sort(key=lambda item: (-item[1].confidence, item[0]))
        return {(uri, winner.candidate.uri) for uri, winner in winners[:budget]}


def rank_key(row):
    return (-row.score, -row.candidate.name, row.candidate.uri)


def rerank(candidate, best_name, weight, method=RERANK):
    bonus = 0.0
    structural_score = candidate.parent
    if method in HIERARCHY_METHODS:
        structural_score = candidate.ancestor.score if candidate.ancestor else None
    if best_name - candidate.name <= MAX_NAME_GAP and structural_score is not None:
        evidence = max(0.0, structural_score - PARENT_MINIMUM)
        bonus = min(max(0.0, 1.0 - candidate.name), weight * evidence)
    # Admission still uses lexical confidence. Parent evidence can only alter the shortlist order.
    return RankedCandidate(candidate, candidate.name + bonus, candidate.name)


def ancestor_paths(category, categories):
    paths = {}
    seen = {category.uri, OWL_THING}
    frontier = [(category.uri,)]
    for _ in range(2):
        next_frontier = []
        for path in frontier:
            for ancestor in sorted(categories[path[-1]].parents):
                if ancestor in seen or ancestor not in categories:
                    continue
                seen.add(ancestor)
                route = (*path, ancestor)
                paths[ancestor] = route
                next_frontier.append(route)
        frontier = next_frontier
    return paths.values()


def strongest_ancestor(left_paths, right_paths, similarity, vectors):
    best = None
    for left in left_paths:
        for right in right_paths:
            if not vectors[left[-1]] or not vectors[right[-1]]:
                continue
            extra_steps = len(left) + len(right) - 4
            raw_score = similarity(left[-1], right[-1])
            score = raw_score * ANCESTOR_DECAY ** extra_steps
            if best is None or score > best.score:
                best = AncestorEvidence(score, raw_score, left, right)
    return best


def experiments(dataset, pairs, translations, include_ancestors=False):
    for pair in pairs:
        source = dataset.classes(pair[0], 'cn')
        target = dataset.classes(pair[1], 'en')
        missing = sorted({category.label for category in source.values()} - translations.keys())
        if missing:
            raise ValueError(f'{pair_name(pair)}：缺少 {len(missing)} 条独立译文，例如 {"、".join(missing[:5])}')
        texts = {uri: translations[category.label] for uri, category in source.items()}
        texts.update({uri: category.label for uri, category in target.items()})
        vectors = tfidf(texts)
        if include_ancestors:
            source_paths = {uri: ancestor_paths(item, source) for uri, item in source.items()}
            target_paths = {uri: ancestor_paths(item, target) for uri, item in target.items()}

        @lru_cache(maxsize=None)
        def similarity(left, right):
            return sum(value * vectors[right].get(gram, 0) for gram, value in vectors[left].items())

        candidates = {}
        for left in source.values():
            candidates[left.uri] = []
            for right in target.values():
                parent_scores = [
                    (similarity(a, b), a, b)
                    for a in left.parents if a in source
                    for b in right.parents if b in target
                ]
                evidence = max(parent_scores, default=None)
                ancestor = None
                if include_ancestors:
                    ancestor = strongest_ancestor(source_paths[left.uri], target_paths[right.uri], similarity, vectors)
                candidates[left.uri].append(Candidate(
                    right.uri, similarity(left.uri, right.uri),
                    evidence[0] if evidence else None, evidence[1:] if evidence else None, ancestor,
                ))
        yield Experiment(pair, source, target, dataset.reference(pair, source, target), candidates)


def score(predicted, gold):
    matched = len(predicted & gold)
    return {
        'predicted': len(predicted), 'reference': len(gold), 'correct': matched,
        'precision': matched / len(predicted) if predicted else 0,
        'recall': matched / len(gold), 'f1': 2 * matched / (len(predicted) + len(gold)),
    }


def calibration(development, method, weights):
    thresholds = (0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80)
    results = []
    for weight in weights:
        for threshold in thresholds:
            scores = [score(item.predict(method, weight, threshold), item.gold) for item in development]
            macro_f1 = sum(item['f1'] for item in scores) / len(scores)
            results.append((macro_f1, -weight, threshold))
    _, negative_weight, threshold = max(results)
    return -negative_weight, threshold


def calibrated_settings(development):
    return {
        NAME: calibration(development, NAME, (0.0,)),
        LINEAR: calibration(development, LINEAR, (0.15, 0.25, 0.35)),
        RERANK: calibration(development, RERANK, (0.10, 0.20)),
    }


def print_demo(experiment, label, settings):
    categories = [category for category in experiment.source.values() if category.label == label]
    if len(categories) != 1:
        raise ValueError(f'{pair_name(experiment.pair)} 中的标签「{label}」匹配到 {len(categories)} 个类别，请选择一个唯一标签。')
    category = categories[0]
    parents = [experiment.source[parent].label for parent in category.parents if parent in experiment.source]
    print(f'输入  {pair_name(experiment.pair)}  |  中文类别「{category.label}」')
    print(f'直接父类  {"、".join(parents) or "无可比父类"}')
    for method, (weight, threshold) in settings.items():
        print(f'\n{method}  |  层级权重 {weight:.2f}  |  输出阈值 {threshold:.2f}')
        rows = experiment.ranked(method, weight)[category.uri]
        for rank, row in enumerate(rows, 1):
            candidate = row.candidate
            parent = '—' if candidate.parent is None else f'{candidate.parent:.3f}'
            target_label = experiment.target[candidate.uri].label
            adjustment = round(row.score - candidate.name, 3) or 0.0
            print(f'  第 {rank} 位  {target_label}  |  名称 {candidate.name:.3f}  父类 {parent}'
                  f'  调整 {adjustment:+.3f}  排序 {row.score:.3f}')
        winner = rows[0]
        output = experiment.target[winner.candidate.uri].label if winner.confidence >= threshold else '留空'
        print(f'  输出  {output}  |  用于判定输出的分数 {winner.confidence:.3f}')
    references = [experiment.target[target].label for source, target in sorted(experiment.gold) if source == category.uri]
    print(f'\n参考答案  {"、".join(references) or "此类无参考匹配"}')


def load_translations(path):
    translations = {}
    with path.open(encoding='utf-8-sig', newline='') as file:
        for row in csv.DictReader(file):
            label, translation = row['label'].strip(), row['english'].strip()
            if not label or not translation or label in translations:
                raise ValueError(f'译文有空值或重复标签：{label!r}')
            translations[label] = translation
    return translations


def pair_name(pair):
    return f'{pair[0]}-cn → {pair[1]}-en'


def csv_file(path, fields, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def split_name(pair, full):
    if not full:
        return '试跑'
    if pair in TEST:
        return '新留出测试'
    return '开发' if pair in DEV else '错例分析'


def write_summary(path, rows):
    lines = [
        '# MultiFarm 类别对齐实验', '',
        '|划分|本体对|方法|正确/输出/参考|Precision|Recall|F1|首选命中|同等输出命中|',
        '|---|---|---|---:|---:|---:|---:|---:|---:|',
    ]
    for row in rows:
        lines.append(
            f"|{row['split']}|{row['pair']}|{row['method']}|{row['correct']}/{row['predicted']}/{row['reference']}|"
            f"{row['precision']:.3f}|{row['recall']:.3f}|{row['f1']:.3f}|"
            f"{row['top1_correct']}/{row['reference']}|{row['budget_correct']}/{row['budget']}|"
        )
    test = [row for row in rows if row['split'] == '新留出测试']
    if test:
        lines.extend([
            '', '## 新留出测试汇总', '',
            '四种此前未评测的本体组合各含两个语言方向。Precision、Recall 和 F1 为八个方向的宏平均。',
            '首选命中取消了阈值，同等输出以名称法在每个方向的输出条数为准。', '',
            '|方法|层级权重|阈值|Precision|Recall|F1|首选命中|同等输出命中|',
            '|---|---:|---:|---:|---:|---:|---:|---:|',
        ])
        for method in METHODS:
            by_method = [row for row in test if row['method'] == method]
            weight, threshold = by_method[0]['weight'], by_method[0]['threshold']
            precision, recall, f1 = [mean(row[key] for row in by_method) for key in ('precision', 'recall', 'f1')]
            totals = {key: sum(row[key] for row in by_method) for key in ('top1_correct', 'reference', 'budget_correct', 'budget')}
            lines.append(
                f"|{method}|{weight:.2f}|{threshold:.2f}|{precision:.3f}|{recall:.3f}|{f1:.3f}|"
                f"{totals['top1_correct']}/{totals['reference']}|{totals['budget_correct']}/{totals['budget']}|"
            )
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def write_outputs(output, items, settings, translations, full, *, splits=None):
    output.mkdir(parents=True, exist_ok=True)
    metric_rows, mapping_rows, demo = [], [], []
    extended = any(method in HIERARCHY_METHODS for method in settings)
    for experiment in items:
        pair = pair_name(experiment.pair)
        split = splits[experiment.pair] if splits is not None else split_name(experiment.pair, full)
        case = {'name': pair, 'split': split, 'metrics': [], 'categories': []}
        budget = len(experiment.predict(NAME, *settings[NAME]))
        for method, (weight, threshold) in settings.items():
            result = {'split': split, 'pair': pair, 'method': method, 'weight': weight, 'threshold': threshold}
            result.update(score(experiment.predict(method, weight, threshold), experiment.gold))
            if extended:
                result.update(tp=result['correct'], fp=result['predicted'] - result['correct'],
                              fn=result['reference'] - result['correct'])
            result.update({
                'top1_correct': len(experiment.predict(method, weight, 0.0) & experiment.gold),
                'budget': budget,
                'budget_correct': len(experiment.at_budget(method, weight, budget) & experiment.gold),
            })
            metric_rows.append(result)
            case['metrics'].append(result)
        for uri, category in experiment.source.items():
            answers = [experiment.target[b].label for a, b in sorted(experiment.gold) if a == uri]
            rankings = []
            for method, (weight, threshold) in settings.items():
                options = []
                for position, row in enumerate(experiment.ranked(method, weight)[uri], start=1):
                    candidate = row.candidate
                    target = experiment.target[candidate.uri]
                    accepted = position == 1 and row.confidence >= threshold
                    correct = (uri, candidate.uri) in experiment.gold
                    left_parent, right_parent = ('', '')
                    if candidate.evidence:
                        left_parent = experiment.source[candidate.evidence[0]].label
                        right_parent = experiment.target[candidate.evidence[1]].label
                    adjustment = round(row.score - candidate.name, 6)
                    options.append({
                        'rank': position, 'label': target.label, 'target_uri': target.uri,
                        'name_score': round(candidate.name, 6),
                        'parent_score': None if candidate.parent is None else round(candidate.parent, 6),
                        'score': round(row.score, 6), 'adjustment': adjustment if adjustment else abs(adjustment),
                        'confidence': round(row.confidence, 6), 'accepted': accepted, 'correct': correct,
                        'parents': [experiment.target[parent].label for parent in target.parents if parent in experiment.target],
                        'evidence': f'{left_parent} ↔ {right_parent}' if left_parent else '',
                        'source_parent': left_parent, 'target_parent': right_parent,
                    })
                    if extended:
                        ancestor = candidate.ancestor if method in HIERARCHY_METHODS else None
                        options[-1].update({
                            'ancestor_score': round(ancestor.score, 6) if ancestor else None,
                            'ancestor_similarity': round(ancestor.similarity, 6) if ancestor else None,
                            'source_path': ' → '.join(experiment.source[key].label for key in ancestor.source_path) if ancestor else '',
                            'target_path': ' → '.join(experiment.target[key].label for key in ancestor.target_path) if ancestor else '',
                            'source_depth': len(ancestor.source_path) - 1 if ancestor else None,
                            'target_depth': len(ancestor.target_path) - 1 if ancestor else None,
                        })
                    mapping_rows.append({
                        'split': split, 'pair': pair, 'method': method, 'source_uri': uri,
                        'source_label': category.label, 'source_translation': translations[category.label],
                        'reference_labels': ' | '.join(answers), **{
                            key: value for key, value in options[-1].items() if key != 'parents'
                        },
                    })
                rankings.append(options)
            case['categories'].append({
                'label': category.label, 'translation': translations[category.label], 'uri': uri,
                'parents': [experiment.source[parent].label for parent in category.parents if parent in experiment.source],
                'reference': answers, 'rankings': rankings,
            })
        demo.append(case)
    csv_file(output / 'metrics.csv', list(metric_rows[0]), metric_rows)
    csv_file(output / 'matches.csv', list(mapping_rows[0]), mapping_rows)
    (output / 'demo-data.js').write_text('window.MULTIFARM_RESULTS = ' + json.dumps(demo, ensure_ascii=False) + ';\n', encoding='utf-8')
    if not extended:
        write_summary(output / 'summary.md', metric_rows)
    return metric_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('labels', 'pilot', 'run', 'demo'))
    parser.add_argument('--dataset', type=Path, default=ROOT / 'data' / 'multifarm.zip')
    parser.add_argument('--translations', type=Path, default=ROOT / 'data' / 'translations.csv')
    parser.add_argument('--output', type=Path, default=ROOT / 'results')
    ontologies = sorted({name for pair in DEV + DIAGNOSTIC + TEST for name in pair})
    parser.add_argument('--source', choices=ontologies, default='confof', help='demo 的中文本体')
    parser.add_argument('--target', choices=ontologies, default='cmt', help='demo 的英文本体')
    parser.add_argument('--label', default='程序委员会主席', help='demo 的中文类别标签')
    args = parser.parse_args()
    try:
        dataset = Dataset(args.dataset)
    except FileNotFoundError:
        parser.exit(2, f'找不到 MultiFarm 压缩包：{args.dataset}\n')
    try:
        if args.command == 'labels':
            labels = sorted({
                category.label for name in {left for left, _ in DEV + DIAGNOSTIC + TEST}
                for category in dataset.classes(name, 'cn').values()
            })
            args.output.mkdir(parents=True, exist_ok=True)
            csv_file(args.output / 'labels.csv', ('label', 'english'), ({'label': label, 'english': ''} for label in labels))
            print(f'Exported {len(labels)} labels to {args.output / "labels.csv"}')
            return
        translations = load_translations(args.translations)
        if args.command == 'demo':
            development = list(experiments(dataset, DEV + DIAGNOSTIC, translations))
            settings = calibrated_settings(development)
            pair = (args.source, args.target)
            experiment = next((item for item in development if item.pair == pair), None)
            if experiment is None:
                experiment = next(experiments(dataset, (pair,), translations))
            try:
                print_demo(experiment, args.label, settings)
            except ValueError as error:
                parser.exit(2, f'{error}\n')
            return
        full = args.command == 'run'
        items = list(experiments(dataset, DEV + DIAGNOSTIC if full else DEV[:1], translations))
        settings = {NAME: (0.0, 0.40), LINEAR: (0.25, 0.40), RERANK: (0.10, 0.40)}
        if full:
            settings = calibrated_settings(items)
            items.extend(experiments(dataset, TEST, translations))
        write_outputs(args.output, items, settings, translations, full)
        print(f'Wrote {len(items)} pairs to {args.output}')
    finally:
        dataset.zip.close()


if __name__ == '__main__':
    main()
