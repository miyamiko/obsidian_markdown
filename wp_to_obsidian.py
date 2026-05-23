#!/usr/bin/env python3
"""
WordPress Export XML → Obsidian Markdown コンバーター
使い方:
    python wp_to_obsidian.py <wordpress-export.xml> [出力先ディレクトリ]
"""

import xml.etree.ElementTree as ET
import os
import re
import sys
import html
import unicodedata
from datetime import datetime
from pathlib import Path

try:
    from markdownify import markdownify as md
    USE_MARKDOWNIFY = True
except ImportError:
    USE_MARKDOWNIFY = False
    print("[警告] markdownify がインストールされていません。")
    print("       pip install markdownify を実行するとHTML→Markdown変換の品質が向上します。")
    print("       今回は簡易変換で続行します。\n")


# ── XML名前空間 ──────────────────────────────────────────────────────────────
NS = {
    "content": "http://purl.org/rss/1.0/modules/content/",
    "wp":      "http://wordpress.org/export/1.2/",
    "dc":      "http://purl.org/dc/elements/1.1/",
    "excerpt": "http://wordpress.org/export/1.2/excerpt/",
}

# wp:export/1.1 にも対応
NS_ALT = {
    "content": "http://purl.org/rss/1.0/modules/content/",
    "wp":      "http://wordpress.org/export/1.1/",
    "dc":      "http://purl.org/dc/elements/1.1/",
    "excerpt": "http://wordpress.org/export/1.1/excerpt/",
}


def detect_ns(root) -> dict:
    """エクスポートバージョンに合わせた名前空間を返す"""
    for ns in (NS, NS_ALT):
        try:
            ch = root.find(".//channel/wp:wxr_version", ns)
            if ch is not None:
                return ns
        except Exception:
            pass
    return NS


# ── ファイル名のサニタイズ ────────────────────────────────────────────────────
def sanitize_filename(name: str, max_len: int = 100) -> str:
    """Obsidian で安全なファイル名に変換する"""
    # HTML エンティティをデコード
    name = html.unescape(name)
    # NFC 正規化（日本語対応）
    name = unicodedata.normalize("NFC", name)
    # ファイルシステムで使えない文字を置換
    name = re.sub(r'[\\/:*?"<>|#^[\]]', "_", name)
    # 先頭・末尾の空白とドットを除去
    name = name.strip(" .")
    # 長さ制限
    name = name[:max_len] if len(name) > max_len else name
    return name or "untitled"


# ── HTML → Markdown 変換 ─────────────────────────────────────────────────────
def html_to_markdown(html_content: str) -> str:
    """HTMLをMarkdownに変換する"""
    if not html_content:
        return ""

    if USE_MARKDOWNIFY:
        result = md(
            html_content,
            heading_style="ATX",
            bullets="-",
            strip=["script", "style"],
        )
    else:
        result = simple_html_to_md(html_content)

    # WordPress の <!-- wp:... --> ブロックコメントを除去
    result = re.sub(r"<!--\s*/?wp:[^>]*-->", "", result)
    # 3行以上の連続空行を2行に圧縮
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def simple_html_to_md(text: str) -> str:
    """markdownify がない場合の簡易変換"""
    text = html.unescape(text)
    # 見出し
    for i in range(6, 0, -1):
        text = re.sub(rf"<h{i}[^>]*>(.*?)</h{i}>", r"{'#'*i} \1\n", text, flags=re.S)
        text = re.sub(rf"<h{i}[^>]*>(.*?)</h{i}>",
                      lambda m, level=i: "#" * level + " " + m.group(1).strip() + "\n",
                      text, flags=re.S)
    # 太字・斜体
    text = re.sub(r"<strong[^>]*>(.*?)</strong>", r"**\1**", text, flags=re.S)
    text = re.sub(r"<b[^>]*>(.*?)</b>", r"**\1**", text, flags=re.S)
    text = re.sub(r"<em[^>]*>(.*?)</em>", r"*\1*", text, flags=re.S)
    text = re.sub(r"<i[^>]*>(.*?)</i>", r"*\1*", text, flags=re.S)
    # リンク・画像
    text = re.sub(r'<a[^>]+href="([^"]*)"[^>]*>(.*?)</a>', r"[\2](\1)", text, flags=re.S)
    text = re.sub(r'<img[^>]+src="([^"]*)"[^>]*alt="([^"]*)"[^>]*/?>',
                  r"![\2](\1)", text, flags=re.S)
    text = re.sub(r'<img[^>]+src="([^"]*)"[^>]*/?>',
                  r"![](\1)", text, flags=re.S)
    # コードブロック
    text = re.sub(r"<pre[^>]*><code[^>]*>(.*?)</code></pre>",
                  r"```\n\1\n```", text, flags=re.S)
    text = re.sub(r"<code[^>]*>(.*?)</code>", r"`\1`", text, flags=re.S)
    # リスト
    text = re.sub(r"<li[^>]*>(.*?)</li>", r"- \1", text, flags=re.S)
    text = re.sub(r"</?[uo]l[^>]*>", "\n", text, flags=re.S)
    # 段落・改行
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<p[^>]*>(.*?)</p>", r"\1\n\n", text, flags=re.S)
    # blockquote
    text = re.sub(r"<blockquote[^>]*>(.*?)</blockquote>",
                  lambda m: "\n".join("> " + l for l in m.group(1).strip().splitlines()) + "\n",
                  text, flags=re.S)
    # 残タグ除去
    text = re.sub(r"<[^>]+>", "", text)
    return text


