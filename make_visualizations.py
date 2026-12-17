"""Export the MultiFarm demo and presentation figures from the saved evaluation."""

import argparse
from html import escape
import json
from pathlib import Path
from statistics import mean

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.font_manager import FontProperties, fontManager
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


ROOT = Path(__file__).resolve().parent
INK = '#18334b'
MUTED = '#496377'
GRID = '#dbe6ed'
SURFACE = '#f2f7fa'
COLORS = ('#4775a9', '#9a5900', '#08776b')
METHODS = ('仅名称', '固定混合', '保守重排')
FIGURES = (
    ('01-workflow.png', '核心用例的输入、处理与输出'),
    ('02-macro-metrics.png', '留出测试的总体指标'),
    ('03-direction-heatmap.png', '逐方向 F1 热力图'),
    ('04-case-study.png', '真实错例与父类证据'),
    ('05-equal-output.png', '同等输出量下的命中对照'),
    ('06-alignment-path.png', '中英概念的对齐关系'),
    ('07-reranking-example.png', '父类证据的加分与输出判定'),
)


def configure_font(path):
    if path is not None:
        fontManager.addfont(str(path))
        name = FontProperties(fname=str(path)).get_name()
    else:
        installed = {font.name for font in fontManager.ttflist}
        supported = ('Microsoft YaHei', 'Noto Sans CJK SC', 'Source Han Sans SC', 'PingFang SC', 'SimHei')
        name = next((family for family in supported if family in installed), None)
        if name is None:
            raise SystemExit('未找到中文绘图字体。请用 --font 指定中文字体文件。')
    plt.rcParams.update({'font.family': name, 'axes.unicode_minus': False, 'text.color': INK})


def load_results(path):
    source = path.read_text(encoding='utf-8').strip()
    prefix = 'window.MULTIFARM_RESULTS = '
    if not source.startswith(prefix) or not source.endswith(';'):
        raise ValueError(f'无法识别实验结果：{path}')
    return json.loads(source[len(prefix):-1])


def frame(title, subtitle, footer):
    fig = plt.figure(figsize=(12, 6.75), facecolor='white')
    fig.text(.055, .898, title, fontweight='bold', fontsize=25)
    fig.text(.055, .831, subtitle, fontsize=11.5, color=MUTED)
    fig.text(.055, .063, footer, fontsize=10, color=MUTED)
    return fig


def save(fig, path):
    fig.savefig(path, dpi=180, facecolor='white')
    plt.close(fig)


def comparison_case(pairs):
    for pair in pairs:
        for category in pair['categories']:
            if pair['name'] == 'confof-cn → cmt-en' and category['label'] == '程序委员会主席':
                return pair, category
    raise ValueError('当前结果中缺少程序委员会主席的课堂用例。')


def workflow(path, pair, category, test_count):
    fig = frame('从中文会议概念到英文匹配', 'MultiFarm 核心用例的输入、处理与输出',
                f'示例来自 {pair["name"]} 的错例分析。总体评估使用 {test_count} 个新留出测试方向。')
    ax = fig.add_axes([.055, .24, .89, .45])
    ax.set_axis_off()
    output = category['rankings'][2][0]['label']
    stages = (
        ('输入', '中英会议本体', f'中文类别\n{category["label"]}\n\n英文候选及双方父类'),
        ('处理', '计算候选分数', '名称相似度\n父类证据\n\n用同一候选比较三种方法'),
        ('输出', '返回首选及依据', f'保守重排首选\n{output}\n\n按参考对齐核验'),
    )
    for index, (tag, title, body) in enumerate(stages):
        left = index * .355 + .016
        card = FancyBboxPatch((left, .05), .258, .87, boxstyle='round,pad=0.012,rounding_size=.020',
                              transform=ax.transAxes, facecolor=SURFACE, edgecolor=GRID)
        ax.add_patch(card)
        ax.text(left + .022, .771, tag, transform=ax.transAxes, fontsize=12, color=COLORS[index], weight='bold')
        ax.text(left + .022, .636, title, transform=ax.transAxes, fontsize=17, weight='bold')
        ax.text(left + .022, .49, body, transform=ax.transAxes, fontsize=11.5, va='top', linespacing=1.5)
        if index < 2:
            ax.add_patch(FancyArrowPatch((left + .282, .485), (left + .337, .485), transform=ax.transAxes,
                                         arrowstyle='-|>', mutation_scale=15, color=MUTED, lw=1.4))
    save(fig, path)


