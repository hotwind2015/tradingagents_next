# Task Plan: 会话级自动笔记能力验证

## Goal

验证并建立会话级自动记录机制，实现"随对话自动更新、像做笔记一样"的体验

## Next Step

新会话验证：Agent 自动读取 `.opencode/session-notes.md` 并继续维护

## Current Phase

Phase 3

## Phases

### Phase 1: Requirements & Discovery
- [x] Understand user intent
- [x] Identify constraints (plugin writes to project-level `.planning/`)
- [x] Document in findings.md
- **Status:** completed

### Phase 2: Planning & Structure
- [x] Define approach (3 options analyzed)
- [x] Create session-notes.md in `.opencode/` directory
- [x] 将笔记规范固化到 `opencode.json` instructions（跨会话永久生效）
- **Status:** completed

### Phase 3: Implementation
- [x] Demo incremental updates during conversation
- [ ] Show auto-summary on topic shifts
- [ ] Verify retrieval / search works
- **Status:** in_progress

### Phase 4: Testing & Verification
- [ ] Verify notes capture key decisions & context
- [ ] Test cross-session continuity (新会话自动读取/续写)
- **Status:** pending

### Phase 5: Delivery
- [ ] Review outputs with user
- [ ] Document recommended workflow
- **Status:** pending

## Decisions Made
| Decision | Rationale |
|----------|-----------|
| Use `.opencode/session-notes.md` (not `.planning/`) | Session-scoped, matches user expectation |
| Agent-maintained (Approach C) | Zero config, immediate demo, full control over format |
| Timeline + tags + decisions format | Scannable, supports grep/search, low noise |
| **Write rules to `opencode.json` instructions** | **所有会话/所有 Agent 永久继承，一次配置终身受益** |

## Errors Encountered
| Error | Attempt | Resolution |
|-------|---------|------------|
| `pwf_init` creates project-level `.planning/` not session-level | Tried `pwf_init` | Documented limitation; using separate session-notes.md |