# ── カテゴリ・タグ取得 ────────────────────────────────────────────────────────
def get_taxonomies(item):
    """記事のカテゴリとタグのリストを返す"""
    categories, tags = [], []
    for cat in item.findall("category"):
        domain = cat.get("domain", "")
        nicename = cat.get("nicename", "")
        text = (cat.text or "").strip()
        if not text:
            continue
        if domain == "category":
            categories.append(text)
        elif domain == "post_tag":
            tags.append(text)
    return categories, tags


# ── メタデータ取得 ────────────────────────────────────────────────────────────
def get_post_meta(item, ns: dict) -> dict:
    """wp:postmeta から主要なメタ情報を取得する"""
    meta = {}
    for pm in item.findall("wp:postmeta", ns):
        key_el = pm.find("wp:meta_key", ns)
        val_el = pm.find("wp:meta_value", ns)
        if key_el is not None and val_el is not None:
            meta[key_el.text or ""] = val_el.text or ""
    return meta


# ── フロントマター生成 ────────────────────────────────────────────────────────
def build_frontmatter(data: dict) -> str:
    """YAML フロントマターを生成する"""
    lines = ["---"]

    def yaml_str(val: str) -> str:
        """YAML 文字列をクォートする"""
        val = val.replace('"', '\\"')
        return f'"{val}"'

    def yaml_list(items: list) -> str:
        if not items:
            return "[]"
        return "\n" + "\n".join(f'  - {yaml_str(i)}' for i in items)

    if data.get("title"):
        lines.append(f'title: {yaml_str(data["title"])}')
    if data.get("date"):
        lines.append(f'date: {data["date"]}')
    if data.get("modified"):
        lines.append(f'modified: {data["modified"]}')
    if data.get("status"):
        lines.append(f'status: {data["status"]}')
    if data.get("post_type"):
        lines.append(f'type: {data["post_type"]}')
    if data.get("slug"):
        lines.append(f'slug: {data["slug"]}')
    if data.get("link"):
        lines.append(f'link: {data["link"]}')
    if data.get("author"):
        lines.append(f'author: {yaml_str(data["author"])}')
    if data.get("categories"):
        lines.append(f'categories:{yaml_list(data["categories"])}')
    if data.get("tags"):
        lines.append(f'tags:{yaml_list(data["tags"])}')
    if data.get("excerpt"):
        excerpt = data["excerpt"].replace("\n", " ").strip()
        if excerpt:
            lines.append(f'excerpt: {yaml_str(excerpt[:300])}')
    if data.get("wp_id"):
        lines.append(f'wp_id: {data["wp_id"]}')

    lines.append("---")
    return "\n".join(lines)


# ── 日付のフォーマット ────────────────────────────────────────────────────────
def format_date(date_str: str) -> str:
    """WordPress の日付文字列を ISO 8601 に変換する"""
    if not date_str or date_str.startswith("0000"):
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%a, %d %b %Y %H:%M:%S +0000"):
        try:
            dt = datetime.strptime(date_str.strip(), fmt)
            return dt.strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
    return date_str


