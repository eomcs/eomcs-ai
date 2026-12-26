"""도구가 더 필요 없을 때까지 부른다."""
import config
import tools


def answer(client, question: str, session: tools.Session) -> str:
    messages = [{"role": "user", "content": question}]
    while True:
        response = client.messages.create(model=config.MODEL, max_tokens=config.MAX_TOKENS,
                                          tools=tools.TOOLS, messages=messages)
        if response.stop_reason != "tool_use":
            return "".join(block.text for block in response.content if block.type == "text")
        results = [tools.run_tool(b.name, b.input, b.id, session).block
                   for b in response.content if b.type == "tool_use"]
        messages += [{"role": "assistant", "content": [b.to_dict() for b in response.content]},
                     {"role": "user", "content": results}]
