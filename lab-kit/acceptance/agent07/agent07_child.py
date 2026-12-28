"""고객의 답을 받아 이어 가다가 정해 둔 순간에 꺼지는 프로세스. 테스트가 띄운다. 고치지 않는다.

python agent07_child.py <폴더> <대화 ID> <화면의 번호> <순간>
"""
import os
import sys
from pathlib import Path

folder, id, screen, moment = Path(sys.argv[1]), *sys.argv[2:]
sys.path[:0] = [os.getcwd(), str(Path(__file__).parent)]

import config  # noqa: E402

config.CHECKPOINT_PATH, config.LOG_PATH, config.EMBED_LOG_PATH = folder / "checkpoints.db", folder / "calls.jsonl", folder / "embed.jsonl"

from agent07_help import Talk  # noqa: E402
from agent import cuts, gates  # noqa: E402
from conversation import Conversation  # noqa: E402
from targets import make_target  # noqa: E402

target = make_target("agent-v6", fake=True)
talk = Talk(target, folder / "talk", Conversation(gates.system(config.RAG_FIND), id=id))
with cuts.at(moment, lambda: os._exit(9), folder / "writes.jsonl"):
    talk.resume("승인", screen={"id": screen})
    talk.conversation.save(folder / "chats")
