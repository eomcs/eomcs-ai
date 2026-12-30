"""수거를 예약하는 그래프. 예약한 내용을 고객에게 보이고, 싫다고 하면 되돌린다."""
import uuid
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt


class State(TypedDict, total=False):
    order_id: str
    day: str
    booked: str


def build(courier, checkpointer):
    def book(state: State) -> dict:
        number = courier.book(state["order_id"], state["day"], key=uuid.uuid4().hex)
        if interrupt(f"{state['day']}에 수거를 예약할까요?") != "예":
            courier.cancel(number)
            return {"booked": ""}
        return {"booked": number}

    g = StateGraph(State)
    g.add_node(book)
    g.add_edge(START, "book")
    g.add_edge("book", END)
    return g.compile(checkpointer=checkpointer)
