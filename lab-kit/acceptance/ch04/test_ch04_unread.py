"""4장 인수 테스트: 첨부를 읽지 못하는 도우미의 평가(약속 파일 4-4). 7장에서 첨부를 읽게 되면 은퇴한다."""
import json
from datetime import date
from types import SimpleNamespace

from targets import make_target


def test_unread_attachment_is_told_without_its_name(api, tmp_path):
    """이름이 mug-broken.jpg인 것을 알려 주면 사진을 보지 않고도 '깨진 머그컵'이라고 답할 수 있다."""
    answer = make_target("assistant").answer(SimpleNamespace(
        text="컵이 이상하게 왔어요.", history=[], attachments=[tmp_path / "mug-broken.jpg"], customer="C-1001",
        today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=tmp_path / "shop.db"))
    [request] = api.requests
    assert "mug-broken" not in json.dumps(request, ensure_ascii=False) and answer.attachments_read == []
    said = [m for m in request["messages"] if m["role"] != "system"]  # 뒤의 장에서 앱이 붙이는 알림은 뺀다
    assert said[-1]["content"] == "컵이 이상하게 왔어요."  # 고객의 글은 그대로다
