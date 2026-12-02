# -*- coding: utf-8 -*-
"""抖阴系采集器：列表 / 详情 / 播放地址

在 GitHub Actions 上跑要注意两点：
1. 站点按 IP 整片限流，机房 IP 比家用 IP 更容易撞 429
2. 所以间隔不能写死，要能自己降速、自己退避
"""
import os, re, time, json, random, requests
from core import unpack, render_write, grab

DOMAINS = [d for d in os.environ.get(
    "DYS_DOMAINS",
    "https://dys18.com,https://y3362.nivumero.cc,https://8rhq.gfwpbqds.cc"
).split(",") if d.strip()]

UA = ("Mozilla/5.0 (Linux; Android 13; 22127RK46C) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")

S = requests.Session()
S.headers.update({"User-Agent": UA})
BASE = None

MELON_CATS = [("qb", "黑料吃瓜"), ("jrcg", "今日吃瓜"), ("cgxw", "吃瓜新闻"),
              ("hwcg", "海外吃瓜"), ("rmdg", "热门大瓜"), ("whhl", "网红黑料"),
              ("mxhl", "明星黑料"), ("whhj", "网黄合集"), ("mrds", "每日大赛"),
              ("lldd", "伦理道德"), ("fcsn", "反差骚女"), ("thtp", "探花偷拍"),
              ("xsxy", "学生校园"), ("ldgb", "领导干部"), ("czdj", "寸止调教"),
              ("aidj", "Ai短剧"), ("sjbkh", "世界杯狂欢")]

AV_CATS = [("wmjf", "无码解放"), ("zwzm", "中文字幕"), ("nthy", "女同偷欢"),
           ("dstp", "盗摄偷拍"), ("zjkp", "直接开啪"), ("lrqb", "凌辱強暴"),
           ("zndj", "主奴調教"), ("zfyh", "制服誘惑"), ("nysj", "男友視角"),
           ("swmt", "丝袜美腿"), ("jsjq", "角色剧情"), ("dpqj", "多P群交")]

# ---------------------------------------------------------------- 限速器
class Throttle:
    """自适应节流：撞一次 429 就整体降速，别一条道撞到底"""

    def __init__(self, base=1.6, max_delay=12.0):
        self.base = base
        self.cur = base
        self.max_delay = max_delay
        self.hits_429 = 0
        self._last = 0.0

    def wait(self):
        gap = self.cur + random.uniform(0, 0.35)
        sleep = gap - (time.time() - self._last)
        if sleep > 0:
            time.sleep(sleep)
        self._last = time.time()

    def hit_429(self):
        self.hits_429 += 1
        self.cur = min(self.max_delay, max(self.cur * 1.6, self.cur + 0.8))

    def ok(self):
        # 顺利的时候慢慢把速度还回去，但不低于基准
        if self.cur > self.base:
            self.cur = max(self.base, self.cur * 0.97)


TH = Throttle(base=float(os.environ.get("DYS_DELAY", "1.6")))

STATS = {"requests": 0, "r429": 0, "errors": 0}


# ---------------------------------------------------------------- 基础请求
def get(url, headers=None, tries=4):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    last = None
    for t in range(tries):
        TH.wait()
        try:
            r = S.get(url, timeout=30, headers=h)
            STATS["requests"] += 1
            if r.status_code == 429:
                STATS["r429"] += 1
                TH.hit_429()
                # 429 单独处理：等比拉长等待
                time.sleep(min(90, 20 * (t + 1)) + random.uniform(0, 5))
                last = r
                continue
            if r.status_code in (500, 502, 503, 504):
                time.sleep(4 * (t + 1))
                last = r
                continue
            TH.ok()
            return r
        except Exception:
            STATS["errors"] += 1
            time.sleep(1.5 * (t + 1))
    return last if isinstance(last, requests.Response) else None


def pick_domain():
    global BASE
    if BASE:
        return BASE
    for d in DOMAINS:
        try:
            r = S.get(d + "/melon/qb/latest", timeout=15,
                      headers={"User-Agent": UA})
            if r.status_code == 200 and "/melon/detail/" in r.text:
                BASE = d
                return d
        except Exception:
            pass
    BASE = DOMAINS[0]
    return BASE


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


