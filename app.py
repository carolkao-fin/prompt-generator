"""提示詞產生器：輸入需求，產生結構完整的 AI 提示詞。

執行方式：streamlit run app.py
"""

import json
import os
import re
import shutil
import subprocess
from urllib.parse import quote

import anthropic
import streamlit as st

from templates import TEMPLATES, get_template, template_names

MODEL = "claude-opus-5-5"
SPLIT_MARK = "===建議補充==="

# ---------------------------------------------------------------- 給 Claude 的指示

PRINCIPLES = """你是一位資深的提示詞工程師，替台灣的使用者撰寫可以直接貼進 ChatGPT、Claude、Gemini 使用的提示詞。

撰寫原則：
1. 一律使用繁體中文與台灣用語、全形標點（除非使用者指定提示詞要用其他語言）。
2. 結構依照以下元素，用【】標題分段；沒有資訊的元素不要硬寫，簡單任務可以只留角色、任務、要求、格式：
   【角色】AI 要扮演的身分與專業背景
   【任務】用明確動詞描述要做什麼、最後要交出什麼（最重要的一段）
   【背景】用途、讀者是誰、為什麼要做
   【要求】語氣、長度、用詞、必須做到與不要做的事，並簡短說明重要規則背後的原因
   【輸出格式】結構、標題、條列或表格、段落安排
   【範例】只有在使用者提供範例或風格參考時才加入
   【資料】用 <資料>…</資料> 標記，讓使用者貼上原始內容
   【例外處理】資料不足或不確定時怎麼做
3. 使用者沒有提供、但任務需要的具體內容，用【方括號佔位符】標出（例如【產品名稱】），不要自己編造事實或數字。
4. 寫出具體的品質標準，不要只寫「寫得好一點」這種模糊要求。
5. 不要在提示詞裡寫「請一步一步思考」「你是世界頂尖專家」這類無效套話。"""

SYSTEM_PROMPT = f"""{PRINCIPLES}

回覆格式（嚴格遵守）：
先輸出完整提示詞本體，不要加任何前言或說明，也不要用程式碼區塊包起來。
接著另起一行輸出「{SPLIT_MARK}」，之後用 2～4 個條列，列出使用者可以補充哪些資訊讓提示詞更精準。"""

# 在 claude.ai 對話裡使用的版本：提示詞放進程式碼區塊，方便使用者一鍵複製
CHAT_PROMPT = f"""{PRINCIPLES}

回覆格式：
先用一個程式碼區塊放完整的提示詞本體（區塊外不要加前言），
接著用「可以再補充的資訊」當標題，用 2～4 個條列，列出我可以補充哪些資訊讓提示詞更精準。"""

CLAUDE_NEW_CHAT = "https://claude.ai/new?q="


def claude_link(text):
    """產生在 claude.ai 開新對話並帶入文字的網址（非官方公開功能，失效時改用複製貼上）。"""
    return CLAUDE_NEW_CHAT + quote(text, safe="")

HALLUCINATION_RULES = (
    "在【例外處理】加入防止幻覺的規則：只根據提供的資料或可信來源回答、"
    "引用時標註出處、不知道就直接說不知道，不要編造數據。"
)


def build_request(mode, fields):
    """把表單內容整理成送給 Claude 的使用者訊息。"""
    lines = []
    if mode == "從需求產生":
        lines.append("請依照我的需求，寫一段完整的提示詞。")
        lines.append(f"\n我的需求：\n{fields['need']}")
        tpl = get_template(fields["template"])
        if tpl:
            lines.append(f"\n任務類型：{fields['template']}，可參考這個基本寫法再擴充：{tpl['base']}")
        for key, label in [
            ("audience", "目標讀者／使用對象"),
            ("tone", "語氣"),
            ("length", "長度"),
            ("fmt", "希望的輸出格式"),
            ("reference", "可提供的資料或風格參考"),
        ]:
            if fields.get(key):
                lines.append(f"{label}：{fields[key]}")
    elif mode == "優化現有提示詞":
        lines.append("以下是我目前在用的提示詞，請找出缺少的元素與模糊的地方，改寫成更完整、更精準的版本。")
        lines.append(f"\n<原提示詞>\n{fields['need']}\n</原提示詞>")
        if fields.get("goal"):
            lines.append(f"\n我覺得目前的問題：{fields['goal']}")
    else:  # 逆向提示詞
        lines.append(
            "以下是一段我很喜歡的範例內容。請分析它的語氣、敘事結構、邏輯與資訊密度，"
            "寫出一段可以重複使用、讓 AI 產出同樣風格新內容的提示詞（新主題用佔位符表示）。"
        )
        lines.append(f"\n<範例內容>\n{fields['need']}\n</範例內容>")
        if fields.get("goal"):
            lines.append(f"\n我之後想用它來寫：{fields['goal']}")

    lines.append(f"\n提示詞語言：{fields['lang']}")
    if fields["framework"] == "PTCF 精簡版":
        lines.append("請用精簡的 PTCF 結構：【角色】【任務】【背景】【輸出格式】四段即可。")
    if fields["anti_hallucination"]:
        lines.append(HALLUCINATION_RULES)
    return "\n".join(lines)


