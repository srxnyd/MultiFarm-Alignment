# 融合名称相似度与层级关系的中英文学术会议本体对齐

研究问题是直接父类信息能否帮助匹配不同会议本体里的等价类别。实验覆盖 MultiFarm 的中英类别，只使用可读标签和直接命名父类。

## 数据与复现

对齐脚本使用 Python 3.8 或更高版本与标准库。在 Conda `(base)` 中进入本项目文件夹即可运行。

1. `data/multifarm.zip` 是实验所用的 [OAEI 官方 MultiFarm 数据包](https://oaei.ontologymatching.org/2011.5/multifarm/dataset.zip)。脚本读取压缩包中的 `ont/cn`、`ont/en` 和 `ref/cn-en`。SHA-256 为 `f68f4daeb5d129b35fde8effdf12b2d1bfaffb649b2d7ad7bb568238ba45edd4`。
2. `data/translations.csv` 存有 Codex 根据中文标签生成并在对应评测前固定的英文译文。本轮补译了 SIGKDD 中剩余的中文标签。三种方法共用该表，翻译质量也是实验局限。需要重新导出标签时，运行 `python align.py labels`。
3. `python align.py pilot` 跑 CMT 中文版到 Conference 英文版。`python align.py run` 生成完整结果。可以传入 `--output` 指定其他目录。演示页读取默认 `results` 下的结果。
4. 双击 `demo.html`。可以用“查看错例”和“查看加分示例”打开实际案例，也可以选择本体对、中文类别和评分方法。点击英文候选查看它的父类关系和分数构成。

从 GitHub 克隆后，将步骤 1 的官方压缩包保存到 `data/multifarm.zip` 即可重跑。仓库中的离线演示和汇报图片可以直接使用。

## 课堂展示图表

在项目目录运行 `python align.py demo --label "程序委员会主席"`，现场从 MultiFarm 数据包计算 ConfOf 中文版到 CMT 英文版的候选。终端依次打印输入、三种方法的名称分和父类分、排序、输出与参考答案。需要演示加分后留空的案例时，运行 `python align.py demo --source cmt --target conference --label "审稿意见"`。

### 课堂可视化系统

双击 [showcase/index.html](showcase/index.html) 即可离线打开。分享时请保留整个 `showcase` 文件夹。本体图谱支持中英文搜索、节点拖动、画布平移、缩放与局部切换。实线表示 OWL 中命名类之间的直接子类关系。绿色和红色虚线分别表示参考答案确认的正确输出和错误输出。

“交互对齐”使用实验导出的前三候选，点击候选查看分数和真实祖先路径。课堂上可从首页直接进入“固定混合引入错误”“直接父类保守重排避免错误”和“祖父类证据触发加分”，再用“下一案例”与“课堂全屏”切换。第三个案例加分后实际输出相同。每张图支持导出 1600×900 SVG。预导出的代表图位于 `showcase/exports`。

“实验分析”可切换验证方向、既有调参方向和历史错例。指标按方向宏平均，TP/FP/FN 按配对加总，桑基图仅统计有参考的源类别，散点图使用有参考且具有两层结构分的前三候选。触发加分按源类别与方向计数。六个验证方向涉及已使用过的本体组合。两层祖先保守方法在该组的宏平均 F1 与名称基线相同。

`showcase/index.html`、`style.css`、`app.js` 和 `data.js` 共同构成离线页面。若要从存档重建数据，在仓库根目录放好 `data/multifarm.zip` 后，使用 Python 3.8 或更新版本运行 `python showcase/build.py`。脚本读取两个层级结果目录的候选快照、指标和转移 CSV，并用本体与参考文件核对候选、路径、衰减和输出计数。生成文件为 `showcase/data.js`。

### 原版可视化

双击 `visualizations/index.html` 可离线演示。通过“留出测试图表”切换 F1、精确率和召回率，点击热力图中的数值进入对应本体对。英文候选详情同时展示父类关系、分数构成和同一候选在三种方法下的名次。

`visualizations` 内的 7 张 16:9 PNG 包含流程、总体指标、逐方向结果、真实错例、同等输出量对照，以及两张示例讲解图。`06-alignment-path.png` 展示中英类别与直接父类的关系，`07-reranking-example.png` 用实测分数解释父类加分和输出阈值。需要重生成时，在可用的 Matplotlib 环境运行 `python make_visualizations.py`。如环境未能找到中文字体，用 `--font` 指定字体文件。

## 实验设计

- 名称分使用英译中文标签和英文标签的 2–4 字符 n-gram TF–IDF 余弦相似度。词表和权重按每对本体独立计算。
- 数据里字面值为 `null` 的标签按缺失处理，名称相似度为零。
- 父类分取两侧直接父类标签中分数最高的一对。固定混合使用 `(1 − 层级权重) × 名称分 + 层级权重 × 父类分`，缺少可比父类时使用名称分。
- 保守重排只考虑名称排名前三且与首选名称分相差至多 `0.05` 的候选。父类分超过 `0.60` 时，加分为 `层级权重 × (父类分 − 0.60)`，总分上限为 `1`。用重排分决定首选，用首选的名称分决定是否达到输出阈值。
- 此前已评测的六个方向用于调参。每个方法在这些方向上按宏平均 F1 选择阈值。固定混合候选权重为 `0.15、0.25、0.35`，保守重排为 `0.10、0.20`。代码先完成调参，再读取新测试组合的参考答案。
- 新测试集在跑分前固定为 **CMT–SIGKDD、Conference–ConfOf、ConfOf–IASTED、IASTED–SIGKDD**，每组分别评测两个中英语言分配方向。它们与已评测集合的原始本体组合不重叠，双方仍来自同一套会议本体。参考中的属性映射和非等价映射不进入类别评测。
- 报告三种方法的 Precision、Recall、F1，以及取消阈值后的首选命中数。同等输出量对照以每个方向中名称法的输出条数为准，按各法的输出置信分取同样数量的首选匹配。
- 《MultiFarm》论文区分同一本体和不同本体的跨语言配对。本项目选择不同本体，测量两边结构存在差异时父类信息的作用。 [MultiFarm 论文](https://oaei.ontologymatching.org/2011.5/multifarm/multifarm.pdf) · [OAEI 的任务与评测说明](https://oaei.ontologymatching.org/2025/multifarm/index.html)

## 输出

### 规范化名称与双向竞争复测

运行 `python reciprocal_eval.py`，结果写到 [results/reciprocal](results/reciprocal)。可以用 `--output` 指定其他目录。方法对译文与英文标签做分词、去常见虚词、简单复数归一和词序规范化，将规范化后的字符相似度与原名称分结合。实验另外比较了双向竞争扣分和祖先证据加分。权重、阈值用既有八方向选择，复测六方向与调参组的无序本体对分离。这六个方向此前已评测过。

六方向复测中，规范化方法将宏平均 F1 从 **0.630 提高到 0.650**，宏平均 Precision 从 **0.747 提高到 0.797**，宏平均 Recall 保持 **0.579**。错误输出由 **11** 条减到 **7** 条，正确匹配保持 **29** 条。旧名称方法使用同一数值阈值 0.85 时，宏平均 F1 为 **0.645**，有 8 条错误输出。双向竞争和祖先加分版本在这六个方向上与规范化名称方法的实际输出相同。

[summary.md](results/reciprocal/summary.md) 汇总新旧方法和阈值对照。[metrics.csv](results/reciprocal/metrics.csv) 按方向给出 P/R/F1 和 TP/FP/FN，[changed_pairs.csv](results/reciprocal/changed_pairs.csv) 列出相对原名称基线的输出变化，`candidates.csv` 保存各分数、名次和输出状态。

离线演示的“实验分析”页顶部展示本轮复测。[下载 16:9 SVG](showcase/exports/10-reciprocal-results.svg)。重新评测后运行 `python showcase/plot_reciprocal.py`，从结果 CSV 重建此图。

### 两层祖先消融

运行 `python hierarchy_eval.py`。新结果和离线演示存入 `results/hierarchy`。第四个方法在名称前三候选上比较双方的直接父类和祖父类。最短路径每多一层就乘以 `0.85`，忽略 `owl:Thing` 和无法计算名称相似度的祖先。名称分差限制、结构加分门槛和名称分输出规则与直接父类保守重排相同。

用上一版已评测的八个方向确定阈值和权重，再评测此前未跑的六个反向语言方向。它们所在的无序本体组合与本轮调参组合完全分离。上一版已经评测过这六个组合的另一语言方向。现有中英参考包的跨本体组合均已出现过。

`summary.md` 汇总 TP、FP、FN、宏平均、微平均和等量输出。`transitions.csv` 比较首选与实际输出的纠错和误判，也统计加分触发次数。`changed_cases.csv` 保留发生正确性变化的具体类别和参考答案。双击 `results/hierarchy/index.html` 可查看四种方法和实际祖先路径。

可选的权重敏感性实验使用 `python hierarchy_eval.py --adaptive-weight`，默认保存到 `results/hierarchy-adaptive`。它将最大权重乘以 `max(0, 1 − 名称分差 / 0.10)`，其中分差取名称前两名之差。

### 原实验文件

- `results/matches.csv` 包含每个类别在三个方法下的前三个候选、分数、父类证据、是否输出和参考命中。
- `results/metrics.csv` 包含每对本体的模型设置和指标。
- `results/summary.md` 包含测试宏平均、首选命中数和同等输出数量下的命中结果。
- `results/demo-data.js` 为演示页提供上述实验数据。
