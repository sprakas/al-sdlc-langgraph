import threading
import queue

import gradio as gr
from gradio.themes import Base

from app.graph.workflow import run_workflow
from app.agents.guardrail import validate_feature


# ============================================================
# QUEUES
# ============================================================

event_queue = queue.Queue()
arch_approval_queue = queue.Queue()
jira_approval_queue = queue.Queue()


# ============================================================
# STAGE METADATA  (label + accent color per step)
# ============================================================

STAGE_META: dict[str, tuple[str, str]] = {
    # accent blue (#388bfd) — informational / content stages
    "requirements": ("📋 Requirements Analysis", "#388bfd"),
    "stories": ("📖 User Stories", "#388bfd"),
    "tasks": ("📝 Task Breakdown", "#388bfd"),
    # soft violet (#a78bfa) — derived output
    "estimates": ("⏱️ Story Point Estimates", "#a78bfa"),
    "jira": ("🎫 Jira Tickets Created", "#a78bfa"),
    # soft green (#34d399) — positive outcomes
    "qa_review": ("🧪 QA Review", "#34d399"),
    "approved": ("✅ Architecture Approved", "#34d399"),
    "completed": ("🎉 Workflow Complete", "#34d399"),
    # soft red (#f87171) — security / error attention
    "security_review": ("🔒 Security Review", "#f87171"),
    "error": ("❌ Error", "#f87171"),
    # amber (#f59e0b) — decision gates (action required)
    "approval_required": ("🔑 Tech Lead Approval Required", "#f59e0b"),
    "jira_approval_required": ("🎫 Ready to Create Jira Tickets", "#f59e0b"),
    # muted gray (#6e7681) — neutral / background actions
    "memory": ("🧠 Organizational Memory", "#6e7681"),
    "memory_saved": ("💾 Saved to Memory", "#6e7681"),
    "jira_skipped": ("⏭️ Jira Skipped", "#6e7681"),
    "stopped": ("⏹️ Workflow Stopped", "#6e7681"),
}


def _label(stage: str) -> str:
    meta = STAGE_META.get(stage)
    return meta[0] if meta else stage.replace("_", " ").title()


def _color(stage: str) -> str:
    meta = STAGE_META.get(stage)
    return meta[1] if meta else "#6b7280"


# ============================================================
# STEP CARD  — colored left-border card rendered as HTML
# ============================================================


def _step_card(stage: str, label: str, content: str, streaming: bool = False) -> str:
    color = _color(stage)
    cursor = '<span class="stream-cursor">▋</span>' if streaming else ""
    # Render markdown-like content inside a preformatted block
    # We escape HTML in content and let the card hold it as text
    safe = content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        f'<div class="step-card" data-stage="{stage}" style="border-left:3px solid {color}">'
        f'<div class="step-label" style="color:{color}">{label}</div>'
        f'<pre class="step-body">{safe}{cursor}</pre>'
        f"</div>"
    )


# ============================================================
# STATUS HTML  (spinner + stage text shown while LLM is running)
# ============================================================


def _status(text: str) -> str:
    return (
        '<div class="status-bar">'
        '<svg class="spin-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="2.5">'
        '<path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83'
        'M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83"/>'
        "</svg>"
        f"<span>{text}</span>"
        "</div>"
        "<style>@keyframes spin{{to{{transform:rotate(360deg)}}}}</style>"
    )


# ============================================================
# WORKFLOW CALLBACKS
# ============================================================

_current_stop_event: threading.Event | None = None


def _on_event(event: dict) -> None:
    event_queue.put(event)


def arch_approval_fn(_: str) -> bool:
    return arch_approval_queue.get()


def jira_approval_fn(_: str) -> bool:
    return jira_approval_queue.get()


def _run_workflow(feature: str, stop_event: threading.Event) -> None:
    try:
        run_workflow(
            feature=feature,
            event_callback=_on_event,
            approval_fn=arch_approval_fn,
            jira_approval_fn=jira_approval_fn,
            stop_event=stop_event,
        )
    except Exception:
        pass  # errors already forwarded via _on_event


# ============================================================
# STREAM  — yields 6 values:
#   (chatbot, status_html, arch_row, jira_row, submit_btn, stop_btn)
# ============================================================


