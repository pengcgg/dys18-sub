# -*- coding: utf-8 -*-
"""订阅源构建器

输出：
  out/douyin.m3u   标准 m3u（海阔 / TVBox / DIYP / OPlayer 通用）
  out/douyin.txt   TVBox 直播源格式（分组,#genre#）
  out/status.json  本次跑批结果

保护机制（跟直播源那个项目一个思路）：
  · 采到的条数低于 MIN_ITEMS → 保留线上旧文件，不用残缺数据覆盖
  · 有效分类太少 → 判为异常，保留旧文件
  · 内容没变化 → workflow 里 git diff 判空，不产生空提交

环境变量：
  PAGES        每个分类翻几页（默认 1）
  MELON_CATS   吃瓜分类，逗号分隔的 code，默认前 6 个
  AV_CATS      AV 分类，默认全部
  MIN_ITEMS    最低条数保护（默认 40）
  OUT_DIR      输出目录（默认 out）
"""
import os, sys, json, time, datetime, random

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dy_api

OUT_DIR = os.environ.get("OUT_DIR", "out")
PAGES = int(os.environ.get("PAGES", "1"))
MIN_ITEMS = int(os.environ.get("MIN_ITEMS", "40"))

ALL_MELON = {c: n for c, n in dy_api.MELON_CATS}
ALL_AV = {c: n for c, n in dy_api.AV_CATS}


def _pick(env_key, mapping, default):
    raw = os.environ.get(env_key, "").strip()
    if not raw:
        return default
    codes = [x.strip() for x in raw.split(",") if x.strip()]
    return [(c, mapping.get(c, c)) for c in codes if c in mapping]


MELON = _pick("MELON_CATS", ALL_MELON, [(c, n) for c, n in dy_api.MELON_CATS[:6]])
AV = _pick("AV_CATS", ALL_AV, [(c, n) for c, n in dy_api.AV_CATS])


def log(*a):
    print(*a, flush=True)


def collect():
    """按分类抓，返回 (items, per_cat)"""
    items, per_cat = [], []
    todo = ([("melon", c, "吃瓜·" + n) for c, n in MELON]
            + [("av", c, "AV·" + n) for c, n in AV])

    for kind, code, gname in todo:
        got, need_play = 0, 0
        for pg in range(1, PAGES + 1):
            try:
                lst = dy_api.list_page(kind, code, pg)
            except Exception as e:
                log(f"  ! {kind}/{code} p{pg} 列表异常: {e}")
                break
            if not lst:
                break

            for it in lst:
                u = it.get("play")
                if not u:
                    # 吃瓜类列表页没有播放地址，得进详情再取一次
                    need_play += 1
                    try:
                        u = dy_api.play_url(kind, it["id"])
                    except Exception:
                        u = None
                if not u:
                    continue
                items.append({
                    "title": it["title"],
                    "url": u,
                    "pic": it.get("pic", ""),
                    "group": gname,
                    "kind": kind,
                    "dur": it.get("dur", ""),
                })
                got += 1

        per_cat.append({"kind": kind, "code": code, "name": gname,
                        "items": got, "detail_calls": need_play})
        log(f"  {gname:<14} {got:>3} 条  (详情补取 {need_play})")

    # 跨分类去重（同一条视频可能出现在多个分类）
    seen, uniq = set(), []
    for it in items:
        key = it["url"].split("&exp=")[0]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    return uniq, per_cat


def verify_sample(items, n=3):
    """抽样拉起播地址，确认不是一串死链。
    站点改版 / 改签名 / 换代理路径时，这里会先炸，别等用户看黑屏才发现。"""
    if not items:
        return {"tested": 0, "ok": 0, "detail": [], "pass": False}
    picks = []
    kinds = {}
    for it in items:
        kinds.setdefault(it["kind"], []).append(it)
    for k, v in kinds.items():
        picks.append(random.choice(v))
    while len(picks) < n and len(items) > len(picks):
        cand = random.choice(items)
        if cand not in picks:
            picks.append(cand)

    good, detail = 0, []
    for it in picks[:n]:
        try:
            r = dy_api.S.get(it["url"], timeout=25,
                              headers={"User-Agent": dy_api.UA})
            body = r.text or ""
            ok = (r.status_code == 200 and "#EXTM3U" in body[:200])
            if ok:
                good += 1
            detail.append({"title": it["title"][:20], "code": r.status_code,
                           "len": len(body), "ok": ok})
        except Exception as e:
            detail.append({"title": it["title"][:20], "err": repr(e)[:80], "ok": False})
    return {"tested": len(picks[:n]), "ok": good, "detail": detail,
            "pass": good > 0}


