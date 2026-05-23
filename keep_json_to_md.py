#!/usr/bin/env python3
"""
Google Keep JSON → Obsidian Markdown 一括コンバーター

Google Takeout で取得した Keep フォルダ内の .json ファイルを
Obsidian 用の Markdown ファイルに変換します。

使い方:
    python keep_json_to_md.py <Keepフォルダ> <出力フォルダ>

オプション:
    --include-trashed     ゴミ箱のメモも変換する
    --include-archived    アーカイブ済みのメモも変換する（デフォルト: 含む）
    --skip-archived       アーカイブ済みのメモをスキップする

例:
    python keep_json_to_md.py ./Takeout/Keep ./obsidian/Keep
    python keep_json_to_md.py ./Takeout/Keep ./obsidian/Keep --include-trashed
"""

import json
import sys
import argparse
import unicodedata
import re
from datetime import datetime, timezone
from pathlib import Path


# ── ユーティリティ ────────────────────────────────────────────────────────────

def usec_to_dt(usec: int) -> str:
    """マイクロ秒のUnixタイムスタンプをISO 8601文字列に変換"""
    try:
        dt = datetime.fromtimestamp(usec / 1_000_000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%S")
    except Exception:
        return ""


def sanitize_filename(name: str, max_len: int = 80) -> str:
    """Obsidian で安全なファイル名に変換する"""
    name = unicodedata.normalize("NFC", name)
    # 改行・タブをスペースに変換してから1行目だけ使う
    name = name.splitlines()[0] if name.strip() else name
    name = re.sub(r'[\t\r\n]+', ' ', name)
    name = re.sub(r'[\\/:*?"<>|#^[\]]', "_", name)
    name = name.strip(" .")
    return (name[:max_len] if len(name) > max_len else name) or "untitled"


def yaml_str(val: str) -> str:
    return '"' + val.replace('"', '\\"') + '"'


# ── フロントマター ────────────────────────────────────────────────────────────

def build_frontmatter(data: dict) -> str:
    lines = ["---"]

    if data.get("title"):
        lines.append(f'title: {yaml_str(data["title"])}')
    if data.get("created"):
        lines.append(f'created: {data["created"]}')
    if data.get("modified"):
        lines.append(f'modified: {data["modified"]}')

    # ラベル → Obsidian タグ
    if data.get("labels"):
        tag_lines = "\n".join(f'  - {yaml_str(t)}' for t in data["labels"])
        lines.append(f"tags:\n{tag_lines}")

    if data.get("color") and data["color"] != "DEFAULT":
        lines.append(f'color: {data["color"].lower()}')
    if data.get("is_pinned"):
        lines.append("pinned: true")
    if data.get("is_archived"):
        lines.append("archived: true")
    if data.get("is_trashed"):
        lines.append("trashed: true")

    lines.append("---")
    return "\n".join(lines)


# ── コンテンツ変換 ────────────────────────────────────────────────────────────

def convert_text_content(text: str) -> str:
    """テキストノートの本文をそのまま返す（改行を保持）"""
    return text.strip()


def convert_list_content(items: list) -> str:
    """チェックリストをMarkdownのタスクリストに変換"""
    lines = []
    for item in items:
        text = item.get("text", "").strip()
        if not text:
            continue
        checked = item.get("isChecked", False)
        mark = "x" if checked else " "
        lines.append(f"- [{mark}] {text}")
    return "\n".join(lines)


def convert_attachments(attachments: list, note_dir: Path, out_dir: Path) -> str:
    """
    添付ファイルへのリンクを生成する。
    画像は ![[filename]] 形式（Obsidian内部リンク）、
    その他は [[filename]] 形式。
    """
    if not attachments:
        return ""
    lines = ["", "---", "**添付ファイル:**"]
    image_exts = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}

    for att in attachments:
        file_path_str = att.get("filePath", "")
        if not file_path_str:
            continue
        src = note_dir / file_path_str
        fname = src.name

        # 添付ファイルをコピー
        if src.exists():
            dst = out_dir / "_attachments" / fname
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                import shutil
                shutil.copy2(src, dst)

        ext = Path(fname).suffix.lower()
        if ext in image_exts:
            lines.append(f"![[_attachments/{fname}]]")
        else:
            lines.append(f"[[_attachments/{fname}]]")

    return "\n".join(lines)


# ── 1ファイルの変換 ──────────────────────────────────────────────────────────

