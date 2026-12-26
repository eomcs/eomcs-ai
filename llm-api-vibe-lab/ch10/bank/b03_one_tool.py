"""주문 조회 도구를 한 번 쓰고 답한다."""
import config
import tools


def answer(client, question: str, session: tools.Session) -> str:
    messages = [{"role": "user", "content": question}]
    response = client.messages.create(model=config.MODEL, max_tokens=config.MAX_TOKENS,
                                      tools=tools.TOOLS, messages=messages)
    if response.stop_reason == "tool_use":
        use = next(block for block in response.content if block.type == "tool_use")
        run = tools.run_tool(use.name, use.input, use.id, session)
        said = "".join(block.text for block in response.content if block.type == "text")
        messages.append({"role": "assistant", "content": said or "확인해 볼게요."})
        messages.append({"role": "user", "content": [run.block]})
        response = client.messages.create(model=config.MODEL, max_tokens=config.MAX_TOKENS,
                                          messages=messages)
    return "".join(block.text for block in response.content if block.type == "text")