def macro_metrics(path, holdout):
    count = len(holdout)
    fig = frame('三种对齐方法的总体结果', f'{count} 个新留出测试方向的宏平均，每个方向等权。',
                '数据来自 results/metrics.csv。F1 综合精确率与召回率。')
    for column, (key, label) in enumerate((('precision', '精确率'), ('recall', '召回率'), ('f1', 'F1'))):
        ax = fig.add_axes([.166 + column * .267, .275, .236, .44])
        scores = [mean(pair['metrics'][index][key] for pair in holdout) for index in range(len(METHODS))]
        rows = range(len(METHODS))
        ax.barh(rows, [1] * len(METHODS), height=.46, color=SURFACE)
        ax.barh(rows, scores, height=.46, color=COLORS)
        for row, value in enumerate(scores):
            ax.text(value + .025, row, f'{value:.3f}', va='center', fontsize=12, weight='bold')
        ax.set_xlim(0, 1.02)
        ax.set_ylim(2.55, -.55)
        ax.set_title(label, loc='left', fontsize=16, weight='bold', pad=11)
        ax.set_yticks(list(rows))
        ax.set_yticklabels(METHODS if column == 0 else ['', '', ''])
        ax.set_xticks([0, .25, .5, .75, 1])
        ax.set_xticklabels(['0', '.25', '.50', '.75', '1.00'])
        ax.tick_params(axis='both', length=0, labelsize=10, colors=MUTED)
        for spine in ax.spines.values():
            spine.set_visible(False)
    save(fig, path)


