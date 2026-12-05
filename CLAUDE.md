# ekiben_mcp：学びながらMCPサーバーを作る

このフォルダは、niikunさんが **MCPサーバーの作り方を学びながら**、ekiben2（図面からFreeCADモデル・部品図を作る作業）をMCP化していく場所です。

## 進め方（いちばん大事）

- 目的は「教わりながら一緒に作る」こと。**一気に完成させない。** Claudeがコードを全部書いて終わりにしない。
- 1回に進めるのは小さな1ステップ。新しく出てくる考え方を2〜3個に絞り、日本語で短く説明する。
- コードは基本的に niikunさんが自分で打つ。Claudeは「何を・なぜ」書くかを示し、本人が動かして確認したら次へ進む。直してほしいと頼まれたときや、詰まっているときは直接直してよい。
- 案内するコードは、先にClaudeが一時フォルダ（/tmp など）で動作を確かめてから出す。試しに作ったファイルは本人のフォルダに残さない。
- 各ステップの最後に「どう試すか」（Claude Codeへの頼み方の例）を書く。
- ステップが終わったら、下の「進み具合」を更新する。

## 環境

- WSL（Ubuntu）上の Claude Code で作業する。このフォルダは `~/project/ekiben_mcp`。
- uv で管理（`pyproject.toml` ＋ `uv.lock` ＋ `.venv`）。パッケージ追加は `uv add`。グローバルには入れない。
- 依存：`mcp[cli]` 2.3系、`pymupdf` 2.2系。
- サーバー本体は `nano_server.py`。登録は `.mcp.json`（`uv run --directory ~/project/ekiben_mcp python nano_server.py`）。サーバーを書き換えたら `claude` を開き直すか `/mcp` で再接続する。
- ekiben2（Windows側）は `/mnt/c/Users/user/Desktop/ekiben2`。作業規約 `AGENTS.md`、手順 `workflow/`、アプリ仕様 `ekiben-app-spec.md`（11章がMCP版）がある。
- FreeCAD 1.1.4（Windows版）：`/mnt/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe`。WSLから呼ぶときは、引数のパスをWindows形式（`C:\...`。`wslpath -w` で変換できる）で渡す。

## MCP SDK 2.x の注意

- `FastMCP` は `MCPServer` に名前が変わった：`from mcp.server.mcpserver import MCPServer, Image`。ネット上の1.x向けの記事のコードはそのままでは動かない。仕様書11章の「FastMCP」も、2.xでは `MCPServer` と読み替える。
- 画像を返すときは戻り値を `-> Image` にし、`Image(data=..., format="png")` を返す。
- stdioサーバーでは `print()` を使わない（通信路が壊れる）。ログを出すなら stderr に。
- 入力が間違っているときは例外で落とさず、「何が違うか・どう直すか」を文章で返す（Claudeが読んで呼び直せる）。

## ekiben2 のMCP化で守ること（仕様書11章より）

- 通信は stdio のみ。ネットワークのポートは開けない。図面・過去案件のデータはPCの中だけに置き、クラウドに出さない。
- **承認の道具は作らない。** モデル承認は人だけが行う（GUIや人が打つコマンド）。MCPサーバーは承認記録を読むだけにする。
- 工程ゲートはサーバー側で判定し、順番が違うときは「足りないもの」と「次にやること」を返す。
- 道具は案件の実行フォルダの外に書き込まない。入力ファイルは上書きしない（出力は `out/` や実行フォルダへ）。
- 実案件で図面を扱うときは ekiben2 の `AGENTS.md` と `workflow/` の決まりに従う。練習用のコードで実案件の承認状態や成果物を変えない。

## 進み具合

| ステップ | 内容 | 状態 |
|---|---|---|
| 1 | MCPとは何か（Claude＝呼ぶ側、サーバー＝道具を出す側、stdioでつなぐ） | 済 |
| 2 | 足し算ツール `add` だけの最小サーバー。uv環境作り、`claude mcp add --scope project` で登録 | 済（2026-12-05） |
| 3 | `pdf_to_png`：PDFの1ページをPNGに保存してパスを返す。引数の初期値、エラーを文章で返す | 済（2026-12-05） |
| 4 | `view_pdf_page`：画像を `Image` で返してClaudeに直接見せる。dpiとトークンの関係 | コードは書いた。Claude Codeから呼んでの確認と、`pdf_to_png` と同じエラーチェックを足す練習が残り |
| 5 | FreeCADを動かす：`freecadcmd.exe` をsubprocessで呼び、.FCStd の部品数・BoundBox を読む。タイムアウト、WSL⇔Windowsのパス変換 | 未 |
| 6 | 状態を読む：`workflow_state.json` を読んで今の工程・次に読む文書を返す `get_state`。承認はツールにしない理由 | 未 |
| 7 | 過去案件の検索 `search_past_cases`：まず1件目（まなびDX-1）をメタデータで検索。データはローカルのみ | 未 |
| 8〜 | 仕様書11.6の M1〜M6 に沿って本番の形へ（`check_environment`、`create_run`、`render_page` など）。練習コードと本番コードを分けるかどうかはその時点で本人と決める | 未 |

## 未決事項

- 本番のMCPサーバーを置く場所：仕様書ではWindows側の `ekiben2\app\ekiben_mcp\`。今はWSLのこのフォルダで学習中。どちらにするかは本人に確認する。
- 学習用ファイル（`page1.png`、講義資料PDF、`__pycache__` など）の整理と、gitで管理するかどうか。
