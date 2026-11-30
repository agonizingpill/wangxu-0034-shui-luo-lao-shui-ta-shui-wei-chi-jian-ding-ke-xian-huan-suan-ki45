# 水落 · 老水塔水位尺检定刻线换算

石岗水厂的老式站塔保留一处仅供复读的观察尺。交班人员过去靠印刷换算表抄记，换尺后仍常塞入老表、视差仍然可以入账、标杆端点外的估算也缺少说明。本服务根据记录的标准标杆水位建立曲线，管理旧尺退场、新尺封签，要求两名现场读者分别抄尺才发值班水位。数据是合成演示。

| 身份 | 业务 |
|---|---|
| admin | 入库实物尺、录标准标杆、换装封签和确认复读交接 |
| operator | 提交校准、开现场抄录板、记本人读数 |
| viewer | 查看刻度尺、校准回执和交接记录 |

## 一班操作

1. 08:00 取观察塔 `SHG-T01` 的新尺 `SHG-A` 和标杆记录。
2. 08:05 查看 0 至 500 刻度的六个参考点，确认覆盖 250 至 3000 mm。
3. 08:10 提交 `SHG-A` 的校准作业，等待生成各刻线区间的多项式。
4. 08:13 主管装好尺并写封签号，观察塔的现役唯一归属变为新尺。
5. 08:17 值班员新开 `SLATE-AM`，在尺 247.0 刻登记一条人工尺档。
6. 08:20 第二读者抄为 250.0，换算相差超过 8 mm，交接拒绝。
7. 08:22 第二读者复看刻线，登记 247.5 的新签条，保留早一条记录。
8. 08:26 两独立读者差距合格，主管签发物理水位并封存交接。
9. 若后续换 `SHG-B`，仍未签的旧尺记录不得补签，两尺历史和已签交接仍可查询。

## 标杆勘误与曲线重算

现役尺的标杆高度抄错时，admin 按刻度提交勘误，系统替换该点并把尺置于勘误挂起（`hold_errata` 记勘误序号），每次勘误在 `rod_errata` 留痕（原值、新值、依据、操作人）。

- 挂起期间暂停交接签发：`POST /field-visits/{code}/handoff` 返回 409，即使两名读者最新签条已经合格。
- 重算期间照收刻度抄录：`POST /field-visits/{code}/readings` 仍可写入。尚无匹配新标杆的曲线时签条只存刻度、换算留空；曲线检定通过后按当前曲线即时换算，并把所用校准作业钉在签条上。
- 现役尺可直接 `POST /gauge-strips/{code}/calibration` 重算，失败可再次提交；worker 在作业成功后按曲线指纹与当前标杆数据核对，一致才解除挂起。
- 连续两次勘误、校准乱序完成时，只有指纹匹配最新勘误标杆数据的曲线能解挂；较早勘误的曲线即使后完成也保持挂起。
- 恢复签发前，两名读者各自最新的签条都按当前曲线重新换算并再核对 8 mm 读差。
- 已签交接封存原值，不受后续勘误影响；`GET /field-visits/{code}/review` 用签条钉住的原校准曲线和原刻度复核，返回逐条重算值、均值及与存档值是否一致。
- 待装尺（staged）的标杆点仍按原规则只增不改，换装时仍校验校准指纹新鲜度。

seed 预置观察塔、两把待安装尺和两组标杆数据。实际现场动作使用 API。

## 运行

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

用 `docker compose port gateway 80` 获取地址。连通和字段分别查 `GET /health` 与 `GET /openapi.json`。调用 `POST /auth/login` 提交 `username`、`password` 获取令牌，后续用 Bearer Token。演示账号为 `admin`、`operator`、`viewer`，密码分别为 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

查 `GET /towers/SHG-T01/strips`。依次通过 `POST /gauge-strips/{code}/calibration`、`GET /jobs/{id}`、`POST /gauge-strips/{code}/exchange` 确定安装。 `POST /towers/{code}/field-visits` 开观察板，经两条 `POST /field-visits/{code}/readings` 后管理员调用 `/handoff`。现役尺标杆抄错走 `POST /gauge-strips/{code}/errata` 勘误，再校准解挂；已签板用 `GET /field-visits/{code}/review` 按原曲线复核。

| 技术 | 用途 |
|---|---|
| Python 3.12 / FastAPI | 设备、测量和复读交接 |
| SciPy / NumPy | 单调三次分段插值 |
| PostgreSQL | 观察塔、尺、标杆点、任务和交接 |
| Redis | worker 心跳 |
| Nginx | API 网关 |
| Compose | 五服务启动及健康检查 |

`.env.example` 含端口、PostgreSQL、JWT 和 demo 开关。初次 seed 可设置 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`。用 `SEED_DEMO=false` 停止自动样例。可进入 `backend/` 安装 `requirements.txt` 后，用 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID` 启动 `uvicorn main:app` 和 `python -m core.queue_worker`。

## 项目和算法

PCHIP 用参考刻度点的单调差商决定节点斜率，再在相邻节点之间构造三次 Hermite 多项式，避免高阶全局拟合过冲。输入须至少五点、液位严格递增且覆盖整塔操作范围。worker 保存每段系数和输入 SHA-256，换装时复验摘要。读取按刻度查找对应弧段，拒绝两端外推；交接计算两个已转换水位的均值并限制差值在 8 mm 以内。

`backend/domain/` 包含塔尺、标杆、换装、现场和交接，`backend/migrations/` 是实体，`backend/core/` 是账户与作业。实物尺状态枚举见 `domain/contracts.py` 和迁移 010；勘误挂起与签条校准钉见迁移 040。MIT License，见 [LICENSE](LICENSE)。

## 离线测试

沙箱无 PostgreSQL 服务端时，`backend/tests/fakedb.py` 用内存表执行领域模块发出的真实 SQL（含真实 PCHIP 计算）：

```sh
cd backend && python -m pytest tests/
```

覆盖基线交接、读差拒收、勘误挂起与解挂、连续勘误下乱序校准只有最新曲线生效、失败重试、已签交接按原曲线复核等场景。
