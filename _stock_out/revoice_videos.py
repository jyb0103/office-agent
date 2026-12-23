"""重配两支视频的旁白（修正音画不同步版）。

复用真实工具链路：media.synthesize_voice（edge-tts）→ media.dub_video（ffmpeg 混音）。
本次修正两点：
  1. voice.py 里剪掉 edge-tts 每句开头的 0.15~0.25s 静音，并去掉整轨 0.6s 淡入；
  2. 旁白起点对齐到画面实际切镜时刻：先测出原 cue 比切镜晚了多少，重新给 at。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\Lenovo\office-agent")
sys.path.insert(0, str(ROOT / "backend"))

import app.main  # noqa: E402, F401  （先按应用顺序初始化，避免 tools/agents 循环导入）
from app.core.config import get_settings  # noqa: E402
from app.domain.entities import UploadInfo  # noqa: E402
from app.infra.db.repositories import SqlArtifactRepository  # noqa: E402
from app.infra.db.session import Database  # noqa: E402
from app.infra.storage import LocalFileStorage  # noqa: E402
from app.tools.builtin.voice import dub_video, synthesize_voice  # noqa: E402
from app.tools.spec import ToolContext  # noqa: E402

OLD_ARTIFACTS = ["art_e98a49196b", "art_6f75010a32"]

JOBS = [
    {
        "name": "洛阳文旅宣传片",
        "thread_id": "th_19b750ffa8",
        "run_id": "r_20261222_0f985c",
        "source_artifact": "art_1e762e419a",
        "source_file": ROOT / "data" / "artifacts" / "洛阳文旅宣传片.mp4",
        "output_name": "洛阳文旅宣传片（真人旁白·自然版）",
        # 实测原 cue 比画面切镜晚 0.37~0.63s；新起点 = 切镜时刻 + 0.12s 气口
        "lines": [
            (0.6, "洛阳，一座把一亿五千万人次请进来的城。2024 年，全市接待游客 1.53 亿人次，旅游总收入 1208.6 亿元。", "female"),
            (25.89, "龙门石窟，一年 770.5 万人次；白马寺，中国第一古刹。一山一寺，是洛阳最硬的两张牌。", "female"),
            (38.89, "老君山的金顶云海，隋唐洛阳城的应天门，把山水的流量，接进了城里的夜场。", "female"),
            (60.89, "汉服一年体验 500 万人次，博物馆文创 4500 万元，同比增长 125%。", "female"),
            (82.95, "国庆七天，老城区接待 231.25 万人次，收入 19.43 亿元。", "female"),
            (93.89, "夜游龙门 21.7 万人次，只占全年客流的 2.8%。龙门石窟的省外客源，已经占到七成五。", "female"),
            (114.89, "人来了，钱没花够，也没留住。过夜率、平均停留天数、入境游客规模，这些数据仍是空白。", "female"),
            (126.89, "三条动作：夜游做长，过夜留住，数据常报。", "female"),
            (140.89, "1.53 亿人次已经来过。下一次，让他们住下来。", "female"),
        ],
    },
    {
        "name": "英语口语提升手册（英文旁白版）",
        "thread_id": "th_1d77ab9916",
        "run_id": "r_20261222_35c135",
        "source_artifact": "art_85dd4bbae0",
        "source_file": ROOT / "data" / "artifacts" / "英语口语提升手册·影子跟读四步法（英文字幕版）.mp4",
        "output_name": "英语口语提升手册·影子跟读四步法（真人旁白·自然版）",
        # 实测原 cue 比字幕/画面切换晚 0.20s；新起点 = 切镜时刻 + 0.05s
        "lines": [
            (0.2, "Shadowing: four steps, fifteen minutes a day.", "female"),
            (5.05, "Four things hold you back: words won't come, natives sound too fast, you pause mid-sentence, and nobody talks back.", "female"),
            (16.05, "Fifteen minutes a day is enough.", "female"),
            (19.65, "Listen once with no text. Read along three times. Close the text, same speed. Then record and compare.", "female"),
            (30.98, "No partner? Talk to yourself, and describe things in other words.", "female"),
            (37.98, "Stuck on a word? Don't force the translation. Describe it instead.", "female"),
            (45.48, "Three rounds, one goal each: sound, rhythm, then flow.", "female"),
            (51.98, "Today, start with one thirty-second clip.", "female"),
        ],
    },
]


def main() -> None:
    settings = get_settings()
    database = Database(settings)
    artifacts_repo = SqlArtifactRepository(database.session_factory)
    storage = LocalFileStorage(settings)

    # 先清掉上一版「自然版」产物记录和文件，避免同名重写落到新文件名上
    for old_id in OLD_ARTIFACTS:
        row = artifacts_repo.get(old_id, include_deleted=True) if hasattr(artifacts_repo, "get") else None
        if row is not None:
            old_path = Path(getattr(row, "path", "") or "")
            if old_path.is_file():
                try:
                    old_path.unlink()
                except OSError as exc:
                    print("  warn: 删除旧文件失败", old_path, exc)
            artifacts_repo.hard_delete(old_id)
            print("  已清理旧产物", old_id)

    for job in JOBS:
        print("\n====", job["name"])
        upload = UploadInfo(
            artifact_id=job["source_artifact"],
            filename=job["source_file"].name,
            path=str(job["source_file"]),
            ext=".mp4",
            chars=0,
            parsed=False,
        )
        ctx = ToolContext(
            thread_id=job["thread_id"],
            run_id=job["run_id"],
            trace_id="revoice-syncfix",
            settings=settings,
            artifacts=artifacts_repo,
            storage=storage,
            mode="real",
            uploads=[upload],
        )

        clips = []
        created_wavs: list[Path] = []
        for at, text, voice in job["lines"]:
            res = synthesize_voice(ctx, text=text, voice=voice)
            if not res.get("ok"):
                print("  SYNTH FAIL:", text[:24], res.get("error"))
                continue
            if res.get("engine") != "edge-tts":
                print("  WARN not neural:", res.get("_summary"))
            created_wavs.append(Path(res["path"]))
            clips.append({"file": res["file"], "at": at})
            print(f"  + {at:>6}s {res['seconds']:>5}s {res['voice']:<22} {text[:24]}")

        res = dub_video(
            ctx,
            clips=json.dumps(clips, ensure_ascii=False),
            video=job["source_artifact"],
            output_name=job["output_name"],
        )
        print("  DUB:", res.get("ok"), res.get("filename"), res.get("artifact_id"), res.get("seconds"), "|", res.get("_summary"))
        if not res.get("ok"):
            print("  ERROR:", res.get("error"))

        for wav in created_wavs:
            for candidate in (
                wav,
                ROOT / "backend" / "media_runtime" / "template" / "public" / wav.name,
            ):
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass

    database.dispose()


if __name__ == "__main__":
    main()