"""7장 인수 테스트: 올린 파일의 검사와 보낼 모양(약속 파일 7-1, 7-2). API를 부르지 않는다."""
import base64
import io
import shutil
from types import SimpleNamespace

import pytest

import attachments
import config
from attachments import AttachmentError, content, footnotes, load, visual_tokens


def opened(attachment):
    from PIL import Image
    return Image.open(io.BytesIO(attachment.data))


def test_settings_are_in_config(run_python):
    done = run_python("import config as c; print(c.MAX_ATTACHMENTS, c.MAX_UPLOAD_BYTES, c.MAX_IMAGE_PIXELS, c.MAX_PDF_PAGES,"
                      " c.IMAGE_MAX_EDGE, c.IMAGE_MAX_TOKENS, c.EVAL_CALLS_PER_ANSWER)\n"
                      "print(c.RECEIPTS_DIR.relative_to(c.HERE).as_posix())")
    *limits, calls, folder = done.stdout.split()
    assert [int(v) for v in limits] == [3, 10_000_000, 40_000_000, 20, 2576, 1600], done.stderr
    assert int(calls) >= (4 + 1) * 2 + 3 and folder == "evals/receipts"


# ── 형식은 내용으로 ──────────────────────────────────────────────
@pytest.mark.parametrize("kind, sent", [("JPEG", "image/jpeg"), ("PNG", "image/png"), ("GIF", "image/png"), ("WEBP", "image/png")])
def test_type_comes_from_the_content(photo, kind, sent):
    """이름이 모두 photo.jpg여도 실제 형식을 안다. 보내는 바이트의 형식도 media_type과 같다."""
    a = load(photo("photo.jpg", kind=kind))
    assert (a.media_type, a.kind, a.name, a.size) == (sent, "사진", "photo.jpg", (200, 100))
    assert opened(a).format == {"image/jpeg": "JPEG", "image/png": "PNG"}[sent]


def test_name_does_not_make_a_photo(tmp_path, photo, warranty):
    fake = tmp_path / "photo.jpg"
    fake.write_text("사진이 아니라 글이다", encoding="utf-8")
    broken = tmp_path / "broken.png"
    broken.write_bytes(photo().read_bytes()[:60])  # 첫머리만 PNG다
    broken_pdf = tmp_path / "broken.pdf"
    broken_pdf.write_bytes(b"%PDF-1.7\n" + b"x" * 50)
    for path in (fake, broken, broken_pdf):
        with pytest.raises(AttachmentError) as caught:
            load(path)
        assert str(caught.value).strip(), path.name
    named = tmp_path / "photo.png"
    shutil.copyfile(warranty, named)
    assert load(named).kind == "PDF"
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "없는 파일.png")


# ── 한도 ──────────────────────────────────────────────────────
def test_limits_are_read_when_used(photo, pdf, monkeypatch):
    small = photo()
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", small.stat().st_size)
    load(small)
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", small.stat().st_size - 1)
    with pytest.raises(AttachmentError):
        load(small)
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 10_000_000)
    monkeypatch.setattr(config, "MAX_IMAGE_PIXELS", 200 * 100 - 1)
    with pytest.raises(AttachmentError):
        load(small)
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 2)
    assert load(pdf(2)).pages == 2
    with pytest.raises(AttachmentError):
        load(pdf(3))


def test_visual_tokens():
    assert [visual_tokens(*s) for s in ((28, 28), (29, 28), (900, 700), (860, 910))] == [1, 2, 825, 1023]


@pytest.mark.parametrize("size", [(3024, 4032), (4032, 3024), (6000, 200)])
def test_big_photo_is_made_smaller(photo, size):
    a = load(photo("big.jpg", size))
    assert a.size == opened(a).size and max(a.size) <= config.IMAGE_MAX_EDGE and visual_tokens(*a.size) <= config.IMAGE_MAX_TOKENS
    assert a.size[0] / a.size[1] == pytest.approx(size[0] / size[1], rel=0.02) and a.changes  # 줄였다고 알린다
    assert visual_tokens(*a.size) > config.IMAGE_MAX_TOKENS * 0.8 or max(a.size) > config.IMAGE_MAX_EDGE * 0.9  # 너무 줄이지 않는다