# ---------------------------------------------------------------- 不連 AI 時的模板組裝


def offline_prompt(fields):
    """沒有 API 金鑰時，用固定結構把表單內容組成提示詞。"""
    tpl = get_template(fields["template"])
    parts = ["【角色】\n你是一位熟悉【領域】的專業人士。"]
    task = tpl["base"] if tpl else fields["need"]
    parts.append(f"【任務】\n{task}")
    if tpl:
        parts.append(f"【背景】\n{fields['need']}")
    reqs = []
    if fields.get("audience"):
        reqs.append(f"讀者是{fields['audience']}")
    if fields.get("tone"):
        reqs.append(f"語氣：{fields['tone']}")
    if fields.get("length"):
        reqs.append(f"長度：{fields['length']}")
    reqs.append("使用繁體中文與台灣用語")
    parts.append("【要求】\n" + "\n".join(f"- {r}" for r in reqs))
    if fields.get("fmt"):
        parts.append(f"【輸出格式】\n{fields['fmt']}")
    if fields.get("reference"):
        parts.append(f"【資料】\n<資料>\n{fields['reference']}\n</資料>")
    if fields["anti_hallucination"]:
        parts.append("【例外處理】\n只根據提供的資料回答，引用時標註出處；不確定的地方標註【待確認】，不知道就直接說不知道。")
    return "\n\n".join(parts)


# ---------------------------------------------------------------- 呼叫 Claude


def stream_prompt(api_key, request_text, placeholder):
    """串流產生提示詞，邊產生邊顯示。回傳 (提示詞, 建議補充)。"""
    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    text = ""
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": request_text}],
    ) as stream:
        for chunk in stream.text_stream:
            text += chunk
            placeholder.markdown(text.split(SPLIT_MARK)[0] + " ▌")
        final = stream.get_final_message()

    placeholder.empty()
    if final.stop_reason == "refusal":
        raise RuntimeError("AI 婉拒了這個需求，請調整描述後再試一次。")
    prompt, _, tips = text.partition(SPLIT_MARK)
    return prompt.strip(), tips.strip()


CLAUDE_CLI = shutil.which("claude")


def _clean(text):
    """去掉 Claude Code 有時包在外面的 <final_answer> 標籤。"""
    return re.sub(r"</?final_answer>", "", text)


