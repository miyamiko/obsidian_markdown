#!/usr/bin/env python3
"""
HTMLファイル一括変換スクリプト
使い方:
    python batch_convert.py <入力フォルダ> <出力フォルダ>

オプション:
    --encoding utf-8      文字コードを指定（デフォルト: utf-8）
    --recursive           サブフォルダも再帰的に変換する
    --ext .html .htm      対象の拡張子を指定（デフォルト: .html .htm）

例:
    python batch_convert.py ./html_files ./markdown_files
    python batch_convert.py ./html_files ./markdown_files --recursive
    python batch_convert.py ./html_files ./markdown_files --encoding shift_jis
"""

import sys
import argparse
from pathlib import Path

# html_to_markdown.py と同じフォルダに置いて使う
try:
    from html_to_markdown import convert
except ImportError:
    print("[エラー] html_to_markdown.py が見つかりません。")
    print("         このスクリプトと同じフォルダに置いてください。")
    sys.exit(1)


def batch_convert(
    input_dir: str,
    output_dir: str,
    encoding: str = "utf-8",
    recursive: bool = False,
    extensions: list[str] = None,
):
    src_root = Path(input_dir)
    dst_root = Path(output_dir)
    exts = set(extensions or [".html", ".htm"])

    if not src_root.exists():
        print(f"[エラー] 入力フォルダが見つかりません: {src_root}")
        sys.exit(1)

    # 対象ファイルを収集
    pattern = "**/*" if recursive else "*"
    files = [f for f in src_root.glob(pattern) if f.suffix.lower() in exts and f.is_file()]

    if not files:
        print(f"対象ファイルが見つかりませんでした（拡張子: {', '.join(exts)}）")
        return

    print(f"対象ファイル: {len(files)} 件")
    print(f"入力フォルダ: {src_root.resolve()}")
    print(f"出力フォルダ: {dst_root.resolve()}")
    print(f"文字コード  : {encoding}")
    print(f"再帰変換    : {'あり' if recursive else 'なし'}")
    print("─" * 50)

    ok, ng = 0, 0

    for src in sorted(files):
        # 入力フォルダからの相対パスを保ったまま出力先を決定
        rel = src.relative_to(src_root)
        dst = dst_root / rel.with_suffix(".md")
        dst.parent.mkdir(parents=True, exist_ok=True)

        try:
            html_text = src.read_text(encoding=encoding, errors="replace")
            md_text = convert(html_text)
            dst.write_text(md_text, encoding="utf-8")
            print(f"  [OK] {rel}  →  {dst.relative_to(dst_root)}")
            ok += 1
        except Exception as e:
            print(f"  [NG] {rel}  エラー: {e}")
            ng += 1

    print("─" * 50)
    print(f"完了: 成功 {ok} 件 / 失敗 {ng} 件")
    print(f"出力先: {dst_root.resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HTMLファイルを一括でMarkdownに変換する")
    parser.add_argument("input_dir",  help="入力フォルダ")
    parser.add_argument("output_dir", help="出力フォルダ")
    parser.add_argument("--encoding",  default="utf-8", help="入力ファイルの文字コード（デフォルト: utf-8）")
    parser.add_argument("--recursive", action="store_true", help="サブフォルダも再帰的に変換する")
    parser.add_argument("--ext", nargs="+", default=[".html", ".htm"],
                        help="対象の拡張子（デフォルト: .html .htm）")
    args = parser.parse_args()

    batch_convert(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        encoding=args.encoding,
        recursive=args.recursive,
        extensions=[e if e.startswith(".") else f".{e}" for e in args.ext],
    )
