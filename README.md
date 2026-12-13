# BUAA Venue Booking · Pure-API Accelerated Edition (BH_cgyy)

## Built on two open-source repositories
1. **[ykeon46/cgyy](https://github.com/ykeon46/cgyy)** — base project: login, captcha model, payment, phone push, and the Windows adaptation.
2. **[wanghao6736/BH_CGYY](https://github.com/wanghao6736/BH_CGYY)** (MIT License) — reference for the pure-API (availability query / order submit) approach.

## Key Features
Reuses the base project's login / captcha / payment / phone push; adds:
- `fast_api.py`: a pure-HTTP API engine — request signing, `day/info` availability, click-captcha (AES-ECB), `orderPin` (AES-CBC), `order/submit`; no browser rendering.
- **Key detail: keep a 1–2.5s "human delay" between `captcha/get → captcha/check`** (otherwise `/check` passes but `/submit` returns "invalid captcha").
- Availability query / submit no longer do "full page reload + DOM table + pagination" — faster and more stable; the payment entry is produced after booking.
- Includes: a standalone `fast_api` self-test, `run_probe.bat` (read-only, no order), Windows task scripts; any fast-API failure auto-falls back to the original page flow (safe).
- See [README_fastapi.md](README_fastapi.md) for details.

## Scheduled Task (Windows Task Scheduler)
Daily auto-booking is done via **Windows Task Scheduler**:
- "Task Scheduler" → Create Task → Trigger "Daily 06:00" → Action pointing to `run_daily.bat` (set the working directory to the project dir).
- **Always use the absolute python path** (a bare `python` in the task context hits the Microsoft Store stub and does nothing).
- Optionally check "Wake the computer to run this task"; output goes to `artifacts/daily/task_run.log`.

## Quick Start (Windows)

### 0. Requirements
- Windows 10 / 11, **Python 3.10+** (tested on 3.13).
- Must run on the **campus network / school VPN** (intranet system).

### 1. Install dependencies
```bat
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-captcha.txt
python -m playwright install chromium
```

### 2. Place the captcha model
```
artifacts/Text_select_captcha/
  src/captcha.py
  model/best_v3.onnx
  model/pre_model_v7.onnx
```
(This repo already includes them; add them if missing.)

### 3. Copy and edit the config
```bat
copy artifacts\web\config.example.yaml artifacts\web\config.yaml
```
Main fields:

| Field | Meaning |
|---|---|
| `account_username` / `sso.user` / `sso.passwd` | Student ID / password (env vars recommended) |
| `venue` / `venues` | Full venue name |
| `reserve_time` | Hour(s) to book, e.g. `[16]`; multiple values require the same court free for all of them |
| `days_ahead` | `2` = day after tomorrow |
| `priority` | Preferred court numbers |
| `candidates` | Buddy candidate indexes; `[]` = no buddy |
| `phone` | Phone number |
| `daily_schedule` | `login_at / release_at / stop_at` (06:05 / 07:00 / 08:00) |
| **`fast_api`** | **`true` enables the pure-API fast path (recommended)**; `false` uses the original page flow |
| `fast_api_sites` | venue name → `venueSiteId` map (e.g. main-hall badminton = 38) |
| `fast_api_orderpin_key` / `_iv` | AES-CBC key/IV for `orderPin` (built-in defaults) |
| `max_pay_amount` | Max payment amount |

> Note: with `fast_api: true`, availability / captcha / submit all go through the pure API; **any failure auto-falls back to the original page flow** (more robust).

### 4. Credentials / WeChat push
```bat
set BUAA_SSO_USER=YOUR_STUDENT_ID
set BUAA_SSO_PASSWORD=YOUR_PASSWORD
set CGYY_NOTIFY_URL=https://sctapi.ftqq.com/YOUR_SENDKEY.send
```

### 5. Pure-API self-check (read-only, no order)
```bat
run_probe.bat
```
It prints the site info, the number of free courts per time slot, and whether the captcha recognition passes — to verify `venueSiteId`, signing and login are all correct.

### 6. Run for real
- **Manual / debug**: `run_daily_debug.bat` (visible console, uses the pure API by default).
- **Web console**: `run_web.bat` → `http://127.0.0.1:8765`.
- **Daily auto**: use Task Scheduler to call `run_daily.bat` (see "Scheduled Task" above).

### FAQ
- **`run_probe.bat` shows the wrong site**: fix the `venueSiteId` for that venue in `fast_api_sites` (try `python fast_api.py --site 38 ...` first).
- **"Invalid captcha" on submit**: the human delay was removed or too short — keep the default 1–2.5s.
- **Nothing happens at the time**: use the absolute python path in the task (a bare `python` hits the Store stub).
- **"You have an unpaid order"**: cancel the unpaid order under "My Orders" first.
- **Chinese garbling**: run in UTF-8 (scripts set `PYTHONUTF8=1`).

## Auto-Payment (Digital RMB / e-CNY)
After a successful booking the script can pay automatically with a digital RMB (e-CNY) wallet that has password-free payment enabled:
- **Direct pay (recommended, automates the cashier page):** set `direct_pay: true` and `direct_pay_wallet: '招商银行钱包'`. It opens the cashier, selects "数币钱包支付 → 招商银行钱包 → 确认", pays password-free and confirms `payStatus=2` (verified end-to-end).
- **Pure-HTTP protocol pay:** set `auto_pay: true` with an `ecny_code` (e-CNY payment code, scanned) — see [README_digital_rmb.md](README_digital_rmb.md).
Requires password-free payment + a bound bank card in your e-CNY wallet. Any failure falls back to the official payment entry (no white-grab).
## Attribution & Disclaimer
- Based on ykeon46/cgyy (credits and LICENSE retained); pure-API reference: wanghao6736/BH_CGYY (MIT).
- For personal, legitimate on-campus booking and learning only; follow school rules. Do not use it for abusive/illegal booking or resale.

## License
See [LICENSE](LICENSE).