def test_small_photo_keeps_its_pixels(photo):
    from PIL import Image, ImageChops
    path = photo()
    a = load(path)
    with Image.open(path) as before:
        assert ImageChops.difference(before.convert("RGB"), opened(a).convert("RGB")).getbbox() is None
    assert a.changes == ()


# ── 메타데이터 ──────────────────────────────────────────────────
def test_place_and_device_are_erased():
    import shop
    path = shop.DATA_DIR / "images" / "mug-gps.jpg"
    assert b"HaruPhone" in path.read_bytes()  # 원본에는 기기 이름과 위치가 있다
    a = load(path)
    assert b"HaruPhone" not in a.data and b"Exif" not in a.data and len(opened(a).getexif()) == 0
    assert a.changes and a.size == (900, 700)


def test_direction_is_applied_before_it_is_erased(photo):
    """휴대전화의 세로 사진은 누운 픽셀에 '돌려 보라'는 표시가 붙어 있다. 표시만 지우면 누워서 간다."""
    from PIL import Image
    exif = Image.Exif()
    exif[0x0112] = 6  # 시계 방향으로 90도 돌려 보라
    a = load(photo("lying.jpg", (200, 100), exif=exif))
    assert a.size == (100, 200) and len(opened(a).getexif()) == 0
    image = opened(a).convert("RGB")
    assert image.getpixel((75, 50))[1] < 100 < image.getpixel((25, 50))[1]  # 빨간 자리가 오른쪽 위로 갔다


# ── PDF ───────────────────────────────────────────────────────
def test_pdf_is_sent_as_it_is(warranty, pdf):
    a = load(warranty)
    assert (a.media_type, a.kind, a.pages, a.data, a.changes) == ("application/pdf", "PDF", 2, warranty.read_bytes(), ())
    assert load(pdf(1)).changes  # 글자 층이 없는 스캔본은 받되 알린다
    with pytest.raises(AttachmentError):
        load(pdf(1, "1234"))


# ── 보낼 모양 ───────────────────────────────────────────────────
def test_attachments_come_first_with_numbers_and_no_names(photo, warranty):
    items = [load(photo("mug-broken.png")), load(warranty)]
    blocks = content("이거 뭐예요?", items, first=4)
    assert [b["type"] for b in blocks] == ["text", "image", "text", "document", "text"]
    assert blocks[0]["text"].startswith("첨부 4(사진)") and blocks[2]["text"].startswith("첨부 5(PDF)") and blocks[4]["text"] == "이거 뭐예요?"
    for block, item in ((blocks[1], items[0]), (blocks[3], items[1])):
        source = block["source"]
        assert (source["type"], source["media_type"], base64.b64decode(source["data"])) == ("base64", item.media_type, item.data)
    assert blocks[3]["citations"] == {"enabled": True} and blocks[3]["title"] == "첨부 5"
    assert "mug-broken" not in str([b for b in blocks if b["type"] != "image"]) and "warranty" not in blocks[3]["title"]


def test_no_attachment_means_plain_text():
    assert content("반품은 며칠까지예요?") == content("반품은 며칠까지예요?", []) == "반품은 며칠까지예요?"


def test_attachment_cannot_be_changed(photo):
    with pytest.raises(Exception):
        load(photo()).data = b""


def cited(text: str, start: int, end: int, title: str = "첨부 2"):
    return SimpleNamespace(type="page_location", cited_text=text, document_index=0, document_title=title,
                           start_page_number=start, end_page_number=end)


def test_footnotes_show_the_page():
    """끝 쪽 번호는 들어가지 않는 번호다. 1쪽부터 2쪽 전까지는 1쪽이다."""
    blocks = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text="보증서에 따르면 ", citations=None),
              SimpleNamespace(type="text", text="무상입니다", citations=[cited("밑창 분리\n 6개월", 1, 2), cited("신청 방법", 2, 4)]),
              SimpleNamespace(type="text", text="네", citations=[cited("밑창 분리\n 6개월", 1, 2)])]
    lines = footnotes(blocks)
    assert len(lines) == 2 and "첨부 2 1쪽" in lines[0] and "밑창 분리 6개월" in lines[0]
    assert "2" in lines[1] and "3쪽" in lines[1] and "4쪽" not in lines[1] and footnotes([]) == []
