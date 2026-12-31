# 双时态政策证明与增量推理

任务与门禁 · [先冻结的有限语义](CONTRACT.md) · [实现与先前工作审计](AUDIT.md)

问题是已有来源规则在有效日 v、知识批次 k 下，能否在出现迟到更正、局部撤销、反证或例外变化后，保持与全量回放完全一致的证明，并减少重算量。初步假设仅针对局部更新。没有原创性或性能结论。研究目录不被 app 导入，不改数据库、向量索引、问答路径、配置和发布流程。

## 联合原型

1. 从 [RP-4 算法与边界](INCREMENTAL.md) 进入 [Indexed](incremental.py)。查询面板固定，追加按录入批次处理，失效按有效日定位。原参考解释器不导入增量实现。
2. [独立核证](CERTIFICATE.md) 检查完整证明。[证据搜索](COST_SEARCH.md) 只缩减已核验证书的展示来源，保留反证和未决义务。
3. [首轮对照与原始记录](BENCHMARK.md) 同时报告重算、延迟、峰值与退化。另有[朴素维护](NAIVE.md)、[日期过滤](DATE_FILTER.md)、[计数与 288 个保守案例](CONTROLS.md)、[外部对照](EXTERNAL.md)和[三次工资修订](POLICY_PILOT.md)。仅限研究开发自测，仍需独立复核。
4. [等量写入与步骤复用消融](SCALING.md) 比较相同重算量下的完整证明、历史读取与开销。
5. [增长、混写与长历史](MIXED.md) 检查重建边界和内存代价。[过渡与追溯条款](PUBLIC_BOUNDARIES.md) 记录知识截止过滤缺失时的证明反例。
6. [历史保留策略对照](HISTORY.md) 分离保存变化行和维护索引的开销。[成本上下界](COST_BOUND.md) 给出预算耗尽后可核验的展示成本范围。
7. [反向条件查询](DEPENDENCY.md) 对照扫描、缓存和索引。[跨文件替换与有条件撤销](LINEAGE.md) 核对新旧令引用、过渡排除与反证保留。
8. [原文回执与定位反例](SOURCE_RECEIPT.md) 在既有证明之上核验离线 XML、版本、摘录区间和跨文件脚注。
9. [离线复验包与迟到引用](SOURCE_BUNDLE.md) 区分展示来源与完整复验所需文件，并跟踪不改变裁决的原文准入变化。
10. [原文缺件与重验范围](AVAILABILITY.md) 对照局部更新、全表重建和逐请求回放，区分知识准入与外部文件恢复。
11. [展示最优性复核](RANK_PROOF.md) 以可重放分支凭据核对价格、数量与版本键排序，并检查迟到依据造成的最优性变化。
12. [分量证明与预算反例](RANK_COMPONENTS.md) 给出原证明树的精确节点下界，对照分组、跨组桥接与历史回放。
13. [跨批次展示证明复用](RANK_TRANSFER.md) 对照新增跨组义务和扩大候选，先验完整可行性，再复核可复用的下界。
14. [实际复核耗时与局部反例](TRANSFER_COST.md) 区分准备和回退代价，比较历史变化与静态联合检查。
15. [乱序录入与前驱缺口](LATE_AMENDMENTS.md) 用三份公开修订的全部录入顺序检查历史不变性、展示复用和原文复核范围。
16. [完整计数基线与批内顺序](COUNTED_PROOFS.md) 对照两种历史保留策略，检查什么时候结论缓存会漏掉依据更新。
17. [有界历史回放与成本凭据](CHECKPOINTS.md) 比较按行、按槽和分段历史，独立核验最少引用与最少字节的区别。
18. [共享原文的分包预算](BUNDLE_LIMITS.md) 对照分界调整、固定包数和总字节，复核追加请求后旧分界是否仍可保留。
19. [连续有效日上的完整证明](PROOF_RANGES.md) 检查区间内部修订、历史回放及首日选版，保留碎片更新与历史读取的负面结果。
20. [历史读取与整窗传送](RANGE_READS.md) 对照历史读写比例，复核同文异版日期、完整 XML 分包与压缩代价。
21. [日期相关事实的增量证明](FACT_CALENDAR.md) 覆盖事实补录、撤回、同值换来源、政策同步修订与英国学徒条件回放。
22. [相隔修订与有界历史复验](FACT_PATCHES.md) 检查多处小区间写入，比较完整帧、逐行引用和历史压缩字典。
23. [完整前帧字典对照](ZSTD_HISTORY.md) 在相同证明与恢复预算下复核逐行引用的存储假设，附点读成本和反例。
24. [双预算与固定深度回放](RECEIPT_LIMITS.md) 同时约束回放深度与还原证书的累计字节，分层报告点读耗时和进程内存。
25. [稀疏录入时点的历史证明](SPARSE_RECEIPTS.md) 复核七个连续公开版本、跨截止点反例与按目标计费的回放上界。
26. [分段授权与回执重建](GRANTED_RECEIPTS.md) 检查授权空档、有效日窗外事实以及重建预算迫使逐点存储的边界。
27. [可选前驱与成本证明](PREDECESSORS.md) 在最多 32 个连续截止点上检查多存中间帧是否值得。
28. [多项同时修订与条件增量](LITERAL_DELTA.md) 检查单项结论变化并集的漏报、旧步骤替换和高扇出代价。
29. [条件索引的容量与回收](LITERAL_GUARD.md) 检验缺失条件、局部修订及连续替换对全检回退和版本占用的影响。
30. [碎片化窗口的版本回收](FRAGMENT_RETIREMENT.md) 对照整窗扫描与同槽覆盖判定，区分单日及大范围修订的成本。
31. [多版本共享历史扫描](SUFFIX_RETIREMENT.md) 复核长账本中的预算回退、反证存活与修订位置效应。
32. [连续修订与整窗展示预算](WINDOW_DISPLAY.md) 复核 192 次修订、回退临界点和反证保留，区分超预算与搜索未决。
33. [授权区间内的联合展示费用](JOINT_DISPLAY.md) 核对跨截止点去重、来源更正与新增反证后的凭据失效。

