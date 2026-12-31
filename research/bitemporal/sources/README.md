# 公开法规原文快照

Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). 来源为英国 The National Archives 维护的 legislation.gov.uk。文件是以下网页返回的 XML 原始字节的 gzip 压缩副本，解压后按整文 SHA-256 核验，不做空白或换行归一化。仅供[原文回执](../SOURCE_RECEIPT.md)的离线研究复验。

|本地文件|官方 XML|
|---|---|
|vat-2005.xml.gz|[Value Added Tax Act 1994 第 2 条，2005-01-01](https://www.legislation.gov.uk/ukpga/1994/23/section/2/2005-01-01/data.xml)|
|vat-2020.xml.gz|[同条，2020-01-01](https://www.legislation.gov.uk/ukpga/1994/23/section/2/2020-01-01/data.xml)|
|1999-1436.xml.gz|[SI 1999/1436](https://www.legislation.gov.uk/uksi/1999/1436/made/data.xml)|
|2012-989.xml.gz|[SI 2012/989](https://www.legislation.gov.uk/uksi/2012/989/made/data.xml)|
|2020-374.xml.gz|[SI 2020/374](https://www.legislation.gov.uk/uksi/2020/374/made/data.xml)|
|2024-432.xml.gz|[SI 2024/432](https://www.legislation.gov.uk/uksi/2024/432/made/data.xml)|
|2025-401.xml.gz|[SI 2025/401](https://www.legislation.gov.uk/uksi/2025/401/made/data.xml)|
|2026-357.xml.gz|[SI 2026/357](https://www.legislation.gov.uk/uksi/2026/357/made/data.xml)|

2026-12-27 归档。复用前两轮保存的 1999、2012 和 2020 三份 SI，其余五份本轮再次取得。摘要取自已冻结的试点记录。这里的整文指对应端点返回的完整 XML，VAT 端点仅含第 2 条版本。即使文本未变，上游元数据变化也会使摘要不同，需单独复核新版本。来源不含人工独立评测问题。

## 2026-12-29 追加的首日选版样例

以下同样适用上列 OGL 署名。1982 年法定病假工资一般条例第 2 条的四个整理版本，来源均为英国官方历史 XML。归档日与原始公布日、模拟录入批次分开。详见[连续日期实验](../PROOF_RANGES.md)和[字节摘要及摘录规则](../sick_versions.py)。

|本地文件|官方 XML|
|---|---|
|1982-894-reg2-2020-03-13.xml.gz|[2020-03-13](https://www.legislation.gov.uk/uksi/1982/894/regulation/2/2020-03-13/data.xml)|
|1982-894-reg2-2020-03-17.xml.gz|[2020-03-17](https://www.legislation.gov.uk/uksi/1982/894/regulation/2/2020-03-17/data.xml)|
|1982-894-reg2-2020-03-28.xml.gz|[2020-03-28](https://www.legislation.gov.uk/uksi/1982/894/regulation/2/2020-03-28/data.xml)|
|1982-894-reg2-2020-04-06.xml.gz|[2020-04-06](https://www.legislation.gov.uk/uksi/1982/894/regulation/2/2020-04-06/data.xml)|

前三份对应首轮实验，第四份用于[同文异版核验](../RANGE_READS.md)，仅扩展后续回放。四份都是 2026-12-29 取得的整理版本，不能据此推断历史知识录入时间。

## 学徒条件析取

2026-12-29 获取英国 2015/621 第 5 条整理版本，沿用上列 OGL 署名。[投影与散列](../apprentice_text.py)只取 5(1)(b) 和 5(3)，用于[日期相关事实实验](../FACT_CALENDAR.md)。未评估其他要件或实际待遇。

|本地文件|英国官方 XML|
|---|---|
|2015-621-reg5-2024-04-01.xml.gz|[2024-04-01](https://www.legislation.gov.uk/uksi/2015/621/regulation/5/2024-04-01/data.xml)|
|2015-621-reg5-2025-04-01.xml.gz|[2025-04-01](https://www.legislation.gov.uk/uksi/2015/621/regulation/5/2025-04-01/data.xml)|

## 2026-12-30 追加的法定病假工资条例历史文本

延续上列 Open Government Licence v3.0 署名，来源为 The National Archives 维护的英国官方历史 XML。归档时点与模拟录入分开。新增三份与此前四份合成连续的半开区间，最后一版截至 2020-08-05 当日之前。取第 2(1)(c)(i) 条中指定短语，见[摘要与提取](../sick_versions.py)和[跨截止点回放](../SPARSE_RECEIPTS.md)。

|本地文件|官方 XML|
|---|---|
|1982-894-reg2-2020-04-16.xml.gz|[2020-04-16](https://www.legislation.gov.uk/uksi/1982/894/regulation/2/2020-04-16/data.xml)|
|1982-894-reg2-2020-05-28.xml.gz|[2020-05-28](https://www.legislation.gov.uk/uksi/1982/894/regulation/2/2020-05-28/data.xml)|
|1982-894-reg2-2020-07-06.xml.gz|[2020-07-06](https://www.legislation.gov.uk/uksi/1982/894/regulation/2/2020-07-06/data.xml)|