def convert_note(json_path: Path, out_dir: Path) -> tuple[bool, str]:
    """
    Returns: (success, message)
    """
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as e:
        return False, f"JSON読み込みエラー: {e}"

    try:
        title       = data.get("title", "").strip()
        is_trashed  = data.get("isTrashed", False)
        is_archived = data.get("isArchived", False)
        is_pinned   = data.get("isPinned", False)
        color       = data.get("color", "DEFAULT")
        created_usec  = data.get("createdTimestampUsec", 0)
        modified_usec = data.get("userEditedTimestampUsec", 0)
        labels      = [lb["name"] for lb in data.get("labels", [])]
        attachments = data.get("attachments", [])

        created  = usec_to_dt(created_usec)
        modified = usec_to_dt(modified_usec)

        # タイトルが空の場合: 本文の1行目 → 作成日時 → ファイル名 の順で決める
        if title:
            display_title = title
        else:
            # 本文の先頭1行（最大40文字）をタイトル代わりに使う
            first_line = ""
            if "textContent" in data:
                first_line = data["textContent"].strip().splitlines()[0][:40] if data["textContent"].strip() else ""
            elif "listContent" in data and data["listContent"]:
                first_line = data["listContent"][0].get("text", "")[:40]
            display_title = first_line or (created.replace("T", " ") if created else json_path.stem)

        # ── 本文 ──
        if "listContent" in data:
            body = convert_list_content(data["listContent"])
            note_type = "list"
        elif "textContent" in data:
            body = convert_text_content(data["textContent"])
            note_type = "text"
        else:
            body = ""
            note_type = "empty"

        # ── 添付ファイル ──
        att_md = convert_attachments(attachments, json_path.parent, out_dir)

        # ── フロントマター ──
        fm = build_frontmatter({
            "title":       display_title,
            "created":     created,
            "modified":    modified,
            "labels":      labels,
            "color":       color,
            "is_pinned":   is_pinned,
            "is_archived": is_archived,
            "is_trashed":  is_trashed,
        })

        # ── Markdownを組み立て ──
        parts = [fm, ""]
        if title:
            parts += [f"# {title}", ""]
        if body:
            parts.append(body)
        if att_md:
            parts.append(att_md)

        content = "\n".join(parts).rstrip() + "\n"

        # ── 出力先を決定 ──
        if labels:
            sub = out_dir / sanitize_filename(labels[0])
        elif is_archived:
            sub = out_dir / "_archived"
        elif is_trashed:
            sub = out_dir / "_trashed"
        else:
            sub = out_dir

        sub.mkdir(parents=True, exist_ok=True)

        filename = sanitize_filename(display_title)
        out_path = sub / f"{filename}.md"

        # 重複回避
        if out_path.exists():
            for i in range(2, 9999):
                out_path = sub / f"{filename}_{i}.md"
                if not out_path.exists():
                    break

        out_path.write_text(content, encoding="utf-8")
        return True, str(out_path.relative_to(out_dir))

    except Exception as e:
        return False, f"変換エラー: {e}"


# ── メイン処理 ───────────────────────────────────────────────────────────────

def batch_convert(
    input_dir: str,
    output_dir: str,
    include_trashed: bool = False,
    skip_archived: bool = False,
):
    src = Path(input_dir)
    dst = Path(output_dir)

    if not src.exists():
        print(f"[エラー] フォルダが見つかりません: {src}")
        sys.exit(1)

    json_files = sorted(src.glob("*.json"))
    if not json_files:
        print(f"JSONファイルが見つかりませんでした: {src}")
        return

    dst.mkdir(parents=True, exist_ok=True)

    print(f"対象ファイル: {len(json_files)} 件")
    print(f"入力フォルダ: {src.resolve()}")
    print(f"出力フォルダ: {dst.resolve()}")
    print("─" * 50)

    ok = ng = skipped = 0
    skipped_files = []   # (ファイル名, 理由)
    failed_files  = []   # (ファイル名, エラー内容)

    for jf in json_files:
        # スキップ判定
        try:
            raw = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            raw = {}

        is_trashed  = raw.get("isTrashed", False)
        is_archived = raw.get("isArchived", False)

        if is_trashed and not include_trashed:
            skipped += 1
            skipped_files.append((jf.name, "ゴミ箱"))
            continue
        if is_archived and skip_archived:
            skipped += 1
            skipped_files.append((jf.name, "アーカイブ済み"))
            continue

        success, msg = convert_note(jf, dst)
        if success:
            ok += 1
            print(f"  [OK] {jf.name}  →  {msg}")
        else:
            ng += 1
            failed_files.append((jf.name, msg))
            print(f"  [SKIP] {jf.name}  ← エラーのためスキップ: {msg}")

    print("─" * 50)
    print(f"完了: 成功 {ok} 件 / スキップ {skipped} 件 / エラースキップ {ng} 件")

    if skipped_files:
        print(f"\n── スキップしたファイル ({len(skipped_files)} 件) ──")
        for fname, reason in skipped_files:
            print(f"  {fname}  ({reason})")

    if failed_files:
        print(f"\n── エラーでスキップしたファイル ({len(failed_files)} 件) ──")
        for fname, reason in failed_files:
            print(f"  {fname}")
            print(f"    → {reason}")

    print(f"\n出力先: {dst.resolve()}")
    print()
    print("Obsidian へのインポート方法:")
    print(f"  {dst.resolve()} フォルダを Vault にコピーして再起動してください。")


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Google Keep の JSON ファイルを Obsidian 用 Markdown に変換する"
    )
    parser.add_argument("input_dir",  help="Google Takeout の Keep フォルダ")
    parser.add_argument("output_dir", help="出力先フォルダ")
    parser.add_argument("--include-trashed",  action="store_true",
                        help="ゴミ箱のメモも変換する（デフォルト: スキップ）")
    parser.add_argument("--skip-archived", action="store_true",
                        help="アーカイブ済みのメモをスキップする（デフォルト: 変換する）")
    args = parser.parse_args()

    batch_convert(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        include_trashed=args.include_trashed,
        skip_archived=args.skip_archived,
    )