def stream_workflow(feature: str, history: list):
    global _current_stop_event

    # Drain stale items from previous run
    for q in (event_queue, arch_approval_queue, jira_approval_queue):
        while not q.empty():
            try:
                q.get_nowait()
            except queue.Empty:
                break

    history = list(history or [])
    history.append({"role": "user", "content": feature})

    # ── Guardrail: validate input before starting ──────────────────────
    yield (
        history,
        gr.update(visible=True, value=_status("🛡️ Validating input…")),
        gr.update(visible=False),
        gr.update(visible=False),
        gr.update(visible=False),
        gr.update(visible=False),
        gr.update(value=""),
    )  # clear input immediately

    is_valid, reason = validate_feature(feature)
    if not is_valid:
        history.append(
            {
                "role": "assistant",
                "content": _step_card(
                    "error",
                    "🛡️ Invalid Input",
                    reason or "Please describe a software feature to build.",
                ),
            }
        )
        yield (
            history,
            gr.update(visible=False),
            gr.update(visible=False),
            gr.update(visible=False),
            gr.update(visible=True),
            gr.update(visible=False),
            gr.update(),
        )
        return

    # ── Start workflow thread ──────────────────────────────────────────
    _current_stop_event = threading.Event()
    yield (
        history,
        gr.update(visible=True, value=_status("Starting workflow…")),
        gr.update(visible=False),
        gr.update(visible=False),
        gr.update(visible=False),
        gr.update(visible=True),
        gr.update(),
    )

    thread = threading.Thread(
        target=_run_workflow, args=(feature, _current_stop_event), daemon=True
    )
    thread.start()

    _streaming_stage: str | None = None

    while True:
        try:
            event = event_queue.get(timeout=1)
            stage = event["stage"]
            message = event["message"]

            # ── Streaming token ────────────────────────────────────────────
            if stage == "streaming":
                sname = event.get("stage_name", "unknown")
                if _streaming_stage != sname:
                    _streaming_stage = sname
                    history.append(
                        {
                            "role": "assistant",
                            "content": _step_card(
                                sname, _label(sname), message, streaming=True
                            ),
                        }
                    )
                else:
                    prev = history[-1]["content"]
                    marker = '<pre class="step-body">'
                    idx = prev.rfind(marker)
                    if idx != -1:
                        body_start = idx + len(marker)
                        raw_body = prev[body_start:]
                        raw_body = raw_body.replace(
                            '<span class="stream-cursor">▋</span>', ""
                        )
                        raw_body = raw_body.replace("</pre></div>", "")
                        raw_body = (
                            raw_body.replace("&amp;", "&")
                            .replace("&lt;", "<")
                            .replace("&gt;", ">")
                        )
                        history[-1]["content"] = _step_card(
                            sname, _label(sname), raw_body + message, streaming=True
                        )
                    else:
                        history[-1]["content"] += message
                yield (
                    history,
                    gr.update(
                        visible=True, value=_status(f"Streaming {_label(sname)}…")
                    ),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(),
                )
                continue

            # ── Finalise open streaming card ───────────────────────────────
            if _streaming_stage is not None:
                sname = _streaming_stage
                _streaming_stage = None
                prev = history[-1]["content"]
                marker = '<pre class="step-body">'
                idx = prev.rfind(marker)
                if idx != -1:
                    body_start = idx + len(marker)
                    raw_body = prev[body_start:]
                    raw_body = raw_body.replace(
                        '<span class="stream-cursor">▋</span>', ""
                    )
                    raw_body = raw_body.replace("</pre></div>", "")
                    raw_body = (
                        raw_body.replace("&amp;", "&")
                        .replace("&lt;", "<")
                        .replace("&gt;", ">")
                    )
                    history[-1]["content"] = _step_card(
                        sname, _label(sname), raw_body, streaming=False
                    )

            # ── Progress ping ──────────────────────────────────────────────
            if stage == "progress":
                yield (
                    history,
                    gr.update(visible=True, value=_status(message)),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(),
                )
                continue

            # ── Architecture attempt ───────────────────────────────────────
            if stage.startswith("architecture_attempt_"):
                attempt = stage.rsplit("_", 1)[-1]
                history.append(
                    {
                        "role": "assistant",
                        "content": _step_card(
                            stage, f"🏗️ Architecture Design (Attempt {attempt})", message
                        ),
                    }
                )
                yield (
                    history,
                    gr.update(visible=True, value=_status("Running reviews…")),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(),
                )

            # ── Architecture approval ──────────────────────────────────────
            elif stage == "approval_required":
                body = (
                    "The architecture has passed Security & QA review.\n"
                    "Please review and use the buttons below to decide.\n\n" + message
                )
                history.append(
                    {
                        "role": "assistant",
                        "content": _step_card(
                            "approval_required", _label("approval_required"), body
                        ),
                    }
                )
                yield (
                    history,
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(),
                )

            # ── Jira approval ──────────────────────────────────────────────
            elif stage == "jira_approval_required":
                body = "These tasks will be created as Jira stories:\n\n" + message
                history.append(
                    {
                        "role": "assistant",
                        "content": _step_card(
                            "jira_approval_required",
                            _label("jira_approval_required"),
                            body,
                        ),
                    }
                )
                yield (
                    history,
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(),
                )

            # ── Regular / terminal stage ───────────────────────────────────
            else:
                history.append(
                    {
                        "role": "assistant",
                        "content": _step_card(stage, _label(stage), message),
                    }
                )
                if stage in ("completed", "error", "stopped"):
                    yield (
                        history,
                        gr.update(visible=False),
                        gr.update(visible=False),
                        gr.update(visible=False),
                        gr.update(visible=True),
                        gr.update(visible=False),
                        gr.update(),
                    )
                    break
                else:
                    yield (
                        history,
                        gr.update(visible=True, value=_status("Working on next step…")),
                        gr.update(visible=False),
                        gr.update(visible=False),
                        gr.update(visible=False),
                        gr.update(visible=True),
                        gr.update(),
                    )

        except queue.Empty:
            if not thread.is_alive():
                yield (
                    history,
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(visible=False),
                    gr.update(),
                )
                break


