"""블로그 작업대 '예정' 글을 실제 네이버 발행에 맞춰 자동으로 '발행' 처리한다.

채널마다 네이버 블로그 최근 글 30개(모바일 블로그 글 목록)를 받아, 같은 채널의 '예정' 글과 맞춰 본다.
  맞는 기준: 제목이 같거나 거의 같다(띄어쓰기·기호 무시) → 확정
            제목은 다르지만 메인키워드가 네이버 글 제목에 들어 있다 → 그 키워드 '예정' 글이 채널에 하나뿐일 때만 확정
  둘 다 아니면 건드리지 않는다. 확정되면 상태=발행, 날짜=실제 발행일, url=네이버 글 주소.
  이미 url 로 이어진 네이버 글, 이미 '발행'인 글과 제목이 같은 네이버 글은 다시 쓰지 않는다.
작업대 서버 저장소(Cloudflare Worker /data)는 버전으로 충돌을 막는다. 바뀐 게 있을 때만 올린다.
시크릿: BLOG_PROXY, BLOG_SYNC_KEY(업무 작업대), BLOG_SYNC_KEY_YURING(개인 작업대, 선택)
      환경 변수가 없으면 %LOCALAPPDATA%/blog-autopub/config.json {"proxy","key","key_yuring"} 을 읽는다 (사무실 PC 예약 작업, install.ps1).
사용: python blog/autopub/run.py          맞춰 보고 올림
      python blog/autopub/run.py --dry    맞춰 보기만 (올리지 않음)
      pythonw run.py --log 파일           창 없이 돌고 기록은 파일에 (사무실 PC 10분 예약 작업)
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

KST = timezone(timedelta(hours=9))
UA_PC = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
UA_MO = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
TITLE_SIM = 0.85   # 이 이상이면 같은 글 (발행하면서 제목을 조금 다듬은 경우)
EARLY_DAYS = 14    # 예정일보다 이만큼 먼저 올린 글까지 같은 글로 본다
SKIP = set(filter(None, os.environ.get("SKIP_CHANNELS", "드리밍").split(",")))  # 드리밍: 10/16 운영 종료


def norm(s: str) -> str:
    """띄어쓰기·기호·대소문자 차이는 같은 제목으로 본다."""
    return re.sub(r"[^0-9a-z가-힣]", "", html.unescape(s or "").lower())


def blog_id(url: str) -> str:
    return url.rstrip("/").split("/")[-1] if url else ""


# ── 네이버 ──
def naver_posts(blog: str) -> list[dict]:
    """최근 글 30개: [{logNo, title, date(YYYY-MM-DD, KST), url}]. 한국 PC에선 curl 이어야 막히지 않는다(serp/run.py)."""
    url = f"https://m.blog.naver.com/api/blogs/{blog}/post-list?categoryNo=0&itemCount=30&page=1"
    # 창 없이 도는 예약 작업(pythonw)에서 curl 콘솔 창이 깜빡이지 않게
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.run(["curl", "-s", "--max-time", "30", "-A", UA_MO, "-H", f"Referer: https://m.blog.naver.com/{blog}", url],
                       capture_output=True, creationflags=flags)
    items = json.loads(p.stdout.decode("utf-8", "ignore"))["result"]["items"]
    out = []
    for it in items:
        title = it.get("titleWithInspectMessage") or it.get("title") or ""
        out.append({
            "logNo": str(it["logNo"]),
            "title": html.unescape(title).strip(),
            "date": datetime.fromtimestamp(it["addDate"] / 1000, KST).strftime("%Y-%m-%d"),
            "url": f"https://blog.naver.com/{blog}/{it['logNo']}",
        })
    return out


# ── 맞추기 (네트워크 없음 · 테스트 대상) ──
def match(data: dict, feeds: dict[str, list[dict]]) -> list[dict]:
    """feeds: 채널 → 네이버 최근 글. 바꿀 목록 [{id, title, kw, ch, old_date, date, url, how}] 을 돌려준다.
    data['posts'] 는 바꾸지 않는다 (apply 에서 바꾼다)."""
    posts = data.get("posts") or []
    used_urls = {p.get("url") for p in posts if p.get("url")}
    changes = []
    for ch, feed in feeds.items():
        mine = [p for p in posts if p.get("ch") == ch]
        done_titles = {norm(p.get("title", "")) for p in mine if p.get("status") == "발행"}
        waiting = [p for p in mine if p.get("status") == "예정"]
        taken: set[str] = set()
        # 오래된 네이버 글부터 — 같은 키워드 글이 둘이면 먼저 올린 글이 먼저 예정된 글과 맞도록
        for np in sorted(feed, key=lambda x: x["date"]):
            if np["url"] in used_urls or norm(np["title"]) in done_titles:
                continue
            nt = norm(np["title"])
            cands = [p for p in waiting if p["id"] not in taken
                     and (p.get("date") or "9999")[:10] <= (datetime.strptime(np["date"], "%Y-%m-%d") + timedelta(days=EARLY_DAYS)).strftime("%Y-%m-%d")]
            best, how = None, ""
            # 1) 제목
            scored = sorted(((SequenceMatcher(None, norm(p.get("title", "")), nt).ratio(), p) for p in cands),
                            key=lambda x: -x[0])
            if scored and scored[0][0] >= TITLE_SIM and (len(scored) == 1 or scored[1][0] < scored[0][0]):
                best, how = scored[0][1], f"제목 {scored[0][0]:.0%}"
            # 2) 메인키워드 — 그 키워드 예정 글이 하나뿐일 때만
            if not best:
                by_kw = [p for p in cands if p.get("kw") and norm(p["kw"]) and norm(p["kw"]) in nt]
                if len(by_kw) == 1:
                    best, how = by_kw[0], "키워드"
                elif len(by_kw) > 1:
                    print(f"  확인 필요 [{ch}] '{np['title']}' — 키워드가 맞는 예정 글 {len(by_kw)}개: "
                          + ", ".join(p.get("title", "") for p in by_kw))
            if best:
                taken.add(best["id"])
                changes.append({"id": best["id"], "title": best.get("title", ""), "kw": best.get("kw", ""), "ch": ch,
                                "old_date": best.get("date", ""), "date": np["date"], "url": np["url"],
                                "naver_title": np["title"], "how": how})
    return changes


def apply(data: dict, changes: list[dict]) -> int:
    byid = {c["id"]: c for c in changes}
    n = 0
    for p in data.get("posts") or []:
        c = byid.get(p.get("id"))
        if c and p.get("status") == "예정":   # 서버에서 다시 받은 최신 데이터에서도 아직 예정일 때만
            p["status"], p["date"], p["url"] = "발행", c["date"], c["url"]
            n += 1
    return n


# ── 작업대 서버 ──
def server(proxy: str, key: str, body: dict | None = None) -> tuple[int, dict]:
    url = f"{proxy}/data?key={urllib.parse.quote(key)}"
    # Cloudflare 가 파이썬 기본 User-Agent 를 봇으로 보고 403(오류 1010)을 준다 (serp/run.py 10/23)
    headers = {"User-Agent": UA_PC}
    raw = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=raw, headers=headers, method="PUT" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def run_workspace(name: str, proxy: str, key: str, dry: bool) -> int:
    st, j = server(proxy, key)
    if st != 200:
        raise RuntimeError(f"작업대 서버 읽기 실패 ({st}): {j}")
    data, ver = j.get("data") or {}, j.get("version", 0)
    blogs = {ch: blog_id(u) for ch, u in (data.get("blogs") or {}).items() if blog_id(u) and ch not in SKIP}
    waiting_chs = {p.get("ch") for p in data.get("posts") or [] if p.get("status") == "예정"}
    feeds = {}
    for ch, blog in sorted(blogs.items()):
        if ch not in waiting_chs:
            continue
        try:
            feeds[ch] = naver_posts(blog)
        except Exception as e:  # 한 채널 실패로 전체를 멈추지 않는다
            print(f"  네이버 글 목록 실패 [{ch}] {blog} — {e}")
    changes = match(data, feeds)
    for c in changes:
        moved = "" if c["old_date"][:10] == c["date"] else f" · 날짜 {c['old_date'][:10]} → {c['date']}"
        print(f"  발행 처리 [{c['ch']}] {c['title']} ← '{c['naver_title']}' ({c['how']}){moved}")
    print(f"[{name}] 예정 글이 있는 채널 {len(feeds)}개 확인 · 발행 처리 {len(changes)}개")
    if not changes or dry:
        return 0
    for _ in range(3):
        n = apply(data, changes)
        if not n:
            return 0
        st, j = server(proxy, key, {"version": ver, "data": data})
        if st == 200:
            print(f"[{name}] 올림 · 버전 {j.get('version')}")
            return n
        if st != 409:
            raise RuntimeError(f"작업대 서버 저장 실패 ({st}): {j}")
        # 그 사이 작업대에서 저장했다 → 최신 데이터에 다시 적용
        data, ver = j.get("data") or {}, j.get("version", 0)
    raise RuntimeError("작업대 서버 저장이 계속 충돌합니다")


LOG_MAX = 200_000  # 기록 파일이 이보다 커지면 뒤쪽 절반만 남긴다


def open_log(path: str) -> None:
    """pythonw 는 출력할 곳이 없다 → 파일에 이어 쓴다."""
    try:
        if os.path.getsize(path) > LOG_MAX:
            with open(path, encoding="utf-8", errors="ignore") as f:
                tail = f.read()[-LOG_MAX // 2:]
            with open(path, "w", encoding="utf-8") as f:
                f.write(tail)
    except OSError:
        pass
    sys.stdout = sys.stderr = open(path, "a", encoding="utf-8", buffering=1)
    print(f"── {datetime.now(KST):%Y-%m-%d %H:%M}")


def config() -> dict:
    path = os.path.join(os.environ.get("LOCALAPPDATA", ""), "blog-autopub", "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main() -> int:
    dry = "--dry" in sys.argv
    if "--log" in sys.argv:
        open_log(sys.argv[sys.argv.index("--log") + 1])
    cfg = {} if os.environ.get("BLOG_SYNC_KEY") else config()
    proxy = (os.environ.get("BLOG_PROXY") or cfg.get("proxy", "")).strip().rstrip("/")
    if proxy and not proxy.startswith("http"):
        proxy = "https://" + proxy
    spaces = [(n, os.environ.get(k) or cfg.get(c, "")) for n, k, c in
              (("업무", "BLOG_SYNC_KEY", "key"), ("개인", "BLOG_SYNC_KEY_YURING", "key_yuring"))]
    spaces = [(n, k) for n, k in spaces if k]
    if not proxy or not spaces:
        print("BLOG_PROXY 와 BLOG_SYNC_KEY 시크릿이 필요합니다")
        return 1
    failed = 0
    for name, key in spaces:
        try:
            run_workspace(name, proxy, key, dry)
        except Exception as e:
            failed += 1
            print(f"[{name}] 실패 — {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
