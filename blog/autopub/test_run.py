"""python -m pytest blog/autopub  (또는 python blog/autopub/test_run.py)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from run import apply, match  # noqa: E402


def post(id, title, kw, date, status="예정", ch="협회 브블", **kw_):
    return {"id": id, "title": title, "kw": kw, "date": date, "status": status, "ch": ch, **kw_}


def nv(no, title, date):
    return {"logNo": no, "title": title, "date": date, "url": f"https://blog.naver.com/kcost77/{no}"}


def test_title_and_keyword():
    data = {"posts": [
        post("a", "속기사 자격증 시험 일정 총정리", "속기사 자격증", "2026-12-08"),
        post("b", "국회직 공무원 준비 방법", "국회직공무원", "2026-12-10"),
        post("c", "그대로 둘 글", "전혀다른", "2026-12-12"),
    ]}
    feeds = {"협회 브블": [
        nv("1", "속기사 자격증 시험 일정 총정리!", "2026-12-09"),
        nv("2", "2027 국회직공무원 되는 법, 현직이 알려드림", "2026-12-09"),
    ]}
    ch = {c["id"]: c for c in match(data, feeds)}
    assert set(ch) == {"a", "b"}
    assert ch["a"]["how"].startswith("제목") and ch["b"]["how"] == "키워드"
    assert apply(data, list(ch.values())) == 2
    a = data["posts"][0]
    assert a["status"] == "발행" and a["date"] == "2026-12-09" and a["url"].endswith("/1")
    assert data["posts"][2]["status"] == "예정"


def test_ambiguous_keyword_left_alone():
    data = {"posts": [
        post("a", "제목 하나", "속기사", "2026-12-08"),
        post("b", "제목 둘", "속기사", "2026-12-15"),
    ]}
    assert match(data, {"협회 브블": [nv("1", "속기사 하는 일", "2026-12-09")]}) == []


def test_skip_already_linked_and_published():
    data = {"posts": [
        post("old", "속기사 연봉", "속기사 연봉", "2026-11-01", status="발행", url="https://blog.naver.com/kcost77/9"),
        post("done", "속기사 전망", "속기사 전망", "2026-11-02", status="발행"),
        post("a", "새 글", "속기사 연봉", "2026-12-08"),
        post("b", "또 새 글", "속기사 전망", "2026-12-08"),
    ]}
    feeds = {"협회 브블": [nv("9", "속기사 연봉 알아보기", "2026-11-01"), nv("8", "속기사 전망", "2026-11-02")]}
    assert match(data, feeds) == []


def test_other_channel_and_far_future_not_matched():
    data = {"posts": [
        post("a", "같은 제목", "키", "2026-12-08", ch="개인블 페니"),
        post("b", "먼 미래 글", "먼미래", "2027-03-01"),
    ]}
    feeds = {"협회 브블": [nv("1", "같은 제목", "2026-12-09"), nv("2", "먼 미래 글", "2026-12-09")]}
    assert match(data, feeds) == []


def test_apply_only_if_still_waiting():
    data = {"posts": [post("a", "글", "키", "2026-12-08", status="초안")]}
    assert apply(data, [{"id": "a", "date": "2026-12-09", "url": "u"}]) == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
