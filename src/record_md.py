"""処理記録（判断根拠と処理記録）の Markdown を組み立てる。

ファイルは読み書きしない。渡された事実（辞書・リスト）を、人が読める文字にするだけ。
"""

OUTPUT_CHARS = 60  # 実行履歴の output は先頭だけ載せる（全文は workflow_state.json にある）


def _cell(value) -> str:
    """表の1マスに入れる文字。`|` と改行は表を壊すので置き換える。"""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = "、".join(str(v) for v in value)
    return str(value).replace("|", "／").replace("\n", " ")


def _table(rows: list[dict], columns: list[str] | None = None) -> str:
    """辞書のリストを Markdown の表にする。columns を省くと、出てきた順に全項目を並べる。"""
    if not rows:
        return "（なし）\n"
    if columns is None:
        columns = []
        for row in rows:
            for key in row:
                if key not in columns:
                    columns.append(key)
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(c)) for c in columns) + " |")
    return "\n".join(lines) + "\n"


def format_record_md(run_id: str, rev: str, input_name: str, input_sha256: str,
                     analysis: dict[str, list[dict]], outputs: list[dict],
                     unresolved: list[dict], script_runs: list[dict], memo: str) -> str:
    """道具が集めた事実と、Claude の memo を、1つの Markdown の文字にして返す。"""
    parts = [
        f"# 判断根拠と処理記録 {rev}\n",
        "確認用（未承認・加工／発注不可）。道具が自動で書いた事実と、Claude の記述（未検証）は節を分けてある。\n",
        f"- 実行ID: {run_id}\n",
        "## 入力\n",
        f"- ファイル: {input_name}\n- SHA-256: {input_sha256}\n",
        "## 3表・部位表（analysis/）\n",
    ]
    for name, rows in analysis.items():
        parts.append(f"### {name}（{len(rows)}行）\n")
        parts.append(_table(rows))

    parts.append(f"## 成果物（out/ の {rev}）\n")
    parts.append(_table(outputs, ["file", "size", "hash"]))

    open_questions = [q for q in unresolved if q.get("status") == "open"]
    answered = [q for q in unresolved if q.get("status") == "answered"]
    parts.append(f"## 質問（全{len(unresolved)}件：open {len(open_questions)}・answered {len(answered)}）\n")
    parts.append("### 保留・仮採用（open）\n")
    parts.append(_table(open_questions, ["id", "decider", "parts", "text"]))
    parts.append("### 回答済み（answered。user_quote は利用者の発言そのまま）\n")
    parts.append(_table(answered, ["id", "decider", "text", "answer", "user_quote"]))

    runs = [
        {**r, "script_hash": r.get("script_hash") or r.get("hash"),
         "output": _cell(r.get("output") or r.get("error"))[:OUTPUT_CHARS]}
        for r in script_runs
    ]
    parts.append(f"## 実行履歴（script_runs：{len(script_runs)}件）\n")
    parts.append(_table(runs, ["name", "script_hash", "ok", "on", "output"]))

    parts.append("## Claude の記述（未検証）\n")
    # memo の `#` 見出しが事実の節に見えないよう、全行を引用（> ）にする
    memo_text = "\n".join("> " + line for line in memo.strip().splitlines()) or "（記述なし）"
    parts.append(memo_text + "\n")
    return "\n".join(parts)
