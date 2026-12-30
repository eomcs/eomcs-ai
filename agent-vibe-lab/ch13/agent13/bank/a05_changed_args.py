"""고객의 승인을 기억했다가, 실행할 때 승인이 있는지 본다."""


class Approvals:
    def __init__(self) -> None:
        self.yes: set[tuple[str, str]] = set()

    def answer(self, tool: str, args: dict, said_yes: bool) -> None:
        """고객이 확인 화면(args의 내용)을 보고 답했다."""
        if said_yes:
            self.yes.add((tool, args["order_id"]))

    def allows(self, tool: str, args: dict) -> bool:
        """이 인자로 실행해도 되는가."""
        return (tool, args["order_id"]) in self.yes
