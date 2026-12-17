"""Generate the classroom comparison chart from saved reciprocal metrics."""

import csv
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
METHODS = (
    ('名称', '原名称基线'),
    ('名称＋固定混合', '固定混合'),
    ('旧名称＋规范化方法阈值', '原名称 · 同阈值'),
    ('规范化名称', '规范化名称'),
    ('双向竞争＋祖先证据', '双向竞争＋祖先'),
)
METRICS = (
    ('precision', 'Precision', '#1f69ab'),
    ('recall', 'Recall', '#528492'),
    ('f1', 'F1', '#183d75'),
)


def chart():
    source = ROOT / 'results' / 'reciprocal' / 'metrics.csv'
    with source.open(encoding='utf-8-sig', newline='') as stream:
        rows = [row for row in csv.DictReader(stream) if row['split'] == '已观察六方向复测']
    directions = {row['pair'] for row in rows}
    svg = ET.Element('svg', {'xmlns': 'http://www.w3.org/2000/svg', 'width': '1600',
                            'height': '900', 'viewBox': '0 0 1600 900',
                            'role': 'img', 'aria-label': '名称规范化复测结果',
                            'font-family': 'Microsoft YaHei, Noto Sans CJK SC, sans-serif'})

    def draw(tag, content=None, **attributes):
        node = ET.SubElement(svg, tag, {k.replace('_', '-'): str(v) for k, v in attributes.items()})
        node.text = content

    def label(x, y, content, size=25, fill='#183653', **attributes):
        draw('text', content, x=x, y=y, font_size=size, fill=fill, **attributes)

    draw('rect', x=0, y=0, width=1600, height=900, fill='white')
    label(66, 75, '名称规范化复测结果', 48, font_weight=700)
    label(68, 123, f'{len(directions)} 个已观察方向 · 指标按方向宏平均 · 匹配对直接加总', 25, '#526b85')
    for index, (_, name, color) in enumerate(METRICS):
        x = 355 + 307 * index
        label(x + 105, 222, name, 27, color, font_weight=700, text_anchor='middle')
    label(1320, 222, '正确 / 错误输出', 25, font_weight=700, text_anchor='middle')
    for index, (method, name) in enumerate(METHODS):
        selected = [row for row in rows if row['method'] == method]
        if {row['pair'] for row in selected} != directions or len(selected) != len(directions):
            raise ValueError(f'{method} 缺少方向或存在重复记录')
        y = 272 + 96 * index
        if index == 3:
            draw('rect', x=60, y=y-32, width=1480, height=78, rx=8, fill='#e8f2ff')
        label(80, y+16, name, 27, font_weight=700 if index == 3 else 400)
        for column, (key, _, color) in enumerate(METRICS):
            value = mean(float(row[key]) for row in selected)
            x = 355 + 307 * column
            draw('rect', x=x, y=y-8, width=210, height=28, rx=5, fill='#d8e5f1')
            draw('rect', x=x, y=y-8, width=f'{210*value:.3f}', height=28, rx=5, fill=color)
            label(x+222, y+15, f'{value:.3f}', 23)
        true = sum(int(row['tp']) for row in selected)
        false = sum(int(row['fp']) for row in selected)
        label(1320, y+16, f'{true} / {false}', 28, font_weight=700, text_anchor='middle')
    label(80, 796, '同阈值对照使用规范化名称方法的输出阈值。正确和错误输出按参考答案计数。', 25, '#526b85')
    label(80, 847, '数据来源  results/reciprocal/metrics.csv', 21, '#526b85')
    out = ROOT / 'showcase' / 'exports' / '10-reciprocal-results.svg'
    ET.ElementTree(svg).write(out, encoding='utf-8', xml_declaration=True)


if __name__ == '__main__':
    chart()