def direction_heatmap(path, holdout):
    fig = frame('各测试方向的 F1', '每格上方是 F1，下方是相对仅名称法的差值。',
                '差值为正表示 F1 上升，负值表示下降。数据来自 results/metrics.csv。')
    ax = fig.add_axes([.235, .15, .65, .59])
    scores = [[row['f1'] for row in pair['metrics']] for pair in holdout]
    changes = [[value - series[0] for value in series] for series in scores]
    extent = max(abs(value) for row in changes for value in row) or 1
    cmap = LinearSegmentedColormap.from_list('f1_delta', ['#de9b88', '#f1f4f6', '#72b9ad'])
    ax.imshow(changes, cmap=cmap, norm=TwoSlopeNorm(vmin=-extent, vcenter=0, vmax=extent), aspect='auto')
    for row, values in enumerate(scores):
        for column, value in enumerate(values):
            ax.text(column, row - .14, f'{value:.3f}', ha='center', va='center', fontsize=12, weight='bold')
            delta = changes[row][column]
            detail = '基线' if column == 0 else f'{delta:+.3f}' if delta else '0.000'
            ax.text(column, row + .20, detail, ha='center', va='center', fontsize=9, color=MUTED)
    ax.set_xticks(range(len(METHODS)))
    ax.set_xticklabels(METHODS)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(holdout)))
    ax.set_yticklabels([pair['name'] for pair in holdout])
    ax.tick_params(axis='both', colors=INK, length=0, labelsize=11, pad=8)
    ax.set_xticks([.5, 1.5], minor=True)
    ax.set_yticks([row + .5 for row in range(len(holdout) - 1)], minor=True)
    ax.grid(which='minor', color='white', linewidth=2)
    ax.tick_params(which='minor', length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    save(fig, path)


def case_study(path, pair, category):
    rankings = category['rankings']
    reference = next(item for item in rankings[0] if item['correct'])
    compared = [next((item for item in rows if item['target_uri'] == reference['target_uri']), None) for rows in rankings]
    fig = frame('真实错例中的父类证据', f'{pair["name"]}  ·  中文输入 {category["label"]}',
                '数据来自 results/matches.csv。错例解释采用同一个正确候选在三种方法下的排序分。')
    left = fig.add_axes([.055, .26, .374, .46])
    left.set_axis_off()
    left.text(0, .93, '参考匹配的父类与子类', fontsize=16, weight='bold')
    fig.text(.055, .163, '固定混合把 program committee 排在首位。保守重排恢复了正确首选。', fontsize=11.5)
    for index, (parent, child, lang) in enumerate((
        (reference['source_parent'], category['label'], '中文'),
        (reference['target_parent'], reference['label'], '英文'),
    )):
        top = .73 - index * .37
        left.text(0, top, lang + '父类', fontsize=10, color=MUTED, va='center')
        left.text(.22, top, parent or '无直接父类', fontsize=11.5, va='center',
                  bbox={'boxstyle': 'round,pad=.35', 'facecolor': SURFACE, 'edgecolor': GRID})
        left.annotate('', xy=(.248, top - .152), xytext=(.248, top - .062),
                      arrowprops={'arrowstyle': '->', 'color': MUTED, 'lw': 1.1})
        left.text(.22, top - .22, child, fontsize=11.5, va='center', weight='bold')

    ax = fig.add_axes([.53, .27, .385, .44])
    ax.set_title('正确候选的分数与名次', fontsize=16, weight='bold', loc='left', pad=11)
    ax.set_xlim(0, 1.04)
    ax.set_ylim(2.65, -.50)
    for index, item in enumerate(compared):
        ax.barh(index, 1, color=SURFACE, height=.35)
        if item is not None:
            ax.barh(index, item['score'], color=COLORS[index], height=.35)
            ax.text(item['score'] + .02, index, f"{item['score']:.3f} · 第 {item['rank']} 位", va='center', fontsize=10.5)
        else:
            ax.text(.02, index, '未进前三', va='center', fontsize=10.5)
    ax.set_yticks(range(len(METHODS)))
    ax.set_yticklabels(METHODS)
    ax.set_xticks([0, .25, .50, .75, 1])
    ax.set_xticklabels(['0', '.25', '.50', '.75', '1.00'])
    ax.tick_params(axis='both', length=0, labelsize=10, colors=MUTED)
    for spine in ax.spines.values():
        spine.set_visible(False)
    save(fig, path)


def equal_output(path, holdout):
    fig = frame('输出数量相同时的匹配表现', '每个方向输出与仅名称法相同数量的匹配，然后用参考答案核验。',
                '数值为各测试方向的匹配条数之和。数据来自 results/metrics.csv。')
    ax = fig.add_axes([.166, .26, .73, .43])
    budget = sum(pair['metrics'][0]['budget'] for pair in holdout)
    hits = [sum(pair['metrics'][index]['budget_correct'] for pair in holdout) for index in range(len(METHODS))]
    for index, hit in enumerate(hits):
        missed = budget - hit
        ax.barh(index, hit, height=.45, color=COLORS[index])
        ax.barh(index, missed, left=hit, height=.45, color=GRID)
        ax.text(hit / 2, index, f'{hit} 条命中', ha='center', va='center', color='white', fontsize=14, weight='bold')
        ax.text(hit + missed / 2, index, f'{missed} 条未命中', ha='center', va='center', fontsize=12)
    ax.set_yticks(range(len(METHODS)))
    ax.set_yticklabels(METHODS)
    ax.set_xlim(0, budget)
    ax.set_ylim(2.55, -.55)
    ticks = [round(budget * fraction / 4) for fraction in range(5)]
    ax.set_xticks(ticks)
    ax.set_xlabel('输出匹配条数', fontsize=11, color=MUTED, labelpad=9)
    ax.tick_params(axis='both', length=0, labelsize=11, colors=MUTED)
    for spine in ax.spines.values():
        spine.set_visible(False)
    save(fig, path)


def example_diagram(title, question, panel_title, boxes, edges, notes, footer):
    fig = frame(title, question, footer)
    panel = fig.add_axes([.055, .527, .89, .245])
    panel.set_axis_off()
    panel.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle='round,pad=0,rounding_size=.035',
                                   transform=panel.transAxes, facecolor='#eaf2fb', edgecolor='none'))
    panel.text(.024, .80, panel_title, transform=panel.transAxes, color=MUTED, fontsize=12)
    for index, (left, width, label, highlighted) in enumerate(boxes):
        background = '#174376' if highlighted else 'white'
        panel.add_patch(FancyBboxPatch((left, .205), width, .375,
                                       boxstyle='round,pad=0,rounding_size=.023', transform=panel.transAxes,
                                       facecolor=background, edgecolor='#174376' if highlighted else '#cddbef'))
        panel.text(left + width / 2, .393, label, ha='center', va='center', transform=panel.transAxes,
                   fontsize=11.8 if label.isascii() else 13, weight='bold',
                   color='white' if highlighted else INK, linespacing=1.23)
        if index < len(edges):
            start = left + width + .006
            stop = boxes[index + 1][0] - .006
            panel.add_patch(FancyArrowPatch((start, .394), (stop, .394), transform=panel.transAxes,
                                           arrowstyle='-|>', mutation_scale=15, linewidth=1.5, color='#356aa8'))
            panel.text((start + stop) / 2, .49, edges[index], ha='center', va='bottom',
                       transform=panel.transAxes, color=MUTED, fontsize=10)
    for index, (label, detail) in enumerate(notes):
        y = .438 - index * .108
        fig.text(.055, y, label, fontsize=14, weight='bold', va='center')
        fig.text(.235, y, detail, fontsize=12, va='center', linespacing=1.3)
        if index < len(notes) - 1:
            fig.add_artist(plt.Line2D([.055, .945], [y - .052, y - .052], transform=fig.transFigure, color=GRID))
    return fig


