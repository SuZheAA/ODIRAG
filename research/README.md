# ODIRAG Phase 8 科研交接

本分支 `dev/research-phase8` 汇集双时态政策证明与增量推理、独立 R4 基线及历史实验。

## 从这里开始

- [研究索引和各轮结果](bitemporal/README.md)及[最近一次区间维护和历史复验](bitemporal/FACT_PATCHES.md)
- [独立的 R4 风险与覆盖率基线](r4/docs/research/RESEARCH_TRACK.md)保留原有相对目录。对应脚本与测试位于 r4 下。

## 隔离复验

工程主线 没有科研脚本所依赖的政策模块。offline/backend 只保留原研究所用版本的 app 初始化文件、policy_intelligence 及 R4 需要的 risk_coverage 模块。仅在复验进程中设置 Python 导入路径，避免修改生产后端。在仓库根目录使用安装了 pytest 的 Python 3.12 执行以下命令。

```sh
PYTHONPATH="$PWD/research/offline/backend:$PWD/research/bitemporal" python -B -m pytest -q -p no:cacheprovider research/bitemporal research/r4/backend/tests/unit
```

2026-12-29 初始迁移时双时态 281 项、R4 16 项均为开发自测。合成事实和模拟知识时间不能替代独立人工验收。无研究功能默认启用。分组更新在近邻与全宽修订下落后于连续包络。短历史中未观察到逐行引用在压缩字典之外的存储收益。

