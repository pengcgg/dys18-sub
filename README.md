# 抖阴系订阅源 · 自动刷新

用 GitHub Actions 定时把站点的播放地址重新采一遍，生成订阅文件，
壳里填一个固定地址就能一直用，不用手动更新。

- `out/douyin.m3u` — 标准 m3u，海阔视界 / TVBox / DIYP / OPlayer 都能吃
- `out/douyin.txt` — TVBox 直播源格式（`分组,#genre#`）
- `out/status.json` — 最近一次跑批的结果（条数、耗时、抽样检查）

---

## 为什么要定时刷新

站点的播放地址是 `/media/m3u8?url=…&exp=…&token=…`，其中：

- `exp` 是过期时间，**约 3 小时**
- `token` 是服务端签名，本地算不出来，只能每次现取

所以订阅文件不能"生成一次用一年"，得隔一段时间重建。
工作流默认 **每 2 小时**跑一次，链接始终在有效期内。

---

## 三步上线

### 1. 建个仓库

新建一个 GitHub 仓库（**建议选 Public**，见下面「额度」），
把这个文件夹里的内容全部传上去，目录结构别改：

```
.github/workflows/refresh.yml
scripts/core.py
scripts/dy_api.py
scripts/build.py
requirements.txt
out/            ← 空的也行，第一次跑会自动生成
```

> 传 `.github` 目录要对：它在仓库根目录下，不是子目录里。
> 网页上传时如果 `.github` 传不上去，用 GitHub Desktop 或者命令行 `git push`。

### 2. 开权限

仓库 → **Settings → Actions → General → Workflow permissions**
选 **Read and write permissions**，保存。

不选这个，Actions 跑完提交不了文件。

### 3. 手动跑一次

仓库 → **Actions** → 左边选「刷新订阅源」→ 右边 **Run workflow** → 绿色按钮。

第一次大约 6～10 分钟。跑完看 `out/` 目录里有没有 `douyin.m3u`。

之后它就按点自己跑了。

---

## 订阅地址

跑成功后，地址是这种格式：

```
https://raw.githubusercontent.com/你的用户名/你的仓库/main/out/douyin.m3u
```

TVBox 的直播源就填这个；海阔视界在「订阅」里加。

⚠️ `raw.githubusercontent.com` 国内经常连不上。连不上的话换镜像（这些是第三方服务，可能随时失效）：

```
https://raw.gitmirror.com/你的用户名/你的仓库/main/out/douyin.m3u
https://ghproxy.net/https://raw.githubusercontent.com/你的用户名/你的仓库/main/out/douyin.m3u
```

> 用镜像要注意缓存：部分镜像会缓存几分钟到几小时，可能拿到上一轮的旧文件。
> 优先用 raw 直连。

---

## 想改配置

打开 `.github/workflows/refresh.yml`，改 `env:` 那几行：

| 变量 | 默认 | 说明 |
|---|---|---|
| `PAGES` | `1` | 每个分类翻几页。翻 2 页条数翻倍，时间也翻倍 |
| `MELON_CATS` | `qb,jrcg,rmdg,whhl` | 吃瓜分类，逗号分隔 |
| `AV_CATS` | 全部 12 个 | AV 分类 |
| `MIN_ITEMS` | `40` | 低于这个条数就**不覆盖**线上文件 |

**吃瓜类**（`melon`）每个视频要进详情页再取一次播放接口，**2 个请求**。
**AV 类**列表页就带签名地址，**1 个请求**。
所以想省时间就多加 AV 分类、少加吃瓜分类。

分类代号表在 `scripts/dy_api.py` 的 `MELON_CATS` / `AV_CATS` 里。

### 改频率

`on.schedule.cron` 用 **UTC**，北京时间 = UTC + 8。

```yaml
- cron: '0 */2 * * *'      # 每 2 小时（默认）
```

想更勤（链接余量更大，每 1.5 小时一次）：

```yaml
- cron: '0 0,3,6,9,12,15,18,21 * * *'
- cron: '30 1,4,7,10,13,16,19,22 * * *'
```

想省额度：`0 */4 * * *`，但这样会有 1 小时左右播不了的窗口。

---

## 额度

GitHub Actions 按运行时长计费：

- **Public 仓库**：免费，不限时长
- **Private 仓库**：每月 2000 分钟免费

默认配置一次约 **6～7 分钟**，一天 12 次 ≈ 75 分钟/天 ≈ **2200 分钟/月**，
私有仓库会略微超。用 Public 就没这问题；不想公开就降到 `*/4` 或者减少分类。

另外：**仓库连续 60 天没有任何提交，GitHub 会自动停掉定时任务。**
Actions 每次跑都会提交文件，所以只要站还活着就不会触发。真停了的话，
去 Actions 页面点一次 Run workflow 就恢复了。

---

## 跑失败了怎么查

Actions → 点进某次运行 → 看日志。

几个常见的：

| 现象 | 原因 | 怎么办 |
|---|---|---|
| 日志里一堆 `429` | 站点按 IP 限流，GitHub 机房 IP 更容易中招 | 已经做了自动降速和退避。持续超时就减少分类、拉长间隔 |
| `抽样全部拉不开` + 红叉 | 站点改了签名或代理路径 | 采集规则要更新，看下面「改版了怎么办」 |
| `保留线上旧文件` | 这次采到的条数太少，保护机制拦住了 | 一般偶发，下次跑就正常；连着几次就是站挂了 |
| `git push` 报 403 | 没开写权限 | 回第 2 步 |

每次跑完，Actions 页面上都有一份运行摘要，写着条数和抽样检查结果。

---

## 改版了怎么办

站点最容易动的是两处：

1. **列表 / 详情的 HTML 结构** → 改 `scripts/dy_api.py` 里 `list_page()` 和 `detail()` 的正则
2. **混淆方式** → 改 `scripts/core.py` 的 `unpack()` / `eval_concat()`

判断改哪儿：看日志里 `抽样全部拉不开` 那条，
如果 `列表` 步就采到 0 条，是第 1 种；如果采到了但播放地址 403，是第 2 种。

---

## 本地试跑

```bash
pip install -r requirements.txt
python scripts/dy_api.py          # 自检：两类各跑一条
python scripts/build.py           # 完整生成
```

想小规模试（省得撞限流）：

```bash
MELON_CATS=qb AV_CATS=wmjf PAGES=1 python scripts/build.py
```

---

## 文件说明

| 文件 | 干什么 |
|---|---|
| `core.py` | 解站点的 JS 混淆（packer 解包 + 拼接表达式求值） |
| `dy_api.py` | 列表 / 详情 / 播放地址，带自适应限速和 429 退避 |
| `build.py` | 主入口：采集、去重、生成 m3u/txt、保护判断、抽样验证 |

---

## 已知边界

- 链接**约 3 小时**过期，壳里要每次重新拉订阅，别缓存太久
- 站点按 IP 整片限流，短时间大量请求会连续 429，采集器已经自动降速
- 站点换了签名算法，抽样检查会先红，照着「改版了怎么办」修
- 只做采集，不托管内容；片源在自己手上，怎么用自己决定