## 本地复现

在仓库根目录、Python 3.12、backend/requirements-dev.lock 环境执行

```bash
PYTHONPATH=backend python research/bitemporal/replay.py
PYTHONPATH=backend python -m pytest -q research/bitemporal
```

模型文件复用 app.policy_intelligence.models.Evidence，以字符半开区间校验明文。Event.slot 是稳定政策、条款和规则键，recorded 与槽共同标识规则修订，version 标识输入文本版本。事件只绑定一个已选定片段，digest 是 UTF-8 片段摘要。PolicyRecord 的 subject 可能指被解读政策，不能当作原文 ID。当前用 AI 按公开原文显式编码的开发夹具，不从 PolicyFact 自动生成规范性规则。证据不齐时应明确 complete=False。调用者只能追加新批次，原始 Log 构造器用于可信批次集合的乱序加载，不提供持久化防篡改。为比较历史输出，调用方需保留权限、事实及范围的同版输入。

### RP-6 公开历史文本试点

[英国 Value Added Tax Act 1994 第 2(1) 条 2005-01-01 版](https://www.legislation.gov.uk/ukpga/1994/23/section/2/2005-01-01/data.xml)与[2020-01-01 版](https://www.legislation.gov.uk/ukpga/1994/23/section/2/2020-01-01/data.xml)。来源 legislation.gov.uk，Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)。2026-12-26 核对 XML 中 P2[id=section-2-1] 下 P2para 第一个 Text 的 itertext() 连缀内容，保留空格和标点。原始 XML SHA-256 分别为 dc8e66f9afeec29180d7ca6eb75783916cc179b33be3ad91063c3fdcbf27b69e 和 71237161bd153f95ebfa3638b86ea2fb6d200e05636971c04159a0cd3b857417。上游元数据可变化，需另核片段。

只检查指定日的这一行是否写明 20%。两条只覆盖各自一天，实际录入时间未知，用模拟批次 1、2 分别登记。两版明确字面值为 17.5% 和 20%。不推断交易适用税率、完整历史或跨日生效时间。探查 2011-01-03 与 2011-01-04 的同一接口都看到 20%，不以该对照定位切换日。

|有效日|只知第一版|两版均已录入|
|---|---|---|
|2005-01-01|oppose|oppose|
|2020-01-01|unknown|support|

该公开文本开发对照由 AI 编码，未经独立人工标注。合成规则、公开开发数据、独立试标和独立封存集分层，后两层尚未执行。禁止读取 Phase 6 私卷、使用公开回归题声称独立性或调参后继续使用原测试集作独立报告。

### 算法和实验协议

批量参考实现扫描所有事件，按有效日和知识截止过滤，选出每槽最新允许记录，再从原始事实重新判定全部条件，按槽排序并聚合裁决。此过程不依赖历史缓存。时间 O(N + S log S + L log(L+1))，N 为事件数，S 为可见槽数，L 为所检查条件数，另加读取用户事实的成本。辅助空间 O(S+L+事实数)。预先验证日志与哈希另计。无递归，不把最新知识反填到旧证书。

初轮测试包含独立列举的 64 个双槽符号和优先级组合、27 种联合条件、6 种输入排列、半开区间边界、跨区变更、替代证明存活、撤销、退回旧知识和证据位置错误。测试数不等于独立样本数。输出保留被阻止与未决步骤。核证器从可信账本自行检查全部正反步骤与条件，未获得独立人员验收。

RP-4 的变更范围按显式区间写入确定。区间缩短需要把不再适用的旧范围显式撤销。日期分区索引也覆盖没有旧依据的查询，避免漏掉新增反证。事实、权限或范围改变时重新建立面板。高扇出时可全量重算。若旧状态不可信，应从可信日志重放。

以下例子在固定的 2026-04-01 观察日上，检查英国修订文本是否写入 £12.21。录入第 3 批后查询旧批次，仍能核验当时的证明。不能据此计算个人应得工资。

```bash
PYTHONPATH=backend:research/bitemporal python - <<'END'
from certificate import verify
from incremental import Indexed
from policy_pilot import pilot, queries
from replay import export

panel = Indexed.replay(queries(), pilot())
for k in (2, 3, 2):
    proof = panel.proof(5, k)
    assert verify(export(proof), panel.log, queries()[5], k)
    print(proof.query.valid, k, proof.status, proof.steps[0].rule.version)
END
```

[对照实验](BENCHMARK.md) 按语义分组。全量、朴素和增量比较完整证明。ODIRAG 仅比施行状态，SQL 仅比选版，计数与 DRedMTL 仅比支持的关系投影。SAT-Graph 风格的层级检索尚未复现。若等语义强基线满足相同历史核证和成本要求，应缩小或撤销算法贡献主张。

G-R0 仍缺完整调研报告和部分原文复核。G-R1 有参考实现和四组公开试点，缺独立审查。G-R2 有开发差分、属性测试及历史回放记录，尚待交叉验证。G-R3 至 G-R5 均未通过。本目录不参与 2.0 构建或发布验收。
