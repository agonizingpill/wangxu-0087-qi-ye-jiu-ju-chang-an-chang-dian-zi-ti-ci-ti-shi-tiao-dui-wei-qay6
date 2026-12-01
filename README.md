# 启页 · 旧剧场暗场电子提词提示条对位

松廊旧剧场一位舞监和三名暗场技师使用 `第二幕提词位置校准.csv` 对照换幕信号、角色专屏和布位。看似同步的提示条可能整体滞后；临时改 cue 后旧回看易被混用；已撤载屏不能替代角色屏。启页保存值班窗口、角色物理位置、幕前序列、演员侧实际复演，并给舞监提供可比对的已签校准。所有剧情与信号为合成。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://localhost:18666/health
```

网关、API、数据库为 18666/19666/18166。五服务为 Nginx、FastAPI、DTW worker、PostgreSQL 与 Redis。接口说明见 `/openapi.json`。本地安装 requirements，设置 `DATABASE_URL`、`REDIS_URL`、`PROJECT_ID`、`JWT_SECRET`，运行 `uvicorn main:app` 和 `python -m core.queue_worker`。业务和约束在后端的 domain 与 migrations。播种有一台次、屏位和初始 cue。MIT License。

主管 `admin / admin-wangxu-demo` 安排台次和签认。技师 `operator / operator-wangxu-demo` 在值班窗里采暗场复演。观察员 `viewer / viewer-wangxu-demo` 核对 cue 修订与实际映射。登录 `/auth/login` 获取 JWT Bearer。

## 复演

1. 16:00 读取松廊第二幕 `PINE-DARK`，核对守夜者提示载屏 `SCREEN-PINE` 的左翼位置。
2. 16:15 录入 cue 灯光信号的有序毫秒与强度，并排技师本台有效时窗。
3. 16:30 在暗场实录同期角色侧提示条，检查开场前时窗或借别台次载屏均无效。
4. 16:45 得到逐点最短扭曲路径与中位滞后，延迟超过本台上限时退回。
5. 17:00 修改 cue 版次，原测序列仍可查，签入新版时拒绝。
6. 17:30 撤换屏位时重新核实角色和左翼，新录暗场测迹。
7. 17:45 独立舞监核实有效值班窗和通用形状公差后，签明 cue 及测迹版本。

### 断网补传与分片重排

暗场采样断网后，技师可把同一次复演（同一 `replay_ref`）拆成有序片段补传到 `.../replay-segments`，片段乱序到达也能接收：

- 每个片段带 1 基 `segment_no`；末段另带 `total_segments` 公布总段数，前面缺段时末段照收。
- 收到的段先落库，按段号重排。状态接口只统计从 1 开始连续收到的前缀；缺段期间用该前缀对 cue 灯光信号做一次粗粒度暂估对位（`provisional`），让信号可先对到中途。
- 原片段重试且内容一致时不重复计入（`outcome=duplicate`）；同段号内容有出入则整笔 409 拒收，已存内容不变。
- 总段数与已公布值冲突、或段号超出总段数，分别 409/422 拒收。
- 全部到齐后按段号拼回整条测迹，复用一次录全的同一套屏位、值班窗、时间戳与长度校验落库为普通 `cue_replays`；随后的对位、公差判定与签认流程和一次录全完全一致。补齐瞬间若校验不过（如屏已撤载、跨段时间戳倒挂、点数越界），末段请求整体回滚，重试即可，不会产生半成品测迹。

动态时间扭曲使用强度绝对差、相对时间差和非对角移动代价；轨迹给出两侧取样索引和滞后。签署要求非负滞后不超过台次上限、最大抖动不超过 45 ms、平均代价不超过 0.20。状态由有效时窗、关闭时间、cue 修订和版本签单推导。