def write_m3u(items, path):
    L = ["#EXTM3U"]
    for it in items:
        t = it["title"].replace('"', "'").replace("\n", " ").strip()
        logo = it["pic"] or ""
        L.append(f'#EXTINF:-1 tvg-logo="{logo}" group-title="{it["group"]}",{t}')
        L.append(it["url"])
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")


def write_txt(items, path):
    """TVBox 直播源格式"""
    L = []
    cur = None
    for it in items:
        if it["group"] != cur:
            cur = it["group"]
            L.append("")
            L.append(f"{cur},#genre#")
        t = it["title"].replace(",", " ").replace("\n", " ").strip()
        L.append(f'{t},{it["url"]}')
    open(path, "w", encoding="utf-8").write("\n".join(L).lstrip() + "\n")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    m3u_path = os.path.join(OUT_DIR, "douyin.m3u")
    txt_path = os.path.join(OUT_DIR, "douyin.txt")
    status_path = os.path.join(OUT_DIR, "status.json")

    t0 = time.time()
    now = datetime.datetime.now(datetime.timezone.utc)
    log(f"[{now:%Y-%m-%d %H:%M:%S}Z] 开始采集  "
        f"{len(MELON)} 吃瓜 + {len(AV)} AV  x {PAGES} 页")

    items, per_cat = [], []
    try:
        items, per_cat = collect()
    except Exception as e:
        log("! 采集过程异常:", repr(e))

    elapsed = round(time.time() - t0, 1)
    prev = 0
    if os.path.exists(status_path):
        try:
            prev = json.load(open(status_path, encoding="utf-8")).get("items", 0)
        except Exception:
            prev = 0

    ok_cats = sum(1 for c in per_cat if c["items"] > 0)
    min_cat_ratio = ok_cats / max(1, len(per_cat))

    protected, reason = False, ""
    if len(items) < MIN_ITEMS and os.path.exists(m3u_path):
        protected = True
        reason = f"本次仅 {len(items)} 条 < 阈值 {MIN_ITEMS}，保留线上旧文件"
    elif min_cat_ratio < 0.3 and os.path.exists(m3u_path):
        protected = True
        reason = f"仅 {ok_cats}/{len(per_cat)} 个分类有数据，判为异常，保留线上旧文件"

    if not protected:
        write_m3u(items, m3u_path)
        write_txt(items, txt_path)
        log(f"已写出 {len(items)} 条")

        # 抽样验一下真能不能播
        v = verify_sample(items)
        log(f"抽样验证: {v['ok']}/{v['tested']} 可达")
        for d in v["detail"]:
            log("   ", d)
        if not v["pass"]:
            log("!! 抽样全部拉不开，站点可能改了签名或代理路径")
    else:
        log("⚠ " + reason)
        v = {"tested": 0, "ok": 0, "pass": False, "detail": []}

    status = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc)
                      .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "items": len(items) if not protected else prev,
        "collected": len(items),
        "protected": protected,
        "reason": reason,
        "elapsed_sec": elapsed,
        "sample_check": {"ok": v["ok"], "tested": v["tested"],
                         "pass": v["pass"], "detail": v["detail"]},
        "categories": per_cat,
        "throttle_429": dy_api.STATS["r429"],
        "requests": dy_api.STATS["requests"],
    }
    json.dump(status, open(status_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    log(f"完成: {len(items)} 条 / {elapsed}s / 429 次数 {dy_api.STATS['r429']} / "
        f"请求 {dy_api.STATS['requests']}")

    # 一条没采到、且手上没有可用历史文件 → 让 workflow 标红
    if len(items) == 0 and not os.path.exists(m3u_path):
        log("!! 一条都没采到，且没有历史文件")
        sys.exit(1)

    # 采到了但抽样的链接全拉不开 → 站点大概率改了签名，标红提醒
    if not protected and not v["pass"]:
        log("!! 生成的链接抽样不可用")
        sys.exit(2)


if __name__ == "__main__":
    main()
