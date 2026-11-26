# 业务模块与回归证据

AI/ML / 传统ML · 中型

## 功能模块

| 编号 | 业务模块 | 交付内容 | 核心文件 | 测试文件 |
| --- | --- | --- | --- | --- |
| M1 | `bottle_custody` | 验签、换版与隔离 | `src/oilguard/bottle_custody/contracts.py` `src/oilguard/bottle_custody/parsing.py` `src/oilguard/bottle_custody/service.py` | `tests/test_bottle_custody.py` |
| M2 | `oil_observation` | 按可见时点冻结样本和结果 | `src/oilguard/oil_observation/contracts.py` `src/oilguard/oil_observation/revisions.py` `src/oilguard/oil_observation/service.py` | `tests/test_oil_observation.py` |
| M3 | `gas_signature` | 形成训练与当班共用的领域特征 | `src/oilguard/gas_signature/contracts.py` `src/oilguard/gas_signature/indicators.py` `src/oilguard/gas_signature/service.py` | `tests/test_gas_signature.py` |
| M4 | `covariance_screen` | 估计业务结果并输出本地归因 | `src/oilguard/covariance_screen/contracts.py` `src/oilguard/covariance_screen/estimator.py` `src/oilguard/covariance_screen/service.py` | `tests/test_covariance_screen.py` |
| M5 | `lab_reference` | 逐窗校准并与历史基线比较 | `src/oilguard/lab_reference/contracts.py` `src/oilguard/lab_reference/calibration.py` `src/oilguard/lab_reference/service.py` | `tests/test_lab_reference.py` |
| M6 | `instrument_shift` | 识别缺测、未建档与分布变动 | `src/oilguard/instrument_shift/contracts.py` `src/oilguard/instrument_shift/distribution.py` `src/oilguard/instrument_shift/service.py` | `tests/test_instrument_shift.py` |
| M7 | `lab_slots` | 按业务规则锁定和分派资源 | `src/oilguard/lab_slots/contracts.py` `src/oilguard/lab_slots/domain.py` `src/oilguard/lab_slots/service.py` | `tests/test_lab_slots.py` |
| M8 | `oil_release` | 按版本发布、导出、回查与对账 | `src/oilguard/oil_release/contracts.py` `src/oilguard/oil_release/storage.py` `src/oilguard/oil_release/service.py` | `tests/test_oil_release.py` |

## 高风险边界

| 编号 | 可观察后果 | 处理位置 | 回归用例 |
| --- | --- | --- | --- |
| TRAP-14 | 同版互斥读数隔离后继续处理其他单据 | `src/oilguard/oil_observation/service.py` | `tests/test_oil_observation.py::test_exact_resends_and_conflicts` |
| TRAP-19 | 单据锁定优先于排队和默认动作 | `src/oilguard/lab_slots/service.py` | `tests/test_lab_slots.py::test_locked_cannot_book` |
| TRAP-23 | 可见日等于截止的单据属于下一个窗口 | `src/oilguard/oil_observation/service.py` | `tests/test_oil_observation.py::test_at_cut_is_future` |
| TRAP-26 | 陈旧发布请求保留已生效的派工版 | `src/oilguard/oil_release/service.py` | `tests/test_oil_release.py::test_stale_leaves_head` |
| TRAP-32 | 恒定训练轴避免除零和新偏移误放 | `src/oilguard/gas_signature/service.py` | `tests/test_gas_signature.py::test_constant_axis` |
| TRAP-42 | 未来修订绝不替换前序训练证据 | `src/oilguard/oil_observation/service.py` | `tests/test_oil_observation.py::test_late_revision_cannot_revise_past` |
| TRAP-43 | 回放没有正例时说明指标不可定义 | `src/oilguard/lab_reference/service.py` | `tests/test_lab_reference.py::test_no_positive_average_precision` |
| TRAP-44 | 未建档片区会拒识，异常流量高时禁止发布 | `src/oilguard/instrument_shift/service.py` | `tests/test_instrument_shift.py::test_unseen_blocks_when_majority` |
| TRAP-53 | 批中相邻样本不改变单条评分 | `src/oilguard/covariance_screen/service.py` | `tests/test_covariance_screen.py::test_point_invariance` |
| TRAP-54 | 账簿参数变化会改变模型摘要并重算 | `src/oilguard/covariance_screen/service.py` | `tests/test_covariance_screen.py::test_fitted_signature_tracks_source` |
| TRAP-61 | 迟到复检回报不重算原截止折的前向回放 | `src/oilguard/lab_reference/service.py` | `tests/test_lab_reference.py::test_late_retest_never_enters_earlier_forward_fold` |
| TRAP-62 | 片区证据不足或前向误差未更低时沿用统一校准 | `src/oilguard/lab_reference/service.py` | `tests/test_lab_reference.py::test_regional_calibration_only_when_supported_and_forward_better` |
| TRAP-63 | 单张阳性报告不足以抬高片区排序 | `src/oilguard/lab_reference/service.py` | `tests/test_lab_reference.py::test_single_positive_region_stays_on_unified_queue` |
| TRAP-64 | 发布版保留当时风险与校准依据 | `src/oilguard/oil_release/service.py` | `tests/test_http_and_cli.py::test_published_snapshot_keeps_risk_and_calibration_basis` |
