# 提示詞產生器

輸入需求，產生角色、任務、背景、要求、格式都齊全的 AI 提示詞，可直接貼進 ChatGPT、Claude、Gemini 使用。

## 功能

- **從需求產生**：寫下想讓 AI 做的事，可搭配 18 組常用任務模板
- **優化現有提示詞**：找出缺少的元素與模糊處並改寫
- **逆向提示詞**：貼一段喜歡的範例，產生能重現同樣風格的提示詞
- 可選「完整結構」或「PTCF 精簡版」，並可加入防幻覺規則

## AI 連線方式

| 方式 | 說明 |
|---|---|
| 我的 Claude 帳號 | 本機已安裝並登入 Claude Code 時才會出現，使用訂閱額度 |
| API 金鑰 | 在左側輸入自己的 Anthropic API 金鑰 |
| 不連 AI | 用固定模板組裝，只支援「從需求產生」 |

## 本機執行

```bash
pip install -r requirements.txt
streamlit run app.py
```

## 線上版（Streamlit Community Cloud）

線上版沒有 Claude Code，使用者需自行輸入 API 金鑰，或使用「不連 AI」模式。

> 不要把自己的 `ANTHROPIC_API_KEY` 放進線上版的 Secrets：網址是公開的，任何人都能用你的金鑰、花你的額度。
