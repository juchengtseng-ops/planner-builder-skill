# planner-builder-skill

把「Claude 规划、Codex 实现、Claude 评审」这套分工写成可复用的 skill。目标是让**写代码的人**和**判断代码是否达标的人**不是同一个，并且每一步都留下可核对的书面证据。

## 它解决什么

- 需求跨多文件、要跑测试、要留痕，一个人边写边评容易自说自话
- 用户想看到实现过程，而不是只收到一个结果
- 有生产步骤，需要「逐步确认 + 回执 + 回滚」的纪律

## 安装

```bash
git clone <this-repo> ~/.claude/skills/planner-builder
```

或把整个目录放进你项目的 `.claude/skills/planner-builder/`。

前置：本机有 `codex` CLI 与 Codex Desktop（脚本通过 `codex app-server` 把消息投进 Desktop 会话；会话必须在 Desktop 列表中可见）。

## 快速开始

1. 复制 `templates/project-config.json` 到项目的 `.project/harness.json`，按注释改路径、会话、测试命令。
2. 复制 `templates/plan.md` 到 `.project/plans/YYYYMMDD-<slug>/plan.md`，写目标、范围、验收清单、停止条件。
3. 用户批准后，复制 `templates/handoff.md` 写第一轮交接。
4. 派活：

```bash
python -I -X utf8 scripts/codex_session.py find <会话名>
python -I -X utf8 scripts/codex_session.py send --thread <会话名或ID> \
  --prompt-file .project/plans/<slug>/handoff.md \
  --log .project/plans/<slug>/runs/sessions.log
```

5. 完成后按 `references/review-gate.md` 逐条核对，结论写 `runs/review-N.md`。
6. 不通过就把评审投给同一个会话返工；通过后由用户决定提交与合并。

## 目录

| 路径 | 内容 |
|---|---|
| `SKILL.md` | skill 入口：何时用、一轮闭环、文件地图 |
| `references/roles.md` | 三类角色的写入边界、事实优先级、会话与 worktree 约定 |
| `references/handoff-format.md` | 交接四块结构、写法禁忌、返工交接 |
| `references/review-gate.md` | 评审表、证据来源、常见误判 |
| `references/production-steps.md` | 生产步骤的确认、回执、回滚、清理 |
| `references/pitfalls.md` | 十个真实踩过的坑（脱敏） |
| `templates/` | plan / handoff / review / project-config / AGENTS.md |
| `scripts/codex_session.py` | find / send / start，等一轮跑完返回结果 |
| `examples/` | 一次前端发布的完整走查（脱敏） |

## 设计取舍

- **Planner 不写代码**：不是洁癖，是为了让评审独立。自己写的自己评，等于没评。
- **交接写成产品需求**：少写实现步骤，多写「要什么结果、边界在哪、怎么算完成」。写太细，容易因为一条无关约束在第一轮就停摆。
- **回执是唯一事实**：每次生产步骤都产出 JSON，评审只看回执字段与 diff，不看叙述。
- **停在正确的位置是成功**：写入前停下并说明原因，比「做到一半状态不明」好得多。

## 已知限制

- 依赖 Codex Desktop 的本地状态库与 rollout 日志（`~/.codex/`），Codex 版本升级可能改变格式。
- `send` 默认以 `danger-full-access` + `never` 审批运行，安全边界全靠交接文本。请把「不许碰什么」写清楚。
- 会话在 Desktop 中打开时会走 `codex queue`，这一轮由 Desktop 按其权限执行，审批会弹给用户。

## 许可

MIT，见 `LICENSE`。

## 来源与差异

本 skill 提炼自一套正在运行的双 agent 流程，原始文件在项目仓库的 `.project/` 下：

| 来源 | 提取成 |
|---|---|
| 协作约定文件（AGENTS.md）的角色分工与写入边界 | `references/roles.md` |
| `.project/plans/TEMPLATE.md` 的章节结构 | `templates/plan.md`（保持同构，不压缩章节） |
| 实际 `handoff-*.md` 的写法和当时踩的坑 | `references/handoff-format.md` |
| `review-N.md` 与回执 JSON 的对照方式 | `references/review-gate.md` |
| 生产步骤的逐步确认、回执与回滚 | `references/production-steps.md` |
| 期间真实停点：锁占用、资源抖动、阶段间容器变动、Compose 校验受限、终端编码、清理时的镜像别名 | `references/pitfalls.md` |
| `tools/codex_session.py` | `scripts/codex_session.py`（仅改仓库定位：git 根目录或 `CODEX_SESSION_REPO_ROOT`，其余逻辑未改） |

差异只有三类：项目名、路径、会话 ID、生产别名、业务 ID 替换为占位符；隐性约定补成了明文章节；驱动脚本改了仓库定位方式。流程本身没有新增规则。
