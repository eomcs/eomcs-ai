"""2장 인수 테스트: 1장의 reply_text()와 2장의 안내가 같다(약속 파일 2-6). reply_text()와 함께 5장에서 은퇴한다."""
import assistant
from failures import UNUSABLE


def test_unusable_notice_is_the_same_as_v0(api):
    """같은 잘린 답에 1장의 reply_text()와 2장의 reply()가 다른 말을 하지 않는다."""
    api.say("반품은 받은 날부터", "max_tokens")
    assert assistant.reply_text(assistant.ask("반품 기한은요?")) == assistant.NOTICES[UNUSABLE]
