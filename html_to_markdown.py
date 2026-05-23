#!/usr/bin/env python3
"""
HTML → Markdown コンバーター
使い方:
    # ファイル変換
    python html_to_markdown.py input.html output.md

    # 文字列変換（モジュールとして使用）
    from html_to_markdown import convert
    md = convert("<h1>Hello</h1><p>World</p>")
"""

import re
import html
import sys
import unicodedata
from pathlib import Path


# ── ユーティリティ ────────────────────────────────────────────────────────────

def decode_entities(text: str) -> str:
    """HTMLエンティティをデコードする"""
    return html.unescape(text)


def normalize(text: str) -> str:
    """連続する空行を整理する"""
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


# ── タグ別変換ルール ──────────────────────────────────────────────────────────

def convert_headings(text: str) -> str:
    for i in range(6, 0, -1):
        def heading(m, level=i):
            inner = m.group(1).strip()
            inner = re.sub(r'<[^>]+>', '', inner)  # 内部タグを除去
            return f"\n{'#' * level} {inner}\n"
        text = re.sub(rf'<h{i}[^>]*>(.*?)</h{i}>', heading, text, flags=re.S | re.I)
    return text


def convert_bold(text: str) -> str:
    text = re.sub(r'<strong[^>]*>(.*?)</strong>', r'**\1**', text, flags=re.S | re.I)
    text = re.sub(r'<b[^>]*>(.*?)</b>', r'**\1**', text, flags=re.S | re.I)
    return text


def convert_italic(text: str) -> str:
    text = re.sub(r'<em[^>]*>(.*?)</em>', r'*\1*', text, flags=re.S | re.I)
    text = re.sub(r'<i[^>]*>(.*?)</i>', r'*\1*', text, flags=re.S | re.I)
    return text


def convert_strikethrough(text: str) -> str:
    text = re.sub(r'<s[^>]*>(.*?)</s>', r'~~\1~~', text, flags=re.S | re.I)
    text = re.sub(r'<del[^>]*>(.*?)</del>', r'~~\1~~', text, flags=re.S | re.I)
    return text


def convert_code(text: str) -> str:
    # コードブロック（pre > code）
    def code_block(m):
        lang_match = re.search(r'class="[^"]*language-(\w+)', m.group(0))
        lang = lang_match.group(1) if lang_match else ''
        code = re.sub(r'<[^>]+>', '', m.group(1))
        code = decode_entities(code)
        return f"\n```{lang}\n{code.strip()}\n```\n"

    text = re.sub(r'<pre[^>]*><code[^>]*>(.*?)</code></pre>', code_block, text, flags=re.S | re.I)
    text = re.sub(r'<pre[^>]*>(.*?)</pre>',
                  lambda m: f"\n```\n{decode_entities(re.sub(r'<[^>]+>', '', m.group(1))).strip()}\n```\n",
                  text, flags=re.S | re.I)
    # インラインコード
    text = re.sub(r'<code[^>]*>(.*?)</code>',
                  lambda m: f"`{decode_entities(re.sub(r'<[^>]+>', '', m.group(1)))}`",
                  text, flags=re.S | re.I)
    return text


def convert_links(text: str) -> str:
    def link(m):
        href = m.group(1)
        label = re.sub(r'<[^>]+>', '', m.group(2)).strip()
        if not label:
            label = href
        return f"[{label}]({href})"
    text = re.sub(r'<a[^>]+href="([^"]*)"[^>]*>(.*?)</a>', link, text, flags=re.S | re.I)
    # href なし <a> は内部テキストだけ残す
    text = re.sub(r'<a[^>]*>(.*?)</a>', r'\1', text, flags=re.S | re.I)
    return text


def convert_images(text: str) -> str:
    def img(m):
        attrs = m.group(1)
        src_m = re.search(r'src="([^"]*)"', attrs)
        alt_m = re.search(r'alt="([^"]*)"', attrs)
        title_m = re.search(r'title="([^"]*)"', attrs)
        src = src_m.group(1) if src_m else ''
        alt = alt_m.group(1) if alt_m else ''
        title = f' "{title_m.group(1)}"' if title_m else ''
        return f"![{alt}]({src}{title})"
    text = re.sub(r'<img([^>]*)/?>',  img, text, flags=re.I)
    return text