# ── 1記事の変換 ──────────────────────────────────────────────────────────────
def convert_item(item, ns: dict) -> tuple[str, str, str]:
    """
    Returns: (post_type, filename_without_ext, markdown_content)
    """
    def get(tag, default=""):
        el = item.find(tag) if ":" not in tag else item.find(tag, ns)
        if el is None:
            return default
        return (el.text or "").strip()

    title      = html.unescape(get("title") or "untitled")
    link       = get("link")
    pub_date   = format_date(get("pubDate"))
    post_date  = format_date(get("wp:post_date", ns))
    modified   = format_date(get("wp:post_modified", ns))
    status     = get("wp:status", ns)
    post_type  = get("wp:post_type", ns)
    slug       = get("wp:post_name", ns)
    wp_id      = get("wp:post_id", ns)
    author     = get("dc:creator", {"dc": "http://purl.org/dc/elements/1.1/"})
    content_raw = item.find("content:encoded", ns)
    content_raw = (content_raw.text or "") if content_raw is not None else ""
    excerpt_raw = item.find("excerpt:encoded", ns)
    excerpt_raw = (excerpt_raw.text or "") if excerpt_raw is not None else ""

    categories, tags = get_taxonomies(item)
    use_date = post_date or pub_date

    frontmatter = build_frontmatter({
        "title":      title,
        "date":       use_date,
        "modified":   modified,
        "status":     status,
        "post_type":  post_type,
        "slug":       slug,
        "link":       link,
        "author":     author,
        "categories": categories,
        "tags":       tags,
        "excerpt":    html_to_markdown(excerpt_raw),
        "wp_id":      wp_id,
    })

    body = html_to_markdown(content_raw)

    markdown = f"{frontmatter}\n\n# {title}\n\n{body}\n"
    filename = sanitize_filename(title)

    return post_type, filename, markdown


# ── メイン処理 ───────────────────────────────────────────────────────────────
def convert(xml_path: str, output_dir: str = "obsidian_export"):
    """WordPress XML をパースして Markdown ファイルを出力する"""
    xml_path = Path(xml_path)
    if not xml_path.exists():
        print(f"[エラー] ファイルが見つかりません: {xml_path}")
        sys.exit(1)

    print(f"読み込み中: {xml_path}")
    tree = ET.parse(xml_path)
    root = tree.getroot()
    ns = detect_ns(root)

    channel = root.find("channel")
    if channel is None:
        print("[エラー] <channel> 要素が見つかりません。有効な WordPress エクスポートファイルか確認してください。")
        sys.exit(1)

    output_root = Path(output_dir)

    # 対応する投稿タイプとフォルダのマッピング
    type_dirs = {
        "post":       "posts",
        "page":       "pages",
        "attachment": "attachments",
    }

    counters = {k: 0 for k in type_dirs}
    counters["other"] = 0
    skipped = 0
    errors = 0

    items = channel.findall("item")
    total = len(items)
    print(f"投稿数: {total} 件\n")

    for i, item in enumerate(items, 1):
        try:
            post_type, filename, content = convert_item(item, ns)

            # フォルダを決定
            folder_name = type_dirs.get(post_type, f"other_{post_type}" if post_type else "other")
            out_dir = output_root / folder_name
            out_dir.mkdir(parents=True, exist_ok=True)

            # 重複ファイル名の処理
            out_path = out_dir / f"{filename}.md"
            if out_path.exists():
                stem = filename
                for suffix in range(2, 9999):
                    out_path = out_dir / f"{stem}_{suffix}.md"
                    if not out_path.exists():
                        break

            out_path.write_text(content, encoding="utf-8")

            key = post_type if post_type in type_dirs else "other"
            counters[key] = counters.get(key, 0) + 1

            # 進捗表示
            if i % 50 == 0 or i == total:
                print(f"  [{i}/{total}] 変換中...")

        except Exception as e:
            errors += 1
            print(f"  [警告] item #{i} の変換中にエラー: {e}")

    # サマリー
    print("\n─────────────────────────────────")
    print(f"変換完了！　出力先: {output_root.resolve()}")
    print(f"  投稿 (post)      : {counters.get('post', 0)} 件")
    print(f"  ページ (page)    : {counters.get('page', 0)} 件")
    print(f"  添付 (attachment): {counters.get('attachment', 0)} 件")
    print(f"  その他           : {counters.get('other', 0)} 件")
    if errors:
        print(f"  エラー           : {errors} 件")
    print("─────────────────────────────────\n")
    print("Obsidian でのインポート方法:")
    print(f"  1. Obsidian の「設定」→「ファイルとリンク」でVaultのルートを確認")
    print(f"  2. {output_root.resolve()} フォルダを Vault にコピーまたは移動")
    print(f"  3. Obsidian を再起動するとファイルが表示されます")


# ── エントリーポイント ────────────────────────────────────────────────────────
if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("使い方: python wp_to_obsidian.py <wordpress-export.xml> [出力先ディレクトリ]")
        print("例:     python wp_to_obsidian.py wordpress.2024-01-01.xml ./my_obsidian_vault")
        sys.exit(1)

    xml_file   = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) >= 3 else "obsidian_export"
    convert(xml_file, output_dir)
