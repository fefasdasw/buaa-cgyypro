# 数字人民币(e-CNY)协议化自动付款（BH_cgyy）

本文件说明如何在"纯 API 抢到场地"之后，**继续用协议自动完成付款**（`payment_auto.py`）。

## 一、原理（抢到之后）
```
order/pay(payType=13) ──> schoolPayUrl（如 https://cashier.cc-pay.cn/cashier?id=..&channel=BUAASSO）
   │  cc-pay 收银台（需 SSO 登录，或用已登录的 cashier_cookie）
   ├─ GET /transaction?id=<cashierId>                 -> 交易(goodsId, money)
   ├─ GET /api/pay_ways?payScene=wap&goodsId=..       -> 支付方式列表(normal)
   ├─ GET /transaction/pay?id=..&payWayId=..&phoneNumber=..&ecCode=..  -> 发起支付
   │        * ecCode = 数字人民币"付款码"(被扫)：商户扫你的付款码在限额内免密扣款
   └─ 轮询 order/detail 的 payStatus==2 视为已支付
```
（`payment_auto.py` 已实现上述协议调用与轮询；`fast_api.order_pay / order_detail` 提供 cgyy 侧接口。）

## 二、必须知道的"边界"（决定能否真正做到零交互）
数字人民币(e-CNY) 强制**钱包本人授权**，公开渠道**没有"免密代扣"**。所以：
- 若 cc-pay 收银台存在"数字人民币"支付方式，且你提供**有效的 e-CNY 付款码 `ecCode`** → 脚本可完成"**被扫支付**"，限额内免密（准全自动）。
- **付款码会轮换（约 1 分钟）**：想每次都自动，需能**程序化刷新付款码**（需钱包/银行授权 SDK），否则每次抢场前手动更新。**（已实测：数字人民币可"免密被扫"付款）** 便利做法：把**最新付款码**写入 config 的 `ecny_code`，或写到文件 `artifacts/web/ecny_code.txt`（脚本在 `ecny_code` 为空时自动读取），**抢场前更新这个文件即可准全自动**。
- 若有商户**"协议支付 / 免密代扣"接口 + 证书**，可在 `payment_auto.py` 的协议支付 hook 处填签名实现**真·自动扣款**（此处按你的商户协议实现）。
- 兜底（最稳）：自动生成**付款入口 / 二维码 / 微信 deeplink** + **推送** + **自动轮询到账**，最后一下由本人确认。

> 结论：脚本能自动化到"**抢到 → 自动出付款入口/被扫付款 → 自动确认到账**"；"完全不碰手机的自动扣款"取决于你是否具备可用的 e-CNY 付款码或被扫/协议支付能力。

## 三、配置（在 `artifacts/web/config.yaml` 增加，默认关闭不影响现有流程）
```yaml
auto_pay: true                 # 开启协议化付款（默认 false）
cashier_cookie: ''             # 可选：cc-pay 收银台已登录 cookie（最省事；不填则用学号密码走 SSO）
ecny_payway_name: '数字人民币'  # 收银台里"数字人民币"支付方式的名称/关键字
ecny_code: ''                  # 数字人民币付款码(被扫)，会轮换
```
> 学号密码沿用现有 `account_username` / `sso.passwd`，或环境变量 `BUAA_SSO_USER / BUAA_SSO_PASSWORD`。

## 四、自检（只读，先确认收银台/支付方式）
```bat
python payment_auto.py --school-pay-url "https://cashier.cc-pay.cn/cashier?id=<ID>&channel=BUAASSO" --user <学号> --password <密码> --probe
```
输出应能看到 transaction 与 `payways`（含是否出现"数字人民币"）。

## 五、执行（用付款码被扫）
```bat
python payment_auto.py --school-pay-url "https://cashier.cc-pay.cn/cashier?id=<ID>&channel=BUAASSO" ^
  --user <学号> --password <密码> --ec-code <数字人民币付款码> --payway 数字人民币 --phone <手机号>
```
或在 `config.yaml` 打开 `auto_pay: true`（并填 `ecny_code`）后，由 `run_daily` 抢到后**自动执行**（失败会自动回退官方付款入口）。

## 六、安全与合规
- 付款码/证书属**高敏感**，切勿提交到公开仓库（`.gitignore` 已挡 `config.yaml`）。
- 真·自动扣款涉及资金，务必小额、遵守钱包限额与学校/支付机构规定，仅限本人正常预约。
- 本仓库不内置任何他人账户/证书；`cashier_cookie`、`ecny_code`、`sso.passwd` 均需你本人填写。

## 直接免密支付（自动化收银台，推荐；与你录屏一致）
数字人民币钱包已开通"**免密支付 + 绑定银行卡**"时，可让脚本抢到后**自动打开 cc-pay 收银台并直接支付**：
点"数币钱包支付"页签 → 点"招商银行钱包" → 弹窗点"确认" → **免密直接扣款** → 自动轮询到账。
```yaml
direct_pay: true
direct_pay_wallet: '招商银行钱包'
```
- 与上面的"纯 HTTP 协议提交 `ecCode`(auto_pay)"二选一即可；`direct_pay` 更稳（用收银台页面本体的接口）。
- 自动化失败会自动回退"官方付款入口"，并截图 `artifacts/daily/pay_debug.png` 便于排查。
- 独立测试：
  ```bat
  python payment_browser.py --school-pay-url "https://cashier.cc-pay.cn/cashier?id=..&channel=BUAASSO" --wallet 招商银行钱包 --user 学号 --password 密码 --headed
  ```

> ✅ 已实测跑通：纯 API 抢场 → 浏览器自动打开收银台 → 数币钱包支付 → 招商银行钱包 → 确认 → **免密扣款成功** → `payStatus=2` 到账。

## 七、现状
- 代码框架与协议调用已实现（`payment_auto.py` + `fast_api.order_pay/order_detail` + 抢到后自动付款分支，`auto_pay` 开关，失败回退官方入口）。
- **真机验证**需在有真实订单时，用你的收银台会话/付款码测试（钱包授权无法由脚本代替）。
