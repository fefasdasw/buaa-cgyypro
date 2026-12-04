# BH_cgyy · 纯 API 提速版

> ## ✅ 已打通（纯 API 查空场 + 纯 API 提交，均已真实下单验证）
> - ✅ 查空场 `day/info`（主馆 siteId=38；副馆=39）
> - ✅ 点选验证码 识别 + `captcha/check`
> - ✅ 纯 API 提交 `order/submit`（真实下单成功、可取消）
> - 破解要点（实测确认）：
>   - `captchaVerification = AES-ECB(secretKey, token + "---" + 明文点选JSON)`
>   - `reservationOrderJson=[{"spaceId":"<str>","timeId":"<str>"}]`、`weekStartDate=预约日期`、`reservationType=-1`、`orderPrice=整型`
>   - `orderPin = AES-CBC(key,iv, "x,y")` 十六进制，key/iv=`c1h2i5n6g2o2k4a7` / `C2H3I4N5G2O3K1E4`
>   - ★**关键：`captcha/get` 到 `captcha/check` 之间必须间隔 1~2.5 秒（反机器人"人机延时"）**，否则 `/check` 虽 true，但 `order/submit` 会报 `250 验证码非法校验`。已在 `fast_api.solve_captcha` 内置。
> - `fast_api: true` 时：查空场、验证码、提交全走纯 API；任一步异常会自动回退到原页面流程（安全）。

本项目 = `../cgyy`（ykeon46/cgyy，Playwright 版）的完整副本 + 把**最拖时间的两个环节**改成"纯 API 直连"。
其余（登录/会话/验证码模型/付款/微信推送/网页控制台/计划任务）**均未改动**。

参考实现：`wanghao6736/BH_CGYYY`（纯 requests 分层版）。

## 改了什么

原脚本两个最慢的地方：
1. **查空场**：整页刷新 Vue SPA + 读取 DOM 表格 + 翻页；
2. **提交**：页面上点选场地/填表 + 在画布上点验证码。

本版新增 `fast_api.py`，直连签名 HTTP：

| 环节 | 原实现 | BH_cgyy 纯 API |
|---|---|---|
| 查空场 | 页面刷新 + DOM + 翻页 | `GET /api/reservation/day/info` 直接拿 JSON 排期 |
| 提交 | 页面点选 + 画布点验证码 | `POST order/info` → 点选验证码(`/api/captcha/get`+`/api/captcha/check`, AES-ECB) → `POST order/submit`（带 `captchaToken/captchaVerification/orderPin`） |

签名与协议：`sign = MD5(prefix + path + Σ排序(k+v) + "{ts} {prefix}")`（与前端逆向/参考仓库一致）。

**关键：安全回退。** `scheduled_booking.scan()` 开头先走 fast_api；只要任一步不满足（未配置站点、无验证码 solver、接口报错且未生成订单等），**自动回退到原页面流程**，所以不会比以前更差。若 API 已生成订单但后续异常，则按"防止重复下单"处理（不再页面重提）。

## 你需要填的配置（`artifacts/web/config.yaml`）

```yaml
fast_api: true                 # 打开纯 API 提速（关掉=完全退回原页面流程）
fast_api_sites:                # 场馆名 -> venueSiteId（必须填对，否则会回退页面）
  学院路校区-体育馆主馆-羽毛球: 38
  学院路校区-体育馆训练馆(副馆)-羽毛球: 39
# 可选：orderPin 的 AES-CBC 密钥（来自参考仓库 .env 的 CGYY_AES_CBC_KEY/IV；没有则不带 orderPin）
fast_api_orderpin_key: ''
fast_api_orderpin_iv: ''
# 可选：签名前缀/app-key（默认已内置逆向得到的常量）
# fast_api_prefix: ''
# fast_api_app_key: ''
```

> ⚠️ `venueSiteId` 一定要填对（主馆/副馆/沙河各不相同）。下面 `probe` 会告诉你对不对。

## 上线前自检（在校园网/VPN 下）

```powershell
cd BH_cgyy
python fast_api.py --user YOUR_STUDENT_ID --password 你的密码 --site 39 --captcha-repo artifacts\Text_select_captcha
```
输出会打印：站点信息、每个时段可约场地数、以及**验证码能否识别通过**。只读、不下单。
- 若"站点信息"跟你选的馆一致、时段结构正常 → 说明 `venueSiteId`/签名/登录都 OK；
- 若验证码那行报错 → 先解决验证码（模型/字体路径）。

## 运行

与原来完全一样（网页控制台 `run_web.bat`，或计划任务 `run_daily.bat`），无需改其它。
只有当你把 `fast_api: true` 且 `fast_api_sites` 填对时，才会走纯 API 快路径；否则自动用原页面流程。

## 未决/注意

- `orderPin` 的 AES-CBC 密钥若非空则带上；缺失时提交可能被服务端拒（届时会回退页面流程）。真正启用 API 提交前，务必先用真实账号在"释放后有空场"时验证一次。
- `venueSiteId` 需要你确认（可用 `probe` 或从网页请求 / `day/info` 的 `venueSiteId` 参数抄）。
- 抢场成功后的**付款**仍走原脚本（页面/收银台），未改。
