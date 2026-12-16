"""M0 模拟处理器：验证垂直骨架的占位任务。

模拟分阶段工作（可被取消），并把产物写入受管目录，
供前端验证“提交 → 执行 → 保存产物 → 状态恢复”全链路。
后续里程碑中该处理器会被真实的服务适配器调用替换。
"""

from __future__ import annotations

import json
import time

from .domain import utcnow
from .jobs_registry import JobContext, JobHandler, JobCancelled, register_handler

# 模拟阶段数与每阶段耗时（秒）；测试中可通过 payload 覆盖以加速
MOCK_STAGES = 3
MOCK_STAGE_SECONDS = 0.4


@register_handler("mock_generation", idempotent_local=True)
def mock_generation_handler(ctx: JobContext) -> dict:
    stages = int(ctx.payload.get("stages", MOCK_STAGES))
    stage_seconds = float(ctx.payload.get("stage_seconds", MOCK_STAGE_SECONDS))

    for stage in range(1, stages + 1):
        if ctx.cancel_check():
            raise JobCancelled(f"第 {stage} 阶段前收到取消请求")
        time.sleep(stage_seconds)

    # 产物写入项目受管目录（文件名用内部 ID，不使用用户输入）
    out_dir = ctx.storage_root / "projects" / (ctx.project_id or "_unattached") / "mock-output"
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = out_dir / f"{ctx.job_id}.json"
    artifact = {
        "job_id": ctx.job_id,
        "kind": ctx.kind,
        "attempt": ctx.attempt_no,
        "generated_at": utcnow().isoformat() + "Z",
        "payload": ctx.payload,
        "stages_completed": stages,
    }
    artifact_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "artifact_path": str(artifact_path.relative_to(ctx.storage_root)),
        "summary": f"模拟生成完成（{stages} 个阶段）",
    }