# ============================================================
# APPROVAL HANDLERS
# — only touch button-row visibility, never the chatbot
# — concurrency_id="approval" lets them fire during streaming
# ============================================================


def approve_arch():
    arch_approval_queue.put(True)
    return gr.update(visible=False), gr.update(visible=False)


def reject_arch():
    arch_approval_queue.put(False)
    return gr.update(visible=False), gr.update(visible=False)


def approve_jira():
    jira_approval_queue.put(True)
    return gr.update(visible=False), gr.update(visible=False)


def skip_jira():
    jira_approval_queue.put(False)
    return gr.update(visible=False), gr.update(visible=False)


def stop_workflow():
    """Signal the running workflow to stop at the next checkpoint."""
    global _current_stop_event
    if _current_stop_event:
        _current_stop_event.set()
    # Immediately restore submit button while the thread winds down
    return gr.update(visible=True), gr.update(visible=False)


# ============================================================
# CSS  — OpenAI / ChatGPT-inspired
# ============================================================

CSS = """
/* ══════════════════════════════════════════════════════════
   DESIGN TOKENS  —  single source of truth
   bg-page    #0d1117   darkest  (page, input field)
   bg-surface #161b22   surface  (header, input bar, bubbles, cards)
   bg-raised  #21262d   elevated (ghost btn backgrounds, overlay)
   border     #30363d   dividers, input border
   accent     #388bfd   blue     (focus ring, spinner, caret, cursor)
   green      #238636 / #2ea043  (send, approve, constructive)
   red-ghost  #f87171  outline   (stop, reject — ghost style)
   text-1     #e6edf3   primary text
   text-2     #8b949e   muted / secondary
   text-3     #6e7681   placeholder
   text-code  #c9d1d9   monospace body
   ══════════════════════════════════════════════════════════ */

/* ── Override Gradio Base theme CSS variables ─────────── */
:root {
    --body-background-fill:              #0d1117;
    --background-fill-primary:           #161b22;
    --background-fill-secondary:         #21262d;
    --border-color-primary:              #30363d;
    --border-color-accent:               #388bfd;
    --color-accent:                      #388bfd;
    --text-color-primary:                #e6edf3;
    --text-color-secondary:              #8b949e;
    --button-primary-background-fill:    #238636;
    --button-primary-border-color:       #2ea043;
    --button-primary-text-color:         #ffffff;
    --button-secondary-background-fill:  #21262d;
    --button-secondary-border-color:     #30363d;
    --button-secondary-text-color:       #8b949e;
    --button-cancel-background-fill:     #21262d;
    --button-cancel-border-color:        #f87171;
    --button-cancel-text-color:          #f87171;
    --input-background-fill:             #0d1117;
    --input-border-color:                #30363d;
    --shadow-drop-lg:                    none;
    --block-border-width:                0px;
    --block-shadow:                      none;
}

/* ── Neutralise Gradio container backgrounds ──────────── */
/* Makes all inner Gradio wrappers transparent so body     */
/* bg (#0d1117) shows through. Only elements with an      */
/* explicit background rule retain their own color.        */
.gradio-container .main,
.gradio-container .contain,
.gradio-container .wrap,
.gradio-container .block,
.gradio-container .padded,
.gradio-container .form,
.gradio-container .panel,
.gradio-container .overflow-y-auto,
.gradio-container > div > div {
    background:       transparent !important;
    background-color: transparent !important;
    box-shadow:       none !important;
    border-color:     #30363d !important;
}

/* ── Reset & base ─────────────────────────────────────── */
footer { display: none !important; }
*, *::before, *::after { box-sizing: border-box; }

html, body {
    height: 100vh !important;
    overflow: hidden !important;
    margin: 0 !important;
    padding: 0 !important;
    background: #0d1117 !important;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                 Helvetica, Arial, sans-serif !important;
    color: #e6edf3 !important;
}
.gradio-container {
    height: 100vh !important;
    overflow: hidden !important;
    background: #0d1117 !important;
    max-width: 100% !important;
    padding: 0 !important;
    margin: 0 !important;
    color: #e6edf3 !important;
}
.gradio-container > *,
.gradio-container > * > * {
    padding: 0 !important;
    gap: 0 !important;
}

/* ── Scrollbar ────────────────────────────────────────── */
::-webkit-scrollbar              { width: 6px; height: 6px; }
::-webkit-scrollbar-track        { background: transparent; }
::-webkit-scrollbar-thumb        { background: #30363d; border-radius: 3px; }
::-webkit-scrollbar-thumb:hover  { background: #484f58; }

/* ── Header — fixed top strip ─────────────────────────── */
#app-header {
    position: fixed;
    top: 0; left: 0; right: 0;
    height: 52px;
    z-index: 200;
    background: #161b22;
    border-bottom: 1px solid #30363d;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-direction: column;
    gap: 1px;
}
#app-header h2 {
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
    color: #f0f6fc;
    letter-spacing: -0.015em;
}

/* ── Chat column ──────────────────────────────────────── */
#chat-col {
    position: fixed !important;
    top: 52px !important;
    left: 0 !important;
    right: 0 !important;
    bottom: 76px !important;
    display: flex !important;
    flex-direction: column !important;
    overflow: hidden !important;
    padding: 0 24px !important;
    background: #0d1117;
}

/* ── Chatbot ──────────────────────────────────────────── */
#chatbot {
    height: auto !important;
    flex: 1 !important;
    min-height: 0 !important;
    border: none !important;
    box-shadow: none !important;
    background: transparent !important;
}
#chatbot .wrap,
#chatbot > div {
    background: transparent !important;
    color: #e6edf3 !important;
}

/* ── Chat bubbles ─────────────────────────────────────── */
.message.user .bubble,
.bubble-wrap.user .bubble {
    background: #1f6feb !important;
    color: #ffffff !important;
    border-radius: 18px 18px 4px 18px !important;
}
.message.bot .bubble,
.bubble-wrap.bot .bubble {
    background: #161b22 !important;
    color: #e6edf3 !important;
    border-radius: 18px 18px 18px 4px !important;
    padding: 0 !important;
    overflow: hidden !important;
}

/* ── Step cards ───────────────────────────────────────── */
.step-card {
    padding: 12px 16px !important;
    background: #161b22 !important;
    border-radius: 0 !important;
}
.step-label {
    font-size: 0.7rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    margin-bottom: 6px;
}
.step-body {
    margin: 0;
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
    font-size: 0.8125rem;
    line-height: 1.6;
    color: #c9d1d9;
    white-space: pre-wrap;
    word-break: break-word;
    background: transparent;
    border: none;
    padding: 0;
}
.stream-cursor {
    animation: blink 0.8s step-end infinite;
    color: #388bfd;
    font-weight: bold;
}
@keyframes blink { 50% { opacity: 0; } }

/* ── Status spinner bar ───────────────────────────────── */
.status-bar {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px 0;
    color: #8b949e;
    font-size: 0.875rem;
}
.spin-icon {
    flex-shrink: 0;
    animation: spin 1s linear infinite;
    color: #388bfd;
}
@keyframes spin { to { transform: rotate(360deg); } }

/* ── Approval rows ────────────────────────────────────── */
.approval-row {
    flex-shrink: 0 !important;
    display: flex !important;
    gap: 10px !important;
    padding: 6px 0 !important;
}
.approval-row > div { flex: 1 !important; }
.approval-row button {
    width: 100% !important;
    border-radius: 10px !important;
    font-weight: 500 !important;
    font-size: 0.875rem !important;
    padding: 10px 0 !important;
    transition: background 0.15s, color 0.15s;
}
/* primary — green (approve / create) */
.approval-row button.primary,
.approval-row button[class*="primary"] {
    background: #238636 !important;
    border: 1px solid #2ea043 !important;
    color: #ffffff !important;
}
.approval-row button.primary:hover,
.approval-row button[class*="primary"]:hover { background: #2ea043 !important; }
/* stop/cancel — ghost red (reject) */
.approval-row button.stop,
.approval-row button[class*="stop"],
.approval-row button[class*="cancel"] {
    background: #21262d !important;
    border: 1px solid #f87171 !important;
    color: #f87171 !important;
}
.approval-row button.stop:hover,
.approval-row button[class*="stop"]:hover,
.approval-row button[class*="cancel"]:hover { background: #2d1f1f !important; }
/* secondary — ghost gray (skip) */
.approval-row button.secondary,
.approval-row button[class*="secondary"] {
    background: #21262d !important;
    border: 1px solid #30363d !important;
    color: #8b949e !important;
}
.approval-row button.secondary:hover,
.approval-row button[class*="secondary"]:hover {
    background: #30363d !important;
    color: #e6edf3 !important;
}

/* ── Input bar — fixed bottom strip ───────────────────── */
#input-section {
    position: fixed !important;
    bottom: 0 !important;
    left: 0 !important;
    right: 0 !important;
    height: 76px;
    z-index: 200;
    background: #161b22;
    border-top: 1px solid #30363d;
    display: flex;
    align-items: center;
    padding: 0 24px;
}
#input-row-inner {
    width: 100%;
    display: flex;
    gap: 10px;
    align-items: flex-end;
}

/* Input textarea */
#feature-input > label > textarea,
#feature-input textarea {
    color: #e6edf3 !important;
    caret-color: #388bfd !important;
    border-radius: 14px !important;
    border: 1.5px solid #30363d !important;
    padding: 11px 16px !important;
    font-size: 0.9375rem !important;
    line-height: 1.5 !important;
    background: #0d1117 !important;
    resize: none !important;
    transition: border-color 0.15s, box-shadow 0.15s;
}
#feature-input > label > textarea:focus,
#feature-input textarea:focus {
    color: #e6edf3 !important;
    border-color: #388bfd !important;
    background: #0d1117 !important;
    box-shadow: 0 0 0 3px rgba(56,139,253,0.15) !important;
    outline: none !important;
}
#feature-input textarea::placeholder { color: #6e7681 !important; }

/* Send button — green, solid */
#send-btn {
    border-radius: 12px !important;
    background: #238636 !important;
    color: #ffffff !important;
    border: 1px solid #2ea043 !important;
    font-weight: 600 !important;
    font-size: 0.875rem !important;
    height: 44px !important;
    min-width: 76px !important;
    padding: 0 18px !important;
    transition: background 0.15s;
}
#send-btn:hover  { background: #2ea043 !important; }
#send-btn:active { background: #1a7f37 !important; }

/* Stop button — ghost red, matches reject style */
#stop-btn {
    border-radius: 12px !important;
    background: #21262d !important;
    color: #f87171 !important;
    border: 1px solid #f87171 !important;
    font-weight: 600 !important;
    font-size: 0.875rem !important;
    height: 44px !important;
    min-width: 76px !important;
    padding: 0 18px !important;
    transition: background 0.15s;
}
#stop-btn:hover  { background: #2d1f1f !important; }
#stop-btn:active { background: #3d2020 !important; }
"""