def convert_blockquote(text: str) -> str:
    def bq(m):
        inner = re.sub(r'<p[^>]*>(.*?)</p>', r'\1\n', m.group(1), flags=re.S | re.I).strip()
        inner = re.sub(r'<[^>]+>', '', inner)
        lines = "\n".join(f"> {l}" for l in inner.splitlines())
        return f"\n{lines}\n"
    text = re.sub(r'<blockquote[^>]*>(.*?)</blockquote>', bq, text, flags=re.S | re.I)
    return text


def convert_lists(text: str) -> str:
    # ネストを考慮した再帰的リスト変換
    def process_ul(m, depth=0):
        items = re.findall(r'<li[^>]*>(.*?)</li>', m.group(1), flags=re.S | re.I)
        lines = []
        for item in items:
            # ネストされたリストを先に処理
            item = re.sub(r'<ul[^>]*>(.*?)</ul>',
                          lambda mm: process_ul(mm, depth + 1), item, flags=re.S | re.I)
            item = re.sub(r'<ol[^>]*>(.*?)</ol>',
                          lambda mm: process_ol(mm, depth + 1), item, flags=re.S | re.I)
            item = re.sub(r'<[^>]+>', '', item).strip()
            lines.append("  " * depth + f"- {item}")
        return "\n" + "\n".join(lines) + "\n"

    def process_ol(m, depth=0):
        items = re.findall(r'<li[^>]*>(.*?)</li>', m.group(1), flags=re.S | re.I)
        lines = []
        for idx, item in enumerate(items, 1):
            item = re.sub(r'<ul[^>]*>(.*?)</ul>',
                          lambda mm: process_ul(mm, depth + 1), item, flags=re.S | re.I)
            item = re.sub(r'<ol[^>]*>(.*?)</ol>',
                          lambda mm: process_ol(mm, depth + 1), item, flags=re.S | re.I)
            item = re.sub(r'<[^>]+>', '', item).strip()
            lines.append("  " * depth + f"{idx}. {item}")
        return "\n" + "\n".join(lines) + "\n"

    text = re.sub(r'<ul[^>]*>(.*?)</ul>', process_ul, text, flags=re.S | re.I)
    text = re.sub(r'<ol[^>]*>(.*?)</ol>', process_ol, text, flags=re.S | re.I)
    return text


def convert_tables(text: str) -> str:
    def table(m):
        rows_raw = re.findall(r'<tr[^>]*>(.*?)</tr>', m.group(1), flags=re.S | re.I)
        if not rows_raw:
            return m.group(0)
        rows = []
        is_header_row = []
        for row in rows_raw:
            ths = re.findall(r'<th[^>]*>(.*?)</th>', row, flags=re.S | re.I)
            tds = re.findall(r'<td[^>]*>(.*?)</td>', row, flags=re.S | re.I)
            cells = ths or tds
            cells = [re.sub(r'<[^>]+>', '', c).strip() for c in cells]
            rows.append(cells)
            is_header_row.append(bool(ths))

        if not rows:
            return m.group(0)

        col_count = max(len(r) for r in rows)
        # パディング
        rows = [r + [''] * (col_count - len(r)) for r in rows]

        lines = []
        for i, (row, is_hdr) in enumerate(zip(rows, is_header_row)):
            lines.append("| " + " | ".join(row) + " |")
            if is_hdr or (i == 0 and not any(is_header_row)):
                lines.append("|" + "|".join(["---"] * col_count) + "|")
        return "\n" + "\n".join(lines) + "\n"

    text = re.sub(r'<table[^>]*>(.*?)</table>', table, text, flags=re.S | re.I)
    # thead/tbody/tfoot は除去（中身は残す）
    text = re.sub(r'</?(?:thead|tbody|tfoot)[^>]*>', '', text, flags=re.I)
    return text


def convert_hr(text: str) -> str:
    return re.sub(r'<hr[^>]*/?>',  '\n---\n', text, flags=re.I)


def convert_br(text: str) -> str:
    return re.sub(r'<br\s*/?>', '  \n', text, flags=re.I)


