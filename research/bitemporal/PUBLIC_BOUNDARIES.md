# RP-6 · 过渡条款、追溯适用与知识截止点

在[既有工资修订试点](POLICY_PILOT.md)基础上加两份英国制定时原文。AI 依原文构造的封闭开发探针，事实均为模拟输入，无人工独立标注，不判断个人权益。Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).

## 取证和语义

[数据与校验代码](public_boundaries.py) 固定官方 XML 摘要、Made 日期与所列定位符。2026-12-26 实取两份 XML，摘要、定位符唯一性和八段 Text 投影均通过。每个定位符下按顺序取 Text 后代，单段拼接 itertext()，段间一个换行符。证据区间覆盖整份摘录，XML 格式标记和脚注不在投影内。文件改变即停止自动匹配，须重新审阅条款和适用边界。

|来源及定位|制定日|施行日|规则指向的日期|知识截面|
|---|---|---|---|---|
|[SI 2012/989](https://www.legislation.gov.uk/uksi/2012/989/made/data.xml) article-1、3、4|2012-03-30|2012-04-06|施行当日及连续受雇开始日分界|独立日志 0 空、1 整份录入|
|[SI 2020/374](https://www.legislation.gov.uk/uksi/2020/374/made/data.xml) regulation-1、2-1、2-2|2020-03-27|2020-03-28|第 2 条覆盖自 2020-03-13 起的相关日期|独立日志 0 空、1 整份录入|

真实获知时间未知。两个试点的批次分别模拟，不能跨日志比较。观察窗在各自施行日次日开始处截断，未推断失效时间。第一个试点问计入第 4 条排除条件后，第 3 条的两年替换是否仍适用于所给情形。施行前一日无步骤。施行当日，连续受雇若在 4 月 5 日开始，显式排除支持反方。4 月 6 日开始则正方成立。开始日未知时正反规则都待决。该范围不含其他就业法例外。

第二个试点在文件已录入后回看某个不能工作的日期，问第 2(1) 款能否据所给事实排除第 155(1) 条限制。3 月 12 日无步骤。3 月 13、27、28 日各查四组事实。与该疾病相关且期间从 13 日起的输入得到支持。期间从 12 日起或不相关均为条件阻止，相关性未知则待决。后三者均无反向规则，返回未知。第 2(3) 至 (4) 款所需相关性由外部布尔事实提供，未自动解释其定义及历史转引。此案是后制定文件明文覆盖早期日期，不主张文件于 13 日已施行，也未将其标作真实勘误。

## 去掉知识截止点的反例

[测试](test_public_boundaries.py) 固定有效日、事实和证据范围，以最后批次重算后换回请求的截止点，排除仅时间戳不同产生的表面差异。正常回放同时核对两种 RP-4 在预算 0 和 256 下的完整输出、批量结果和证书。SQL 仅复核可见槽版本。

|来源|查询与截止点组合|步骤变化|裁决变化|裁决相同但证明错误|
|---|---:|---:|---:|---:|
|过渡条款|8|3|2|1|
|追溯适用|26|12|3|9|
|三次工资修订|28|9|8|1|
|合计|62|24|13|11|

核证器拒绝全部 24 个步骤发生变化的伪造历史输出，余下 38 个与正确结果相同。比如尚未录入文件和已经录入但缺少受雇开始日都可能答未知，只有后者能出现带缺口的正反证据。工资修订的非空历史也出现同答案但来源不同。空视图对漏掉知识过滤尤其敏感，不能把这里的比例外推为实际错误率。没有正式政策有效性、原创性或统计优势结论。

从仓库根目录运行离线测试，后面的可选核验仅请求上述官方原文。

```bash
PYTHONPATH=backend python -m pytest -q research/bitemporal/test_public_boundaries.py
PYTHONPATH=backend:research/bitemporal python - <<'PY'
import subprocess
from public_boundaries import TRANSITION, RETROSPECTIVE
for source in (TRANSITION, RETROSPECTIVE):
    raw = subprocess.check_output(["curl", "-fsSL", "--max-time", "30", source.url])
    source.check_source(raw)
    print(source.instrument, "OK")
PY
```
