# 变压器油样复检批次

电力检修试验员每日核对油样单。结合带电负荷和同日油温校正溶解气体读数，按异常模式为复检实验室留名额。优先保留同一采样瓶的复核链，过期和封签冲突转人工。
内置数据是模拟业务单据，带历史结果、迟到回报、失校与缺测等情况，供本地复盘。

## 启动与跑一班

```sh
docker compose up --build -d --wait
curl -fsS http://127.0.0.1:19280/health
docker compose exec -T app python -m oilguard.cli validate
docker compose exec -T app python -m oilguard.cli preview --budget 11 --reserve 1
docker compose exec -T app python -m oilguard.cli replay
docker compose exec -T app pytest -q -p no:cacheprovider
```

用命令行或业务 API 检查导入、模型回放、派工和归档。 [接口说明](http://127.0.0.1:19280/docs)由 OpenAPI 生成，可离线获取 `/openapi.json`。
查询 `/api/decisions?limit=5` 可快速查看当班处置，`/api/replay` 返回近窗实测对照，`/api/compare` 同时回看两个方案的处置变化和预计暴露。
`POST /api/scenario` 接收 `budget`、`reserve`、`region`、`start`、`stop`。在 `POST /api/compare` 中将两份参数分别放进 `baseline`、`proposal`。发布时把预览的摘要、版号与当时参数交给 `/api/publish`。

通过 `SOURCE_FILE` 指定自备 CSV，在隔离环境中使用 `DISPATCH_STORE` 指向独立归档目录。
`docker compose down` 停止服务，已发布记录保存在 Compose 的归档卷中。

[数据和模型契约](docs/SPEC.md) · [操作与处置流程](docs/OPERATIONS.md) · [回归索引](docs/DEPTH.md)
