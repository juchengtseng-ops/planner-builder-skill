---
name: planner-builder
description: 用 Planner（Claude）+ Builder（Codex Desktop）双 agent 分工推进需求：Claude 只做澄清、计划、交接与评审，Codex 在独立 worktree 实现，Claude 逐轮把关；生产步骤逐步确认。当用户要求「分工 / 派活 / 交给 Codex / 双 agent 协作 / 先写计划再实现 / 评审 Codex 的成果」时使用。
---

# Planner + Builder 双 agent 协作

一个需求由一个 agent 规划、另一个 agent 实现、第一个 agent 评审。目的不是并行提速，而是让「写代码的人」和「判断代码是否达标的人」不是同一个，并且每一步都有可核对的书面证据。

## 什么时候用

- 需求跨多个文件、要跑测试、要留痕（发布、迁移、重构、页面改版）
- 用户会指定「用哪个 Codex 会话」或想看实现过程
- 需要「先计划、批准后动手」的节奏

## 什么时候不用

- 一次读文件、一条命令、一个错别字的修正——直接做
- 纯探索、查资料、写文档草稿——不需要两方
- 生产事故的紧急处置——先止血，事后补记录

## 角色与写入边界

| 角色 | 能写 | 不能写 |
|---|---|---|
| Planner（Claude） | `.project/plans/**`、`STATUS/TASKS/DECISIONS/BLOCKERS` | 业务代码、迁移、部署脚本、配置文件 |
| Builder（Codex） | 交接指令指定的 worktree 内的代码 | 主工作区、其他目录、生产主机、数据库 |
| Observer（可选） | 什么都不写 | 一切写操作 |

Claude 的「不写代码」是硬约束：需求再小也走交接，否则评审就失去意义。

## 目录约定

```
.project/
  plans/
    TEMPLATE.md
    YYYYMMDD-<slug>/
      plan.md          # 计划 + 验收清单 + 停止条件
      handoff.md       # 第一轮交接原文
      handoff-<step>.md# 后续每轮的交接（返工、生产步骤）
      runs/
        impl-summary.md
        review-1.md    # 每轮评审
        changes.md     # 用户中途调整的追加记录
        *.json         # 回执：预检、暂存、切换、回读……
  STATUS.md  TASKS.md  DECISIONS.md  BLOCKERS.md
```

## 一轮闭环

1. **澄清 + 计划**：在 `plan.md` 写目标、范围、验收清单（可逐条勾选）、Codex 停止条件、回滚方式。状态：`草稿`。
2. **等批准**：只有用户明确批准才交接。批准计划 ≠ 批准生产步骤。
3. **写交接**：`handoff.md` 写目标、范围、底线、交付物。技术检查交给 Codex，不拆成多轮传话。详见 `references/handoff-format.md`。
4. **派活**：`scripts/codex_session.py send --thread <会话> --prompt-file handoff.md --log runs/sessions.log`，后台运行，本轮结束时返回状态与最后一条回复。会话选择见 `references/roles.md`。
5. **把关**：一次读完 —— `runs/impl-summary.md` → `git status` / `git diff --stat` → 与计划相关的具体 diff → 必要时重跑计划列出的测试。**不能只看 Codex 的总结**。结论写 `runs/review-N.md`。
6. **返工或通过**：不通过就用 `review-N.md` 投给同一个会话，不另开新会话；通过后由用户确认是否提交/合并。

## 交接怎么写

像写产品需求，不像写补丁：说清楚「要什么结果」「边界在哪」「怎么算完成」，不要替对方写实现步骤。写得越细，越容易在第一轮就因为一条无关的技术约束停摆。

必须包含的四块：**目标**（为什么做、做完是什么样）、**范围**（能改哪里、不能碰什么）、**底线**（禁止操作、不许猜测的东西）、**交付**（回执/总结的文件与字段）。

## 评审怎么写

逐条对照验收清单，把「要求」和「证据」放在同一张表里，每行给「符合/不符合」。证据取自回执字段、`git diff`、命令输出，不取自叙述。发现前提本身错了（比如要删的东西其实是线上资源的别名），先纠正前提再谈完成度。

## 涉及生产时

- 每一步单独确认，一次确认不延续到下一步
- 先只读预检，再写；写前备份，写后回读
- 每步产出 JSON 回执；回执里没有的字段视为没做
- 停止条件写进计划，触发就停，不自行扩大范围

细节见 `references/production-steps.md`。

## 文件地图

| 文件 | 用途 |
|---|---|
| `references/roles.md` | 角色细则、写入边界、会话选择、事实优先级 |
| `references/handoff-format.md` | 交接模板与写法禁忌 |
| `references/review-gate.md` | 评审表、证据来源、常见误判 |
| `references/production-steps.md` | 生产步骤的确认、回执与回滚 |
| `references/pitfalls.md` | 真实踩过的坑（脱敏） |
| `templates/` | plan / handoff / review / project-config / AGENTS.md |
| `scripts/codex_session.py` | 驱动脚本：find / send / start |
| `examples/` | 一个完整需求的走查记录（脱敏） |
