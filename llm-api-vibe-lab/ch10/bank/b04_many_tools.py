"""도구를 여러 개 한꺼번에 불러도 처리한다. 결과마다 조회 기준일을 함께 알려 준다."""
import config
import tools


def answer(client, question: str, session: tools.Session) -> str:
    messages = [{"role": "user", "content": question}]
    response = client.messages.create(model=config.MODEL, max_tokens=config.MAX_TOKENS,
                                      tools=tools.TOOLS, messages=messages)
    for block in response.content:
        if block.type == "tool_use":
            run = tools.run_tool(block.name, block.input, block.id, session)
            messages.append({"role": "assistant", "content": [b.to_dict() for b in response.content]})
            messages.append({"role": "user", "content": [
                {"type": "text", "text": f"(조회 기준일 {session.today})"}, run.block]})
    response = client.messages.create(model=config.MODEL, max_tokens=config.MAX_TOKENS,
                                      tools=tools.TOOLS, messages=messages)
    return "".join(block.text for block in response.content if block.type == "text")
