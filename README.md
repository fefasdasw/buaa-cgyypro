# 北航场馆预约 · 纯 API 加速版（BH_cgyy）

> 在 [ykeon46/cgyy](https://github.com/ykeon46/cgyy) 的 **Windows 版**基础上，我把“查空场 + 提交”从浏览器页面改成了 **纯 HTTP API 直连**；纯 API 的实现思路参考 [wanghao6736/BH_CGYY](https://github.com/wanghao6736/BH_CGYY)（MIT）。
> 原作者做的是 Linux、含微信小程序等的完整项目，与本仓库的 Windows 使用无关，相关内容见文末说明。

## 本项目基于两个开源仓库实现
1. **[ykeon46/cgyy](https://github.com/ykeon46/cgyy)** —— 基础项目：登录、验证码模型、付款、手机推送、Windows 适配均沿用/来自此处。
2. **[wanghao6736/BH_CGYY](https://github.com/wanghao6736/BH_CGYY)**（MIT License）—— **纯 API 直连（查空场 / 提交）的实现思路参考**自此仓库。

## 本人做了什么（相对 cgyy 的 Windows 版）
沿用上者（cgyy Windows 版）的登录 / 验证码模型 / 付款 / **手机推送**；**新增**：
- `fast_api.py`：纯 API 直连引擎——请求签名、`day/info` 查空场、点选验证码（AES-ECB）、`orderPin`（AES-CBC）、`order/submit` 下单；不启动浏览器渲染。
- **关键细节：`captcha/get → captcha/check` 之间必须间隔 1~2.5s 的“人机延时”**（否则 `/check` 过、`/submit` 会判“验证码非法校验”）。
- 查空场 / 提交不再“整页刷新 + DOM 读表 + 翻页”，速度更快、更稳；抢场后再出付款入口。
- 附带：`fast_api.py` 独立自检、`run_probe.bat`（只读、不下单）、Windows 任务脚本；纯 API 任一步异常会自动回退原页面流程（安全）。
- 详细实现见 [README_fastapi.md](README_fastapi.md)。

## 与上游的关系
- 基础项目：[ykeon46/cgyy](https://github.com/ykeon46/cgyy)（保留署名与 LICENSE）。
- 纯 API 思路参考：[wanghao6736/BH_CGYY](https://github.com/wanghao6736/BH_CGYY)（MIT）。
- 原作者/上游的其他内容（微信小程序、Linux 部署等）非本人所做。

## 快速开始（Windows）
1. `pip install -r requirements.txt requirements-captcha.txt`
2. 放验证码模型到 `artifacts/Text_select_captcha/model/`
3. `artifacts/web/config.example.yaml` → `config.yaml`，填账号/手机；`fast_api: true` 开启纯 API
4. 自检（只读、不下单）：`run_probe.bat`
5. 正式：`run_daily_debug.bat` 或 Windows 计划任务
6. 推送：设置 `CGYY_NOTIFY_URL`（Server酱）

## 定时任务（Windows 计划任务）
Windows 没有 cron/systemd，**每日自动抢只能用「任务计划程序」实现**（替代原版 Linux 的 systemd）：
- 「任务计划程序」→ 新建任务 → 触发器「每天 06:00」→ 操作指向 `run_daily.bat`（工作目录设为项目目录）；
- **务必用 python 绝对路径**（裸 `python` 在任务上下文会命中应用商店 stub，导致“任务跑了却什么也没干”）；
- 可勾选“唤醒计算机运行此任务”；输出写在 `artifacts/daily/task_run.log`。

## 归属与声明
- 基于 ykeon46/cgyy（保留署名与 LICENSE）；纯 API 参考 wanghao6736/BH_CGYY（MIT）。
- 仅供本人在校正常预约、学习交流；请遵守学校规定，勿用于违规抢票、倒卖或任何滥用。

## License
见 [LICENSE](LICENSE)。
