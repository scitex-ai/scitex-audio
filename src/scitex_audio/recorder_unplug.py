"""Determine whether the recorder can be unplugged and format the notice."""

from typing import Any


def can_unplug(report: dict[str, Any]) -> bool:
    """Require a connected recorder, all local copies, and an idle importer."""
    return bool(report.get("plugged")) and report["missing"] == 0 and not report["busy"]


def unplug_notice(report: dict[str, Any]) -> dict[str, Any]:
    """Format the notice after a successful :func:`can_unplug` check."""
    if report["new"]:
        minutes, seconds = divmod(report["seconds"], 60)
        saved = {
            "text": f"録音{report['new']}件をノートパソコンに保存しました",
            "sub": [f"合計 {minutes}分{seconds}秒。元の録音と同じ中身です。"],
        }
    else:
        saved = {"text": "新しい録音はありませんでした"}
    lamp = {"text": "ランプが点滅していたら、消えてから抜いてください"}
    return {"kind": "DONE", "title": "録音機を抜いて大丈夫です", "done": [saved, lamp]}