def alignment_path(path, pair, category):
    reference = next(item for item in category['rankings'][0] if item['correct'])
    left_parent = reference['source_parent']
    right_parent = reference['target_parent']
    right_label = reference['label']
    fixed_winner = category['rankings'][1][0]['label']
    fixed_rank = next((item['rank'] for item in category['rankings'][1] if item['correct']), None)
    rank_note = f'参考匹配排第 {fixed_rank} 位' if fixed_rank is not None else '参考匹配未进前三'
    reranked = category['rankings'][2][0]['label']
    fig = example_diagram(
        '中英概念对齐示例', f'“{category["label"]}”在英文会议本体中对应哪个概念？', '本体中的类别关系与参考对齐',
        ((.025, .137, left_parent, False),
         (.260, .168, category['label'], False),
         (.527, .179, right_label.replace(' program ', ' program\n'), True),
         (.805, .172, right_parent.replace(' program ', '\nprogram '), False)),
        ('直接子类', '参考对齐', '直接父类'),
        (('查看本体关系', '左右两套本体各有自己的父类。图中标出参与评分的直接父类。'),
         ('检查错配', f'固定混合选出 {fixed_winner}，{rank_note}。'),
         ('核对输出', f'保守重排的首选为 {reranked}，与参考对齐一致。')),
        f'MultiFarm · {pair["name"]} · 关系和排名来自 results/matches.csv。',
    )
    save(fig, path)


def reranking_example(path, pairs):
    case = next((
        (pair, category, candidate)
        for pair in pairs if pair['name'] == 'cmt-cn → conference-en'
        for category in pair['categories'] if category['label'] == '审稿意见'
        for candidate in category['rankings'][2] if candidate['correct'] and candidate['adjustment'] > 0
    ), None)
    if case is None:
        raise ValueError('当前结果中缺少审稿意见的保守重排加分用例。')
    pair, category, candidate = case
    threshold = pair['metrics'][2]['threshold']
    emitted = candidate['label'] if candidate['accepted'] else '留空'
    decision = '达到阈值' if candidate['confidence'] >= threshold else '低于阈值'
    fig = example_diagram(
        '父类证据加分示例', f'给“{category["label"]}”的候选 {candidate["label"]} 加分后，系统会输出吗？',
        '从候选打分到输出判定',
        ((.034, .229, f'名称分\n{candidate["name_score"]:.3f}', False),
         (.385, .230, f'父类相似度\n{candidate["parent_score"]:.3f}', False),
         (.736, .230, f'排序分\n{candidate["score"]:.3f}', True)),
        ('比较直接父类', f'排序分 +{candidate["adjustment"]:.3f}'),
        (('找父类证据', f'中文父类为“{candidate["source_parent"]}”，英文父类为 {candidate["target_parent"]}。'),
         ('更新排序', f'父类证据让 {candidate["label"]} 的排序分提高，该候选排第 {candidate["rank"]} 位。'),
         ('判断输出', f'输出阈值看名称分。{candidate["confidence"]:.3f} {decision} {threshold:.3f}，本例输出为{emitted}。')),
        f'MultiFarm · {pair["name"]} · 分数与输出状态来自 results/matches.csv。',
    )
    save(fig, path)


def standalone_demo(path, template, pairs):
    result_tag = '<script src="results/demo-data.js"></script>'
    source = template.read_text(encoding='utf-8')
    if source.count(result_tag) != 1:
        raise ValueError(f'未找到唯一的数据入口：{template}')
    payload = json.dumps(pairs, ensure_ascii=False).replace('<', r'\u003c')
    links = ''.join(f'<li><a href="{filename}">{escape(label)}</a></li>' for filename, label in FIGURES)
    gallery = f'<section id="figures"><h2>汇报配图</h2><ul>{links}</ul></section>'
    source = source.replace('</main>', gallery + '\n</main>', 1)
    source = source.replace('<a href="#overview">留出测试图表</a>',
                            '<a href="#overview">留出测试图表</a><a href="#figures">汇报配图</a>', 1)
    path.write_text(source.replace(result_tag, f'<script>window.MULTIFARM_RESULTS = {payload};</script>'), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, default=ROOT / 'results' / 'demo-data.js')
    parser.add_argument('--output', type=Path, default=ROOT / 'visualizations')
    parser.add_argument('--font', type=Path, help='可选中文字体文件')
    args = parser.parse_args()
    configure_font(args.font)
    pairs = load_results(args.results)
    holdout = [pair for pair in pairs if pair['split'] == '新留出测试']
    if not holdout:
        raise ValueError('实验结果中没有新留出测试。')
    pair, category = comparison_case(pairs)
    args.output.mkdir(parents=True, exist_ok=True)
    workflow(args.output / FIGURES[0][0], pair, category, len(holdout))
    macro_metrics(args.output / FIGURES[1][0], holdout)
    direction_heatmap(args.output / FIGURES[2][0], holdout)
    case_study(args.output / FIGURES[3][0], pair, category)
    equal_output(args.output / FIGURES[4][0], holdout)
    alignment_path(args.output / FIGURES[5][0], pair, category)
    reranking_example(args.output / FIGURES[6][0], pairs)
    standalone_demo(args.output / 'index.html', ROOT / 'demo.html', pairs)
    print(f'已生成离线演示和 {len(FIGURES)} 张汇报配图。')


if __name__ == '__main__':
    main()