def convert_paragraphs(text: str) -> str:
    text = re.sub(r'<p[^>]*>(.*?)</p>',
                  lambda m: f"\n{m.group(1).strip()}\n",
                  text, flags=re.S | re.I)
    return text


def convert_div_section(text: str) -> str:
    """div / section / article / main などのブロック要素を改行に変換"""
    text = re.sub(r'</?(?:div|section|article|main|header|footer|aside|nav)[^>]*>',
                  '\n', text, flags=re.I)
    return text


def convert_span(text: str) -> str:
    """span はインライン要素なので中身だけ残す"""
    return re.sub(r'<span[^>]*>(.*?)</span>', r'\1', text, flags=re.S | re.I)


def remove_scripts_styles(text: str) -> str:
    """script / style タグとその内容を削除"""
    text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.S | re.I)
    text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.S | re.I)
    return text


def remove_comments(text: str) -> str:
    return re.sub(r'<!--.*?-->', '', text, flags=re.S)


def remove_remaining_tags(text: str) -> str:
    return re.sub(r'<[^>]+>', '', text)


# ── メイン変換関数 ────────────────────────────────────────────────────────────

def convert(html_text: str) -> str:
    """
    HTML文字列をMarkdown文字列に変換する。

    Parameters
    ----------
    html_text : str
        変換するHTML文字列

    Returns
    -------
    str
        Markdown文字列
    """
    # body 内だけ抽出（存在する場合）
    body_match = re.search(r'<body[^>]*>(.*?)</body>', html_text, flags=re.S | re.I)
    text = body_match.group(1) if body_match else html_text

    # 変換パイプライン（順序が重要）
    text = remove_comments(text)
    text = remove_scripts_styles(text)
    text = convert_code(text)         # コードを先に処理（内部タグを保護）
    text = convert_headings(text)
    text = convert_blockquote(text)
    text = convert_tables(text)
    text = convert_lists(text)
    text = convert_bold(text)
    text = convert_italic(text)
    text = convert_strikethrough(text)
    text = convert_links(text)
    text = convert_images(text)
    text = convert_hr(text)
    text = convert_br(text)
    text = convert_paragraphs(text)
    text = convert_div_section(text)
    text = convert_span(text)
    text = remove_remaining_tags(text)
    text = decode_entities(text)
    text = normalize(text)

    return text


def convert_file(input_path: str, output_path: str, encoding: str = "utf-8"):
    """HTMLファイルをMarkdownファイルに変換する"""
    src = Path(input_path)
    dst = Path(output_path)

    if not src.exists():
        print(f"[エラー] ファイルが見つかりません: {src}")
        sys.exit(1)

    html_text = src.read_text(encoding=encoding)
    md_text = convert(html_text)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(md_text, encoding=encoding)
    print(f"変換完了: {src} → {dst}")


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) == 1:
        # 引数なし：簡単なデモ
        sample = """
        <h1>サンプルページ</h1>
        <p>これは<strong>太字</strong>と<em>斜体</em>のテストです。</p>
        <h2>リスト</h2>
        <ul>
          <li>アイテム1</li>
          <li>アイテム2
            <ul><li>ネストされたアイテム</li></ul>
          </li>
        </ul>
        <h2>コード</h2>
        <pre><code class="language-python">print("Hello, World!")</code></pre>
        <p><a href="https://example.com">リンク</a>と<code>インラインコード</code></p>
        <table>
          <tr><th>名前</th><th>年齢</th></tr>
          <tr><td>太郎</td><td>30</td></tr>
        </table>
        <blockquote><p>引用テキスト</p></blockquote>
        """
        print("=== デモ出力 ===\n")
        print(convert(sample))

    elif len(sys.argv) == 2:
        # input.html → input.md
        src = Path(sys.argv[1])
        dst = src.with_suffix(".md")
        convert_file(str(src), str(dst))

    elif len(sys.argv) == 3:
        convert_file(sys.argv[1], sys.argv[2])

    else:
        print("使い方:")
        print("  python html_to_markdown.py                        # デモ実行")
        print("  python html_to_markdown.py input.html             # input.md に出力")
        print("  python html_to_markdown.py input.html output.md   # 出力先を指定")
        sys.exit(1)
