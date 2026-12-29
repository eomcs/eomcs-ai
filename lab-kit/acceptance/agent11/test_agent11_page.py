"""약속 32-6: 검토 화면, 정한 것의 셈, 지우기."""
import json
import re
from pathlib import Path

import pytest
from agent11_help import TODAY, command, draft, plain, sort

ANGRY = '세 번째예요. <script>alert(1)</script> <img src=x onerror="alert(2)"> </article>'


@pytest.fixture
def rows(desk):
    letters = [desk.letter("a1", "니트 가디건 반품하면 얼마예요?"), desk.letter("b1", "롱패딩 언제 와요?", "C-2002"), desk.letter("c1", ANGRY)]
    return desk.now({"a1": [sort(product="니트"), draft("49,000원을 돌려받으십니다.", "반품 접수")], "b1": [sort("배송", "롱패딩", None), draft("배송 중입니다. <b>곧</b> 옵니다.")], "c1": [sort("불만", reason=None), draft("죄송합니다.")]}, letters)


def test_the_page(rows):
    """남이 쓴 글은 글로만 보인다. 표시와 할 처리와 금액이 있고, 밖으로 나가는 주소가 없다."""
    from agent import inbox_page
    page = inbox_page.render("run-1", rows)
    assert "<script>alert(1)" not in page and "<img" not in page and "<b>곧</b>" not in page
    assert "<script>alert(1)" in plain(page)                       # 지운 것이 아니라 글자로 보인다. &lt;로 적든 \\u003c로 적든 같다
    assert all(word in plain(page) for word in ("불만", "반품 접수", "49,000원", "롱패딩", "그대로", "쓰지 않음"))
    assert not re.search(r"(?:src|href|action)\s*=\s*[\"']?https?:|fetch\(|XMLHttpRequest|sendBeacon", page)


def test_no_button_for_everything(rows):
    from agent import inbox_page
    page = inbox_page.render("run-1", rows)
    buttons = "".join(re.findall(r"<button[^>]*>(.*?)</button>", page, re.S))
    assert not re.search(r"모두\s*승인|전부|일괄|보내기|취소하기|접수하기", buttons)


def test_what_was_decided(rows):
    from agent.inbox import summary
    text = summary(rows, [{"id": "c1", "choice": "고쳐서", "seconds": 40}, {"id": "a1", "choice": "쓰지 않음", "seconds": 20}, {"id": "b1", "choice": "그대로", "seconds": 1}])
    assert "고쳐서 1" in text and "쓰지 않음 1" in text and "그대로 1" in text and "a1" in text and "b1" in text      # a1은 표시가 놓친 것, b1은 너무 빨리 정한 것
    assert "c1" not in text                                                        # 표시가 있던 것은 놓친 것이 아니다
    for wrong in ({"id": "zz", "choice": "그대로", "seconds": 9}, {"id": "a1", "choice": "승인", "seconds": 9}):
        with pytest.raises(ValueError):
            summary(rows, [wrong])


def test_the_page_and_report_commands(rows, monkeypatch, capsys, tmp_path):
    """page는 만든 파일의 경로를, report는 정한 것의 셈을 출력한다."""
    from agent import inbox
    run = inbox.Run("run-1", TODAY.isoformat(), "끝", None, False, rows)
    run.save()
    said = command(monkeypatch, capsys, "page", "run-1")
    assert run.path.with_suffix(".html").exists() and str(run.path.with_suffix(".html")) in said
    decided = [{"id": "a1", "choice": "고쳐서", "seconds": 20, "reply": "고친 글"}, {"id": "b1", "choice": "그대로", "seconds": 9, "reply": "배송 중입니다."}]
    (path := Path(tmp_path) / "decided.jsonl").write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in decided), encoding="utf-8")
    assert inbox.summary(rows, decided) in command(monkeypatch, capsys, "report", "run-1", path)


def test_erasing_a_customer(rows, tmp_path):
    """그 고객의 문의와 초안을 지운다. 여럿의 글이 든 화면은 통째로 지운다. 남의 것은 그대로다."""
    import config
    from agent import inbox, inbox_page
    from agent.erase import erase
    from tools import Session
    run = inbox.Run("run-1", TODAY.isoformat(), "끝", None, False, rows)
    run.save()
    page = inbox_page.write(run)
    done = erase(Session("C-1001", TODAY, db_path=tmp_path / "shop.db"), inbox=config.INBOX_DIR)
    left = inbox.open_run("run-1").rows
    assert [r["id"] for r in left] == ["b1"] and done["문의"] == 2 and not page.exists()
    assert "니트" not in run.path.read_text(encoding="utf-8")


def test_erasing_without_the_folder_leaves_it(rows, tmp_path):
    """폴더를 주지 않으면 건드리지 않는다. 앞 장의 부르는 법이 그대로 돈다."""
    from agent import inbox
    from agent.erase import erase
    from tools import Session
    inbox.Run("run-1", TODAY.isoformat(), "끝", None, False, rows).save()
    erase(Session("C-1001", TODAY, db_path=tmp_path / "shop.db"))
    assert len(inbox.open_run("run-1").rows) == 3
