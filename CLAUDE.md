# Daily Brief

## 概要

RSSフィードから収集した記事をキュレーションし、日次 Markdown ブリーフィングを生成する。
フィード取得・記事選定・要約生成・Markdown 描画はそれぞれ独立したスクリプトが担当する。

---

## 設定ファイル

フィードリスト、関心の文章（`interests.rubric`）、除外キーワードは `config.yaml` で管理する。
フィードの追加・削除やキーワード変更を求められた場合は `config.yaml` を更新すること。
選定は `interests.rubric` に出力契約を足してプロンプトにする。要約プロンプトは関心の文章を見ない。

> **参照**: `config.yaml` — feeds / interests / selection セクション

---

## ワークフロー

```
fetch_feeds.py → pool.json
prepare_brief.py → articles.json
select_articles.py → selected.json    # 関連度判定・カテゴリ分類・⭐選定
summarize_articles.py → summaries.json # 日本語要約生成
render_brief.py → docs/brief-YYYY-MM-DD.md # Markdown 描画（LLM 不使用）
```

選定・要約は `DAILY_BRIEF_LLM=claude|cursor|grok`（または `daily-brief.sh --llm`）で Claude Code CLI、Cursor CLI、Grok Bot CLI を切替する。
未設定時は PATH の `claude`、なければ `agent`（Cursor）、なければ `grok` を使う。

| LLM | 選定 | 要約 |
| --- | --- | --- |
| Claude | Sonnet | Haiku |
| Cursor | grok-4.7-high | composer-2.5 |
| Grok | grok-4.7 | composer-2.5 |

モデル上書き: `DAILY_BRIEF_SELECT_MODEL` / `DAILY_BRIEF_SUMMARIZE_MODEL`

---

## カテゴリ enum

記事の分類カテゴリは以下の固定リストを使用する（`scripts/brief_config.py` の `CATEGORIES`）。

| enum 値         | 見出し                       |
| --------------- | ---------------------------- |
| `tech`          | 🤖 Tech全般                  |
| `business`      | 💼 ビジネス / スタートアップ |
| `dev_tools`     | 🔧 開発・ツール              |
| `music_culture` | 🎵 音楽 / 機材 / カルチャー  |
| `book_science`  | 📚 読書・サイエンス          |
| `other`         | 🗂 その他                    |

新カテゴリを追加する場合は `scripts/brief_config.py` の `CATEGORIES` だけを更新すること。