# ============================================================
# UI LAYOUT
# ============================================================

with gr.Blocks(theme=Base(), css=CSS, title="AI SDLC Platform") as demo:
    # ── Sticky header ──────────────────────────────────────
    gr.HTML('<div id="app-header"><h2>AI SDLC Workflow</h2></div>')

    # ── Chat + approvals ───────────────────────────────────
    with gr.Column(elem_id="chat-col"):
        chatbot = gr.Chatbot(
            elem_id="chatbot",
            label="",
            height=650,
            show_label=False,
            layout="bubble",
        )

        # Live spinner — hidden when idle
        status_html = gr.HTML(visible=False)

        # Architecture approval (shown only at STEP 6)
        with gr.Row(visible=False, elem_classes=["approval-row"]) as arch_approval_row:
            approve_arch_btn = gr.Button("✅ Approve Architecture", variant="primary")
            reject_arch_btn = gr.Button("❌ Reject", variant="stop")

        # Jira approval (shown only at STEP 11)
        with gr.Row(visible=False, elem_classes=["approval-row"]) as jira_approval_row:
            approve_jira_btn = gr.Button("🎫 Create Jira Tickets", variant="primary")
            skip_jira_btn = gr.Button("⏭️ Skip", variant="secondary")

    # ── Sticky input bar ───────────────────────────────────
    with gr.Column(elem_id="input-section"):
        with gr.Row(elem_id="input-row-inner"):
            feature_input = gr.Textbox(
                elem_id="feature-input",
                placeholder="Describe your feature request…",
                show_label=False,
                scale=9,
                lines=1,
                max_lines=6,
                container=False,
                autofocus=True,
            )
            submit_btn = gr.Button(
                "Send",
                elem_id="send-btn",
                variant="primary",
                scale=1,
                min_width=76,
            )
            stop_btn = gr.Button(
                "⏹ Stop",
                elem_id="stop-btn",
                variant="stop",
                scale=1,
                min_width=76,
                visible=False,
            )

    # ── Event wiring ───────────────────────────────────────
    _stream_outputs = [
        chatbot,
        status_html,
        arch_approval_row,
        jira_approval_row,
        submit_btn,
        stop_btn,
        feature_input,
    ]
    _approval_outputs = [arch_approval_row, jira_approval_row]
    _stop_outputs = [submit_btn, stop_btn]

    # Submit via button or Enter — run in "workflow" slot
    submit_btn.click(
        fn=stream_workflow,
        inputs=[feature_input, chatbot],
        outputs=_stream_outputs,
        concurrency_id="workflow",
    )

    feature_input.submit(
        fn=stream_workflow,
        inputs=[feature_input, chatbot],
        outputs=_stream_outputs,
        concurrency_id="workflow",
    )

    # Approval buttons — run in "approval" slot (concurrent with streaming)
    approve_arch_btn.click(
        fn=approve_arch, outputs=_approval_outputs, concurrency_id="approval"
    )
    reject_arch_btn.click(
        fn=reject_arch, outputs=_approval_outputs, concurrency_id="approval"
    )
    approve_jira_btn.click(
        fn=approve_jira, outputs=_approval_outputs, concurrency_id="approval"
    )
    skip_jira_btn.click(
        fn=skip_jira, outputs=_approval_outputs, concurrency_id="approval"
    )

    # Stop button — signals the workflow thread to halt
    stop_btn.click(fn=stop_workflow, outputs=_stop_outputs, concurrency_id="approval")


if __name__ == "__main__":
    demo.launch()