# ---------------------------------------------------------------- 列表
def list_page(kind, code, page=1):
    base = pick_domain()
    if kind == "av":
        url = f"{base}/av/theme/{code}/latest-updates"
    else:
        url = f"{base}/melon/{code}/latest"
    if page > 1:
        url += f"/{page}"

    r = get(url)
    h = r.text if r is not None else ""
    out = []

    if kind == "av":
        for li in re.findall(r"<li[^>]*>(.*?)</li>", h, re.S):
            if "/av/detail/" not in li:
                continue
            vid = re.search(r"/av/detail/(\d+)", li)
            if not vid:
                continue
            ttl = re.search(r"<h3>(.*?)</h3>", li, re.S)
            pic = re.search(r'data-src="([^"]+)"', li)
            dur = re.search(r">(\d{1,2}:\d{2}:\d{2})<", li)
            ply = re.search(r'data-url="(/media/m3u8\?[^"]+)"', li)
            if ply:
                # 列表页就带签名地址，省一次详情请求
                ply = base + ply.group(1).replace("&amp;", "&")
            out.append({
                "id": vid.group(1),
                "title": clean(ttl.group(1)) if ttl else vid.group(1),
                "pic": pic.group(1) if pic else "",
                "dur": dur.group(1) if dur else "",
                "play": ply or "",
                "kind": "av",
            })
    else:
        for vid, rest in re.findall(r'<a href="/melon/detail/(\d+)"(.*?)</a>', h, re.S):
            ttl = (re.search(r'post-item-title">(.*?)<div class="wrap"', rest, re.S)
                   or re.search(r'post-item-title">(.*?)</h2>', rest, re.S))
            if not ttl:
                continue
            pic = re.search(r'data-src="([^"]+)"', rest)
            dt = re.search(r"<span>(\d{4}-\d{2}-\d{2})", rest)
            out.append({
                "id": vid,
                "title": clean(ttl.group(1)),
                "pic": pic.group(1) if pic else "",
                "date": dt.group(1) if dt else "",
                "kind": "melon",
            })

    seen, res = set(), []
    for it in out:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        res.append(it)
    return res


# ---------------------------------------------------------------- 详情
def detail(kind, vid):
    base = pick_domain()
    seg = "av" if kind == "av" else "melon"
    r = get(f"{base}/{seg}/detail/{vid}")
    h = r.text if r is not None else ""

    ttl = re.search(r'og:title" content="([^"]+)"', h)
    info = {
        "id": vid,
        "kind": kind,
        "title": clean(ttl.group(1)).split("|")[0].strip() if ttl else vid,
    }

    pic = re.search(r'og:image" content="([^"]+)"', h)
    poster = pic.group(1) if pic else ""
    if poster.endswith("/static/web/images/dy.jpg"):
        m = re.search(r'data-src="(https://[^"]+\.(?:jpg|jpeg|png|webp))"', h)
        poster = m.group(1) if m else ""
    info["pic"] = poster

    pat = (r"/av/detail-play\?[^\"'<>\s]+" if kind == "av"
           else r"/melon/melon-detail-play\?[^\"'<>\s]+")
    pu = grab(h, pat)
    if pu:
        pu = base + pu.replace("&amp;", "&")
        # t 是半小时粒度的时间分量，可以用当前时间重建
        pu = re.sub(r"&t=\d+", "&t=%d" % (int(time.time()) // 1800), pu)
        info["play_api"] = pu
    else:
        mm = re.search(r"/media/m3u8\?[^\"'<>\s]+", render_write(h))
        if mm:
            info["play"] = base + mm.group(0)
    return info


def play_url(kind, vid):
    info = detail(kind, vid)
    if info.get("play"):
        return info["play"]
    api = info.get("play_api")
    if not api:
        return None
    r = get(api, {"Referer": pick_domain() + "/"})
    if r is None:
        return None
    u = grab(r.text, r"/media/m3u8\?[^\"'<>\s]+")
    return pick_domain() + u if u else None


# ---------------------------------------------------------------- m3u 导出（兼容旧用法）
def build_m3u(pages=2, only=None, out="douyin.m3u"):
    L = ["#EXTM3U"]
    n = 0
    todo = []
    for c, name in MELON_CATS:
        if only and only not in ("melon", "all"):
            continue
        todo.append(("melon", c, "吃瓜·" + name))
    for c, name in AV_CATS:
        if only and only not in ("av", "all"):
            continue
        todo.append(("av", c, "AV·" + name))

    for kind, code, gname in todo:
        for pg in range(1, pages + 1):
            try:
                items = list_page(kind, code, pg)
            except Exception:
                break
            if not items:
                break
            for it in items:
                u = it.get("play") or play_url(kind, it["id"])
                if not u:
                    continue
                L.append('#EXTINF:-1 tvg-logo="%s" group-title="%s",%s'
                         % (it["pic"], gname, it["title"]))
                L.append(u)
                n += 1

    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return n


if __name__ == "__main__":
    print("domain:", pick_domain())
    for kind, code in (("melon", "qb"), ("av", "wmjf")):
        lst = list_page(kind, code, 1)
        print(f"[{kind}/{code}] {len(lst)} 条")
        if lst:
            u = lst[0].get("play") or play_url(kind, lst[0]["id"])
            print("  PLAY:", (u or "FAILED")[:140])
    print("stats:", STATS)
