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

动态时间扭曲使用强度绝对差、相对时间差和非对角移动代价；轨迹给出两侧取样索引和滞后。签署要求非负滞后不超过台次上限、最大抖动不超过 45 ms、平均代价不超过 0.20。状态由有效时窗、关闭时间、cue 修订和版本签单推导。
