# 北航场馆预约 · 纯 API 加速版（BH_cgyy）

## 本项目基于两个开源仓库实现
1. **[ykeon46/cgyy](https://github.com/ykeon46/cgyy)** —— 基础项目：登录、验证码模型、付款、手机推送、Windows 适配。
2. **[wanghao6736/BH_CGYY](https://github.com/wanghao6736/BH_CGYY)**（MIT License）—— 纯 API 直连（查空场 / 提交）的实现思路参考。

## 主要特性
沿用基础项目的登录 / 验证码 / 付款 / 手机推送；并新增：
- `fast_api.py`：纯 API 直连引擎——请求签名、`day/info` 查空场、点选验证码（AES-ECB）、`orderPin`（AES-CBC）、`order/submit` 下单；不启动浏览器渲染。
- **关键细节：`captcha/get → captcha/check` 之间必须间隔 1~2.5s 的“人机延时”**（否则 `/check` 过、`/submit` 会判“验证码非法校验”）。
- 查空场 / 提交不再“整页刷新 + DOM 读表 + 翻页”，速度更快、更稳；抢场后再出付款入口。
- 附带：`fast_api` 独立自检、`run_probe.bat`（只读、不下单）、Windows 任务脚本；纯 API 任一步异常会自动回退原页面流程（安全）。
- 详细实现见 [README_fastapi.md](README_fastapi.md)。

## 定时任务（Windows 计划任务）
每日自动抢用 **Windows「任务计划程序」** 实现：
- 「任务计划程序」→ 新建任务 → 触发器「每天 06:00」→ 操作指向 `run_daily.bat`（工作目录设为项目目录）；
- **务必用 python 绝对路径**（裸 `python` 在任务上下文会命中应用商店 stub，导致“任务跑了却什么也没干”）；
- 可勾选“唤醒计算机运行此任务”；输出写到 `artifacts/daily/task_run.log`。

## 快速开始（Windows）

### 0. 环境要求
- Windows 10 / 11，**Python 3.10+**（本项目在 3.13 实测）；
- 必须在 **校园网 / 学校 VPN** 下运行（内网系统）。

### 1. 安装依赖
```bat
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-captcha.txt
python -m playwright install chromium
```

### 2. 放置验证码模型
```
artifacts/Text_select_captcha/
  src/captcha.py
  model/best_v3.onnx
  model/pre_model_v7.onnx
```
（本仓库已含；缺失请补齐。）

### 3. 复制并编辑配置
```bat
copy artifacts\web\config.example.yaml artifacts\web\config.yaml
```
主要字段：

| 字段 | 含义 |
|---|---|
| `account_username` / `sso.user` / `sso.passwd` | 学号 / 密码（建议用环境变量）|
| `venue` / `venues` | 场馆全名 |
| `reserve_time` | 想约的小时，如 `[16]`；多个=要求同场地连续全空 |
| `days_ahead` | `2`=后天 |
| `priority` | 场地号偏好 |
| `candidates` | 同伴候选序号，`[]`=不带 |
| `phone` | 手机号 |
| `daily_schedule` | 登录/开抢/截止时刻（06:05 / 07:00 / 08:00）|
| **`fast_api`** | **`true` 开启纯 API 加速（推荐）**；`false` 则用原页面流程 |
| `fast_api_sites` | 场馆名 → `venueSiteId` 映射（如主馆羽毛球=38）|
| `fast_api_orderpin_key` / `_iv` | orderPin 的 AES-CBC 密钥/IV（已内置默认值）|
| `max_pay_amount` | 单笔付款上限 |

> 说明：`fast_api: true` 时，查空场/验证码/提交都走纯 API；**任一步异常会自动回退到原页面流程**（更稳）。

### 4. 登录凭据 / 微信推送
```bat
set BUAA_SSO_USER=你的学号
set BUAA_SSO_PASSWORD=你的密码
set CGYY_NOTIFY_URL=https://sctapi.ftqq.com/你的SendKey.send
```

### 5. 纯 API 自检（只读，不下单）
```bat
run_probe.bat
```
会打印：站点信息、当天各时段可约场地数、验证码识别是否通过 —— 用来确认 `venueSiteId`、签名、登录都正常。

### 6. 正式运行
- **手动 / 调试**：`run_daily_debug.bat`（可见终端，默认走纯 API）；
- **网页控制台**：`run_web.bat` → `http://127.0.0.1:8765`；
- **每天自动**：用「任务计划程序」调用 `run_daily.bat`（见上方“定时任务”）。

### 常见问题
- **`run_probe.bat` 里站点信息不对**：改 `fast_api_sites` 里对应场馆的 `venueSiteId`（可先用 `python fast_api.py --site 38 ...` 试）。
- **提交报“验证码非法校验”**：说明人机延时被去掉或太短，保持默认 1~2.5s。
- **到点没反应**：任务里用 python 绝对路径（裸 `python` 命中商店 stub）。
- **提示“存在未支付订单”**：先去“我的订单”取消旧的未付单。
- **中文乱码**：以 UTF-8 运行（脚本已设 `PYTHONUTF8=1`）。

## 归属与声明
- 基于 ykeon46/cgyy（保留署名与 LICENSE）；纯 API 参考 wanghao6736/BH_CGYY（MIT）。
- 仅供本人在校正常预约、学习交流；请遵守学校规定，勿用于违规抢票、倒卖或任何滥用。

## License
见 [LICENSE](LICENSE)。
