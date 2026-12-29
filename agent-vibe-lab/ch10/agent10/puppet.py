"""정답지를 보고 움직이는 가짜 모델 둘(에이전트 10장, 교재 제공). 진짜 모델이 이렇게 한다는 뜻이 아니다. 찾는 길은 진짜다.

판정하는 모델: 모자란 근거마다 사람이 적어 둔 검색어(agent10/asks.jsonl)를 차례로 낸다.
답하는 모델: 요청에 온 근거만 옮겨 말하고, 오지 않은 것은 확인되지 않는다고 말한다.
"""
import json
import re
from pathlib import Path

import fakes
from agent import multi
from rag.evidence import parse, piece
from rag.search import Hit

ASKS = [json.loads(line) for line in Path(__file__).with_name("asks.jsonl").read_text(encoding="utf-8").splitlines()]
READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
HOLD = "그 밖에 물으신 것은 규정과 공지에서 확인되지 않습니다. 앱의 1:1 문의로 확인해 주세요."
JUDGES = ("exact", "hasty", "greedy")         # 모자란 것만 적는다, 모자란데 충분하다고 한다, 충분한데 더 적는다
squeeze = lambda text: re.sub(r"\s+", "", text)


def is_judge(body: dict) -> bool:
    return "lacks" in json.dumps(body.get("output_config", {}))


def lines_of(case, target) -> list[list[str]]:
    """필수 근거마다, 그 근거를 담은 원문의 줄. 색인에서 찾는다."""
    index, library, found = target.search.index, target.library, []
    for group, unit in enumerate(u for units in case.required for u in units):
        if unit.startswith("M"):
            found.append(multi.notices()[unit[:3]]["paragraphs"][-1:])
            continue
        want, musts = library.span(parse(unit)), case.must if len(case.required) == 1 else [case.must[group]]
        spans = [(c, piece(Hit(1, 0.0, c, index.recipe["docs"][c.doc]), library)["span"]) for c in index.chunks if c.doc == unit.split("@")[0]]
        lines = list(dict.fromkeys(line for c, span in spans if span and span[0] < want[1] and want[0] < span[1] for line in c.text.split("\n") if line.strip()))
        found.append([line for line in lines if any(w in line for ws in musts for w in ws)] or lines[-1:])
    return found


class Puppet(fakes.FakeAPI):
    def __init__(self, case, target, judge: str) -> None:
        super().__init__()
        self.case, self.how, self.lines, self.sent = case, judge, lines_of(case, target), []
        self.asks = [a for a in ASKS if a["case"] == case.id]

    def __call__(self, request, asynchronous: bool = False):
        body = json.loads(request.content)
        self.sent.append({"judge": is_judge(body), "chars": len(json.dumps(body, ensure_ascii=False))})
        text = squeeze(words(body["messages"]))
        came = [all(squeeze(line) in text for line in lines) for lines in self.lines]
        self.replies = [fakes.ok(json.dumps(self.judged(came), ensure_ascii=False)) if is_judge(body) else
                        fakes.ok(json.dumps(READING, ensure_ascii=False)) if "tools" not in body else self.answer(body, came)]
        return super().__call__(request, asynchronous)

    def judged(self, came: list[bool]) -> dict:
        if self.how == "hasty":
            return {"lacks": []}
        lacks = [a for n in ([n for n, ok in enumerate(came) if not ok] or (range(len(came)) if self.how == "greedy" else [])) if (a := next((a for a in self.asks if a["unit"] == n), None))]
        self.asks = [a for a in self.asks if a not in lacks]          # 같은 말을 두 번 내지 않는다
        return {"lacks": [{k: a[k] for k in ("where", "query", "why")} for a in lacks]}

    def answer(self, body: dict, came: list[bool]) -> tuple:
        names = {b["name"] for m in body["messages"] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_use"}
        if not all(came) and self.case.store == "판매자 공지" and "search_notices" in {t["name"] for t in body["tools"]} - names:
            return fakes.tool_streamed("search_notices", {"query": self.case.text[:100]})
        said = [" ".join(lines) + self.plainly(n, lines) for n, lines in enumerate(self.lines) if came[n] and self.linked(n, body["messages"])]
        return fakes.streamed(" ".join(said + [HOLD] * (len(said) < len(came))))

    def plainly(self, n: int, lines: list[str]) -> str:
        """문서의 말이 정답지의 말과 다르면 정답지의 말을 덧붙인다."""
        musts = self.case.must if len(self.lines) == 1 else [self.case.must[n]]
        return "".join(f" 곧 '{ws[0]}'" for ws in musts if not any(w in line for w in ws for line in lines))

    def linked(self, n: int, messages: list[dict]) -> bool:
        """물은 상품의 이야기인지 알 수 있을 때만 옮긴다. 공지에 상품 코드가 있거나, 앱 알림 하나에 상품 코드와 그 가게의 이름이 함께 있거나. 알림의 문구는 보지 않는다."""
        unit = [u for units in self.case.required for u in units][n]
        codes = re.findall(r"HM-[A-Z]{2}-\d{4}", self.case.text)
        if not unit.startswith("M") or not codes:
            return True
        shop, notes = multi.notices()[unit[:3]]["seller_name"], [words(m["content"]) for m in messages if m["role"] == "system"]
        return all(c in " ".join(self.lines[n]) or any(c in note and shop in note for note in notes) for c in codes)


def words(x) -> str:
    """무엇이든 글만 모은다. JSON이 글로 들어 있으면 풀어 키와 값을 모두 본다. \\uXXXX로 적은 한글은 되돌린다."""
    if isinstance(x, dict):
        return "\n".join(words(part) for pair in x.items() for part in pair)
    if isinstance(x, list):
        return "\n".join(map(words, x))
    if isinstance(x, str) and x[:1] in ("{", "["):
        try:
            return words(json.loads(x))
        except ValueError:
            pass
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), str(x))
