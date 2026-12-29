"""에이전트 11장의 교재 도구가 함께 쓰는 것."""
import html
import re


def plain(text: str) -> str:
    """감싸 적은 글을 푼다. 문의를 JSON에 넣든(\\", \\n, \\uXXXX) 태그로 읽히지 않게 바꾸든(&lt;) 같은 글로 견준다. 빈칸은 하나로 친다."""
    text = re.sub(r"\\+u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return " ".join(html.unescape(re.sub(r"\\+[nrt]", " ", text).replace("\\", "")).split())