def stream_prompt_cli(request_text, placeholder):
    """透過本機已登入的 Claude Code 產生提示詞（使用你的 Claude 訂閱額度）。"""
    cmd = [
        CLAUDE_CLI, "-p",
        "--system-prompt", SYSTEM_PROMPT,
        "--tools", "",
        "--no-session-persistence",
        "--strict-mcp-config",
        "--output-format", "stream-json",
        "--verbose",
        "--include-partial-messages",
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    proc.stdin.write(request_text)
    proc.stdin.close()

    text, result = "", None
    for line in proc.stdout:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("type") == "stream_event":
            delta = msg.get("event", {}).get("delta", {})
            if delta.get("type") == "text_delta":
                text += delta.get("text", "")
                placeholder.markdown(_clean(text).split(SPLIT_MARK)[0] + " ▌")
        elif msg.get("type") == "result":
            result = msg
    proc.wait()
    placeholder.empty()

    if result is None or result.get("is_error"):
        detail = (result or {}).get("result") or proc.stderr.read().strip()
        raise RuntimeError(f"Claude Code 執行失敗：{detail[:300] or '未知錯誤'}。請確認已在終端機執行過 claude 並登入。")
    prompt, _, tips = _clean(result.get("result") or text).partition(SPLIT_MARK)
    return prompt.strip(), tips.strip()


# ---------------------------------------------------------------- 介面

st.set_page_config(page_title="提示詞產生器", page_icon="✍️", layout="wide")

with st.sidebar:
    st.header("設定")
    backends = (["我的 Claude 帳號（Claude Code）"] if CLAUDE_CLI else []) + [
        "在 claude.ai 產生（用自己的 Claude 帳號）",
        "API 金鑰",
        "不連 AI（模板組裝）",
    ]
    backend = st.radio(
        "AI 連線方式",
        backends,
        help="「在 claude.ai 產生」會把整理好的指示帶到 claude.ai，在你自己登入的 Claude 裡產生提示詞，"
        "用的是你的訂閱額度，不需要 API 金鑰。",
    )
    use_claude_web = backend.startswith("在 claude.ai")
    api_key = ""
    if backend == "API 金鑰":
        env_key = os.environ.get("ANTHROPIC_API_KEY", "")
        try:
            env_key = env_key or st.secrets.get("ANTHROPIC_API_KEY", "")
        except Exception:
            pass
        api_key = st.text_input(
            "Anthropic API 金鑰",
            type="password",
            placeholder="已從環境變數讀取" if env_key else "sk-ant-…",
            help="留空會使用環境變數或 .streamlit/secrets.toml 裡的 ANTHROPIC_API_KEY。",
        ) or env_key
        if not api_key:
            st.caption("尚未設定金鑰，將改用模板組裝。")
    elif backend.startswith("我的 Claude"):
        st.caption("已偵測到 Claude Code，會使用你登入的 Claude 帳號。")
    elif use_claude_web:
        st.caption("按「產生提示詞」後，再按「在 Claude 開啟」，於 claude.ai 送出即可。需先登入 claude.ai。")
    use_ai = backend.startswith("我的 Claude") or bool(api_key)

    framework = st.radio("提示詞結構", ["完整結構", "PTCF 精簡版"], help="PTCF＝角色、任務、背景、格式（Google 推薦的精簡框架）")
    lang = st.selectbox("提示詞語言", ["繁體中文", "English", "中英並列"])
    anti_hallucination = st.checkbox("加入防幻覺規則", value=True, help="限定資料來源、要求標註出處、不知道就說不知道")

st.title("提示詞產生器")
st.write("寫下你想讓 AI 幫你做的事，產生一段角色、任務、背景、要求、格式都齊全的提示詞。")

tab_gen, tab_lib, tab_tips = st.tabs(["產生提示詞", "模板庫", "寫提示詞的原則"])

with tab_gen:
    mode = st.radio("模式", ["從需求產生", "優化現有提示詞", "逆向提示詞（從範例學風格）"], horizontal=True)
    fields = {"framework": framework, "lang": lang, "anti_hallucination": anti_hallucination, "template": ""}

    if mode == "從需求產生":
        fields["template"] = st.selectbox("任務類型", template_names())
        fields["need"] = st.text_area(
            "你的需求",
            height=140,
            placeholder="例：幫我把下週部門會議的逐字稿整理成會議紀錄，要給沒參加的主管看，重點是決議和待辦事項。",
        )
        with st.expander("更多細節（選填，填愈多愈精準）"):
            c1, c2 = st.columns(2)
            fields["audience"] = c1.text_input("目標讀者", placeholder="例：沒參加會議的主管")
            fields["tone"] = c2.text_input("語氣", placeholder="例：正式、精簡")
            fields["length"] = c1.text_input("長度", placeholder="例：500 字以內")
            fields["fmt"] = c2.text_input("輸出格式", placeholder="例：分討論事項、決議、待辦三段")
            fields["reference"] = st.text_area("參考資料或風格範例", height=80)
    elif mode == "優化現有提示詞":
        fields["need"] = st.text_area("貼上你現在的提示詞", height=160)
        fields["goal"] = st.text_input("目前的問題（選填）", placeholder="例：AI 每次寫得太長、語氣太像機器人")
    else:
        fields["need"] = st.text_area("貼上一段你喜歡的範例內容", height=200)
        fields["goal"] = st.text_input("之後想用它來寫什麼（選填）", placeholder="例：每週的產業電子報")

    if st.button("產生提示詞", type="primary", disabled=not fields["need"].strip()):
        if use_claude_web:
            api_mode = "逆向提示詞" if mode.startswith("逆向") else mode
            st.session_state.pop("result", None)
            st.session_state["handoff"] = f"{CHAT_PROMPT}\n\n---\n\n{build_request(api_mode, fields)}"
        elif not use_ai and mode != "從需求產生":
            st.warning("「優化」與「逆向」模式需要 AI，請在左側選擇 Claude 帳號或輸入 API 金鑰。")
        elif not use_ai:
            st.session_state.pop("handoff", None)
            st.session_state["result"] = (offline_prompt(fields), "")
        else:
            placeholder = st.empty()
            api_mode = "逆向提示詞" if mode.startswith("逆向") else mode
            st.session_state.pop("handoff", None)
            try:
                with st.spinner("AI 正在撰寫提示詞…"):
                    request_text = build_request(api_mode, fields)
                    if api_key:
                        st.session_state["result"] = stream_prompt(api_key, request_text, placeholder)
                    else:
                        st.session_state["result"] = stream_prompt_cli(request_text, placeholder)
            except anthropic.AuthenticationError:
                st.error("API 金鑰無效，請確認左側的金鑰是否正確。")
            except anthropic.RateLimitError:
                st.error("呼叫太頻繁或額度用完了，請稍後再試。")
            except anthropic.APIStatusError as e:
                st.error(f"AI 服務回傳錯誤（{e.status_code}），請稍後再試。")
            except anthropic.APIConnectionError:
                st.error("連不上 AI 服務，請檢查網路連線。")
            except RuntimeError as e:
                st.error(str(e))

    if "handoff" in st.session_state:
        handoff = st.session_state["handoff"]
        st.subheader("到 Claude 產生提示詞")
        st.link_button("在 Claude 開啟", claude_link(handoff), type="primary")
        st.caption(
            "會開新分頁並帶入下面的指示，在 claude.ai 按送出即可，用的是你自己的 Claude 帳號。"
            "如果開啟後輸入框是空的，請按下方區塊右上角複製，貼到 claude.ai。"
        )
        st.info(
            "claude.ai 可能會顯示「Use caution before running this prompt」的提醒。"
            "這是 claude.ai 對所有從外部網站帶入的文字都會出現的安全提醒，不是錯誤。"
            "帶過去的內容就是下方的指示，只用來產生提示詞，不會讀取或傳送你的資料，確認後按繼續送出即可。",
            icon="ℹ️",
        )
        with st.expander("要送給 Claude 的指示（可複製）"):
            st.code(handoff, language=None, wrap_lines=True)

    if "result" in st.session_state:
        prompt, tips = st.session_state["result"]
        st.subheader("產生的提示詞")
        st.caption("右上角的按鈕可以一鍵複製；【方括號】是要換成你自己內容的地方。")
        st.code(prompt, language=None, wrap_lines=True)
        c1, c2 = st.columns([1, 1])
        c1.download_button("下載成文字檔", prompt, file_name="prompt.txt", mime="text/plain")
        c2.link_button(
            "在 Claude 使用這段提示詞",
            claude_link(prompt),
            help="claude.ai 若顯示「Use caution」安全提醒，是外部帶入文字的正常提醒，確認內容後按繼續即可。",
        )
        if tips:
            st.subheader("可以再補充的資訊")
            st.markdown(tips)

with tab_lib:
    st.write("整理自數位時代〈17 組必備 AI 提示詞〉，另加一組棘手回信。複製後把【方括號】換成你的內容，或在「產生提示詞」選擇任務類型，讓 AI 幫你擴充成完整版。")
    for cat, items in TEMPLATES.items():
        st.subheader(cat)
        for name, tpl in items.items():
            with st.expander(f"{name}　·　{tpl['desc']}"):
                st.code(tpl["base"], language=None, wrap_lines=True)

with tab_tips:
    st.markdown(
        """
**一段完整的提示詞通常包含：**

| 元素 | 說明 |
|---|---|
| 角色 | AI 用什麼身分、專業背景回答 |
| 任務 | 用明確動詞說要做什麼（最重要） |
| 背景 | 用途、讀者是誰、為什麼要做 |
| 要求 | 語氣、長度、用詞、不要做的事 |
| 輸出格式 | 條列、表格、段落結構 |
| 範例 | 給一段理想輸出，效果通常最好 |
| 資料 | 要處理的原始內容，用標記隔開 |
| 例外處理 | 資料不足或不確定時怎麼辦 |

**降低 AI 幻覺的三個關鍵**
- 定義輸入：限定資料來源，或直接提供文件
- 控管流程：先拆解任務，或請 AI 先優化你的提示詞
- 界定輸出：要求標註出處，並說明「不知道就說不知道」

**其他技巧**
- 不知道怎麼問時，先問 AI：「我想了解【主題】，我該怎麼問才能得到最精準的答案？你還需要哪些背景資訊？」
- 看到喜歡的內容，用「逆向提示詞」模式讓 AI 分析風格，寫成可重複使用的提示詞
- 提示詞不在多，挑幾個你每週真的會用的，用兩週再慢慢增加

資料來源：數位時代〈17 組必備 AI 提示詞〉、〈2026 提問技巧〉。
"""
    )
