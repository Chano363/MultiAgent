***
title: Git 提交规范（时机 / 粒度 / 前置检查 / 历史整理）
date: 2026-11-22
status: active
owner: Owner
supersedes: 无（新建；起因见诊断 §19.85 与 2026-11-22 会话历史整理）
----------------------------------------------------

# Git 提交规范

> 本规范只管"何时提交、提交什么、提交前查什么"。碰撞/冻结等执行红线见 `EXECUTION_RULES.md`；commit 号在 provenance 中的用法见同文件 §五（长训代码冻结）与 `REPRODUCIBILITY.md`。

## 一、核心原则：提交是"完整可复现单元"的快照，不是工作日志

一次提交 = 一个**别人能理解、能验证、能回退**的改动单元。判断标准不是"我刚改完一组文件"，而是"**这件事是否已达到稳定、完整、可溯源的状态**"。

行业对齐：Conventional Commits（type: subject）+ 原子提交（一个提交只做一件事）+ 提交前 CI 全绿。本项目在其上加了"落账四件套"与"长训冻结"两条场景约束。

## 二、该提交（四条触发，满足其一且通过 §四检查）

| # | 场景 | 判据 |
|---|---|---|
| 1 | **改动达到完整单元** | 代码/配置改动 + 配套守卫测试 + 落账文档 + 验证全绿，四件齐。缺一不算完成（例：机制改动无守卫 = 未完成） |
| 2 | **结论定稿且稳定** | ADR / 诊断 / 决策文档写入后，**预计不会再被下一轮对话或实验推翻**。写"待验证""草案"的不提交 |
| 3 | **长训 / 上云前冻结** | 训练启动器把 commit 号写进 metadata（红线：长训期间代码冻结，`EXECUTION_RULES.md` §五）⇒ 启动前必须把要冻结的改动提交，否则 `git_commit` 对不上实际代码 |
| 4 | **跨会话/跨交接点** | 会话结束前把已稳定的改动固化，避免下次会话丢失；或交接给他人前留可追溯快照 |

## 三、不该提交（六条禁令）

| # | 反模式 | 为什么 | 正确做法 |
|---|---|---|---|
| 1 | **同一件事的迭代中间态** | 用户纠正一句就提一次 → 同一文件 40 分钟内提交 4 次，历史变碎、无法看出哪版是定稿 | 在工作区迭代到稳定，**定稿后一次提交** |
| 2 | **已知错误的状态** | 先提交"备份可回滚"，再提交"删除误留备份"——把错误与纠正都固化进历史 | 错误在**工作区**内修正后再提交，只留最终正确状态 |
| 3 | **只为清工作区而提交** | commit 是留"为什么这样"的快照，不是垃圾桶 | 无关改动留工作区或丢弃，不为 `git status` 好看而提 |
| 4 | **被用户刚纠正、还在反复的内容** | 判断尚未稳定，提交后大概率再改 | 等讨论收敛、内容稳定再提 |
| 5 | **验证未过的半成品** | 守卫红着也提交 ⇒ 历史里存在"已知 broken"的 commit | §四检查全绿才提 |
| 6 | **临时产物 / 证据目录内容** | outputs 下证据 10 GB+ 且按纪律不进 git | 由 `.gitignore` 拦；不 `git add -f` |

## 四、提交前强制检查（每次提交都要过）

1. **引用一致性**：`python scripts/check_agents_links.py`（改 `AGENTS.md` 或新增 ADR 后**必须**过，`EXECUTION_RULES.md` 强制场景）。
2. **产物布局**：`python scripts/check_outputs_layout.py`（往 `outputs/` 落产物后**必须**过，同强制场景）。
3. **相关守卫**：改动涉及的模块守卫（如改 `train_fleet_env.py` 跑 `test_adr091_chase_config.py`；改 closer 跑 `test_adr085_closer_quick_eval_guard.py`）。
4. **编译/行宽**：改动 Python 文件时 `python -m py_compile <file>`；项目 ruff 只 select `E9/F63/F7/F82/F401`（**未启用 E501**），不要误以为 ruff 过了就等于行宽合规。
5. **提交预览**：`git diff --cached --stat` 核对文件清单是否恰好属于这一个单元；`git status --short` 确认无意外文件。

任一失败 = 不得提交，修完重跑。

## 五、粒度与 message

- **粒度**：一个提交只做一件事。若一组改动横跨两个主题（如"ADR 收官"+"closer bug 修复"），拆成两个提交；若同一主题的多次迭代（如交接文档改 5 次），合成一个提交。
- **message**：`type(scope): 中文 subject`。type 用 `feat` / `fix` / `docs` / `chore` / `refactor`；subject 一句话说清"做了什么 + 关键结论"。body 列要点与验证结果，不写"改了改""继续"这类流水。
- **合并提交（squash）合法**：同一主题的多步迭代在定稿时合并为一个提交；历史整理时按主题压缩（见 §六）。

## 六、历史整理（不可逆，须授权）

- 整理历史（rebase / reset / squash / filter-repo）属**不可逆操作**，必须先得到 owner 明确授权，不擅自做。
- 操作前：① 确认分支与远程状态（领先/落后多少）；② 建安全回退引用 `backup/<branch>-pre-<purpose>-<date>`；③ 记录基点 hash 与当前 tree hash。
- 操作中：用 `git checkout <原commit> -- <file>` 按原提交时刻恢复文件状态，保证每个重组提交后的 tree 与原历史逐位一致。
- 操作后：**必须验证最终 tree hash == 原 HEAD tree hash**（文件一个字节不变），再跑 §四全守卫；通过后删除临时回退引用。
- **历史里不留错误态**：已知错误的提交在整理时与纠正态合并，只留最终正确叙述；错误教训写进诊断/LEARNINGS，不靠 git 历史里的错误 commit 记录。

## 八、相关

- `EXECUTION_RULES.md` §五（长训代码冻结与 commit 溯源）、§六（提交前两守卫）
- `docs/README.md`（导航）、`rules/README.md`（规范体系与纪律）
- 诊断 §19.85（2026-11-22 git 历史整理的记录）

## 九、远端同步（`git fetch`）经代理的可用配置（2026-11-24 实测）

> 场景：本机仓库含 2 GB packfile，经代理默认 schannel 后端会在最后几 KB 断（`curl 56 schannel / early EOF`）。本节记唯一实测可用的配置组合，供 §六「确认分支与远程状态」一步直接取用。

可用配置 = **openssl 后端 + socks5 代理 + HTTP/1.1 + 禁压缩 + `--no-tags`**：

```sh
git -c http.sslBackend=openssl -c http.proxy=socks5://127.0.0.1:7897 \
    -c http.version=HTTP/1.1 -c core.compression=0 fetch --no-tags origin develop
```

- 代理端口 `7897` 仅当用户开梯子时可用；未开梯子时去掉 `http.proxy` 一项。
- 单分支逐个 fetch 比一次多分支稳。
- 失败会留 `.git/shallow.lock` stale 锁，删掉再重试。
- fetch 前先确认当前分支（曾误切到 `xmc-dev`）；fetch 后用 `git merge-base --is-ancestor origin/develop HEAD` 复核同步状态（2026-11-24 实测 `origin/develop=34d5ec4` 已在 `ckb-dev` 祖先链，无需再 merge）。

来源：`HANDOFF_2026-11-24.md` §5（阅后即删，迁入本节）。
