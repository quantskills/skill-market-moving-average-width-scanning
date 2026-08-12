# 市场均线宽度扫描

这是 QuantSkills 的 Community Project，由 `WesleyWu2020` 维护。项目仅用于研究与教育，不构成投资建议，也不代表 PandaData、交易所、指数编制机构或 QuantSkills 的官方背书。

## 安装

```bash
cd market-moving-average-width-scanning
python -m pip install -e .
```

默认配置位于 `config/defaults.yml`。数据网关凭证只能通过进程环境变量提供，不能作为命令行参数、配置文件、日志或输出内容。

## 命令

```bash
python scripts/scan.py daily --config config/defaults.yml --output-dir output
python scripts/scan.py backfill --start-date 2023-08-13 --end-date 2026-08-11 --output-dir output
python scripts/validate.py --offline --config-only --config config/defaults.yml
python scripts/validate.py --online --config config/defaults.yml
```

`daily` 扫描一个已完成交易日；`backfill` 扫描日期区间；`validate --offline --config-only` 在不读取生产产物时执行离线检查；`validate --offline --output PATH` 校验明确授权的发布目录；`validate --online` 校验配置和交易日历。默认回溯范围为结束于最近已完成交易日的三年，端点必须是已完成交易日。输出模式支持 `all`、`json`、`markdown`、`parquet`、`manifest`。

## 配置与环境变量

配置包括 5/20/60/120 日均线、250 个历史观测的前置百分位窗口、5/20 日变化、60 个上市交易日门槛、0.90/0.95 覆盖率门槛、0.10/0.90 状态百分位、两日确认、1% 排列容差、20 日峰值回看和 5% 峰值跌幅。网关使用的凭证环境变量由部署环境提供；本项目不在文档中硬编码凭证名，也不接受 CLI 凭证。

## 数据文件

发布结果包含 Parquet 历史表：`universe_membership`、`breadth`、`derived_indicators`、`market_states`、`index_comparison`、`pairwise_spreads`；JSON 最新状态与质量文件；Markdown 报告；以及记录 SHA-256、数据日期、规则版本和验证状态的 `MANIFEST.json`。

## 验证门与已知限制

发布前执行 schema、主键、日期覆盖、因果性、覆盖率、Parquet 重读、报告完整性和 manifest 哈希验证。低于 90% 覆盖率的结果阻断分类；90%–95% 为警告。数据可能受停牌、风险警示、IPO 历史、成员快照、源端修订、长窗口缺失和未复权价格影响。非目标包括交易执行、收益预测、择时承诺、个性化建议和替代官方数据源。

每个回答必须声明数据日期，并注明“仅供研究与教育使用，不构成投资建议”。完整公式和 schema 见 `market-moving-average-width-scanning/SKILL.md` 与 `references/`。

许可证：GPL-3.0-only，见 [LICENSE](LICENSE)。
