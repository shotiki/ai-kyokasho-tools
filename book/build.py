#!/usr/bin/env python3
"""「AI時代のシステム開発術」上・中・下巻のHTMLを生成する。

使い方:  python3 book/build.py
  入力:  book/toc.json            目次（部・章・節、巻の割り当て）
         book/src/<節番号>.md     原稿（Markdown）。なければ <節番号>.html（本文のHTML断片）
         book/img/<節番号>/*.png  図解（fig<節番号>-<連番>.png）
         book/figures.json        図番号 → 図のタイトル
  出力:  book/index.html, book/vol1.html, book/vol2.html, book/vol3.html

原稿がない節は目次だけを「執筆中」として表示する。原稿を足して再実行すれば反映される。
標準ライブラリだけで動く。
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
FIXED = {"この節で学ぶこと", "前回の確認問題の答え合わせ", "AI時代の視点", "重要用語", "まとめ", "確認問題"}


# ---------- Markdown（原稿で使っている範囲だけ） ----------
def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return s


def md_to_html(md):
    out, para, lst, table = [], [], None, []

    def flush():
        nonlocal para, lst, table
        if para:
            out.append("<p>" + "<br>".join(inline(x) for x in para) + "</p>")
            para = []
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(f"<li>{inline(i)}</li>" for i in items) + f"</{tag}>")
            lst = None
        if table:
            rows = [r for r in table if not re.match(r"^\|\s*-", r)]
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            h = "<tr>" + "".join(f"<th>{inline(c)}</th>" for c in cells[0]) + "</tr>"
            b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in cells[1:])
            out.append(f'<div class="tbl"><table><thead>{h}</thead><tbody>{b}</tbody></table></div>')
            table = []

    for line in md.splitlines():
        s = line.rstrip()
        if not s.strip():
            flush()
            continue
        m = re.match(r"^(#{2,4})\s+(.*)$", s)
        if m:
            flush()
            lv = len(m.group(1))  # ### → h3（節の中の小見出し）
            out.append(f"<h{min(lv,4)}>{inline(m.group(2))}</h{min(lv,4)}>")
            continue
        if s.startswith("|"):
            if para or lst:
                flush()
            table.append(s)
            continue
        m = re.match(r"^\s*[-*]\s+(.*)$", s)
        n = re.match(r"^\s*\d+\.\s+(.*)$", s)
        if m or n:
            tag = "ul" if m else "ol"
            if para or table:
                flush()
            if lst and lst[0] != tag:
                flush()
            if not lst:
                lst = (tag, [])
            lst[1].append((m or n).group(1))
            continue
        if lst:
            flush()
        para.append(s.strip())
    flush()
    return "\n".join(out)


def clean_fragment(h):
    """note用のHTML断片を整える（<li><p>…</p></li> → <li>…</li> など）。"""
    h = re.sub(r"<li>\s*<p>(.*?)</p>\s*</li>", r"<li>\1</li>", h, flags=re.S)
    h = re.sub(r"<h2>(.*?)</h2>", r"<h3>\1</h3>", h, flags=re.S)
    return h


# ---------- 節の本文を組み立てる ----------
def split_blocks(body):
    """h3 で区切って [(見出し, html)] にする。先頭の見出しなし部分は ('', html)。"""
    parts = re.split(r"(<h3>.*?</h3>)", body, flags=re.S)
    blocks = [("", parts[0])] if parts[0].strip() else []
    for i in range(1, len(parts), 2):
        title = re.sub(r"<[^>]+>", "", parts[i]).strip()
        blocks.append((title, parts[i + 1]))
    return blocks


def bigrams(s):
    s = re.sub(r"[\s、。・：:「」（）()]", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def place_figures(blocks, figs):
    """図を、タイトルがいちばん近い小見出しの末尾に置く。近いものがなければ「AI時代の視点」の前。"""
    slots = {i: [] for i in range(len(blocks))}
    cand = [i for i, (t, _) in enumerate(blocks) if t and t not in FIXED]
    fallback = next((i for i, (t, _) in enumerate(blocks) if t == "AI時代の視点"), len(blocks)) - 1
    last = 0  # 図は番号順に並ぶよう、前の図より後ろにだけ置く
    for fid, title, src in figs:
        tb = bigrams(title)
        best, score = None, 0
        for i in cand:
            if i < last:
                continue
            sc = len(tb & bigrams(blocks[i][0] + blocks[i][1][:400]))
            if sc > score:
                best, score = i, sc
        pos = best if best is not None else max(fallback, last, 0)
        slots[pos].append((fid, title, src))
        last = pos
    return slots


def figure_html(fid, title, src, color):
    no = "図" + fid[3:]
    return (f'<figure class="fig"><a href="{src}" target="_blank" rel="noopener" title="図を拡大して開く"><img src="{src}" alt="{html.escape(no + "　" + title)}" loading="lazy" decoding="async"></a>'
            f'<figcaption><span class="fno" style="--c:{color}">{no}</span>{html.escape(title)}</figcaption></figure>')


def render_section(num, title, color, figtitles):
    md = os.path.join(ROOT, "src", f"{num}.md")
    fr = os.path.join(ROOT, "src", f"{num}.html")
    if os.path.exists(md):
        body = md_to_html(open(md, encoding="utf-8").read())
    elif os.path.exists(fr):
        body = clean_fragment(open(fr, encoding="utf-8").read())
    else:
        return None
    imgdir = os.path.join(ROOT, "img", num)
    figs = []
    if os.path.isdir(imgdir):
        for f in sorted(os.listdir(imgdir), key=lambda x: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", x)]):
            if f.endswith(".png"):
                fid = f[:-4]
                figs.append((fid, figtitles.get(fid, ""), f"img/{num}/{f}"))
    blocks = split_blocks(body)
    slots = place_figures(blocks, figs) if figs else {}
    out = []
    for i, (t, h) in enumerate(blocks):
        cls = {
            "この節で学ぶこと": "box learn", "前回の確認問題の答え合わせ": "box recap",
            "AI時代の視点": "box ai", "重要用語": "box terms", "まとめ": "box summary", "確認問題": "box quiz",
        }.get(t)
        inner = (f"<h3>{html.escape(t)}</h3>" if t else "") + h
        if t == "重要用語":
            inner = re.sub(r"<li><strong>(.*?)</strong>\s*[：:]\s*(.*?)</li>", r'<li><dfn>\1</dfn><span>\2</span></li>', inner, flags=re.S)
        if t == "AI時代の視点":
            inner = inner.replace("<h3>AI時代の視点</h3>", '<h3><span class="ai-badge">AI</span>AI時代の視点</h3>')
        out.append(f'<div class="{cls}">{inner}</div>' if cls else inner)
        for fid, ft, src in slots.get(i, []):
            out.append(figure_html(fid, ft, src, color))
    return "\n".join(out), len(figs)


# ---------- ページ ----------
CSS = open(os.path.join(ROOT, "book.css"), encoding="utf-8").read()


def page(title, desc, body, nav=""):
    return f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;700;900&family=Noto+Serif+JP:wght@400;700&display=swap" rel="stylesheet">
<style>
{CSS}
</style>
</head>
<body>
{nav}
{body}
<script>
// 目次の現在位置をハイライト
(function(){{var links=document.querySelectorAll('.side a[href^="#s"]');if(!links.length||!('IntersectionObserver' in window))return;
var map={{}};links.forEach(function(a){{map[a.getAttribute('href').slice(1)]=a}});
var io=new IntersectionObserver(function(es){{es.forEach(function(e){{if(e.isIntersecting){{links.forEach(function(a){{a.classList.remove('on')}});var a=map[e.target.id];if(a){{a.classList.add('on');}}}}}})}},{{rootMargin:'-10% 0px -80% 0px'}});
document.querySelectorAll('section.sec').forEach(function(s){{io.observe(s)}});
var t=document.querySelector('.toc-toggle'),side=document.querySelector('.side');if(t&&side){{t.addEventListener('click',function(){{side.classList.toggle('open')}});side.addEventListener('click',function(e){{if(e.target.tagName==='A')side.classList.remove('open')}})}}
}})();
</script>
</body>
</html>
"""


def sid(num):
    return "s" + num.replace("終", "end")


def build():
    toc = json.load(open(os.path.join(ROOT, "toc.json"), encoding="utf-8"))
    figtitles = json.load(open(os.path.join(ROOT, "figures.json"), encoding="utf-8"))
    parts = {p["id"]: p for p in toc["parts"]}
    book = toc["title"]
    all_nums = [s[0] for p in toc["parts"] for c in p["chapters"] for s in c["sections"]]
    stats = {}

    vols = toc["volumes"]
    for vi, vol in enumerate(vols):
        side, main = [], []
        written = total = nfig = 0
        for pid in vol["parts"]:
            p = parts[pid]
            color = p["color"]
            pslug = "p" + str(list(parts).index(pid))
            side.append(f'<li class="sp" style="--c:{color}"><a href="#{pslug}">{html.escape(p["title"])}</a><ul>')
            main.append(f'<header class="part" id="{pslug}" style="--c:{color}"><div class="part-in"><h2>{html.escape(p["title"])}</h2>'
                        + (f'<p>{html.escape(p["lead"])}</p>' if p.get("lead") else "") + "</div></header>")
            if p.get("appendix"):
                md = open(os.path.join(ROOT, "src", p["appendix"]), encoding="utf-8").read()
                main.append(f'<section class="sec appendix" style="--c:{color}">{md_to_html(md)}</section>')
            for ci, ch in enumerate(p["chapters"]):
                if ch["title"]:
                    cslug = f"{pslug}c{ci}"
                    side.append(f'<li class="sc"><a href="#{cslug}">{html.escape(ch["title"])}</a></li>')
                    main.append(f'<div class="chapter" id="{cslug}" style="--c:{color}"><h2>{html.escape(ch["title"])}</h2>'
                                f'<p class="aim"><span>この章の狙い</span>{html.escape(ch["aim"])}</p>'
                                '<ol class="ch-toc">' + "".join(
                                    f'<li><a href="#{sid(n)}"><b>{n}</b>{html.escape(t)}</a></li>' for n, t in ch["sections"]) + "</ol></div>")
                elif ch.get("aim"):
                    main.append(f'<div class="chapter bare" style="--c:{color}"><p class="aim"><span>狙い</span>{html.escape(ch["aim"])}</p></div>')
                for num, title in ch["sections"]:
                    total += 1
                    r = render_section(num, title, color, figtitles)
                    idx = all_nums.index(num) + 1
                    head = (f'<div class="sec-head"><span class="sno">{num}</span><h2>{html.escape(title)}</h2>'
                            f'<span class="sn">全85回中 第{idx}回</span></div>')
                    if r:
                        written += 1
                        nfig += r[1]
                        side.append(f'<li class="ss"><a href="#{sid(num)}"><b>{num}</b>{html.escape(title)}</a></li>')
                        main.append(f'<section class="sec" id="{sid(num)}" style="--c:{color}">{head}<div class="prose">{r[0]}</div></section>')
                    else:
                        side.append(f'<li class="ss todo"><a href="#{sid(num)}"><b>{num}</b>{html.escape(title)}</a></li>')
                        main.append(f'<section class="sec todo" id="{sid(num)}" style="--c:{color}">{head}<p class="wip">この節は執筆中です。</p></section>')
            side.append("</ul></li>")
        stats[vol["id"]] = (written, total, nfig)
        prev = vols[vi - 1] if vi > 0 else None
        nxt = vols[vi + 1] if vi + 1 < len(vols) else None
        pager = '<nav class="pager">' + (
            f'<a href="{prev["id"]}.html">← {prev["label"]}「{prev["name"]}」</a>' if prev else '<span></span>') + (
            '<a href="index.html">表紙へ</a>') + (
            f'<a href="{nxt["id"]}.html">{nxt["label"]}「{nxt["name"]}」 →</a>' if nxt else '<span></span>') + "</nav>"
        topbar = (f'<div class="topbar"><a class="home" href="index.html">{html.escape(book)}</a>'
                  f'<span class="vol">{vol["label"]}「{vol["name"]}」</span>'
                  '<button class="toc-toggle" type="button" aria-label="目次を開く">目次</button></div>')
        cover = (f'<header class="vol-cover" style="--c:{parts[vol["parts"][0]]["color"]}"><p class="series">{html.escape(book)}</p>'
                 f'<h1>{vol["label"]}<span>「{vol["name"]}」</span></h1>'
                 f'<p class="range">{"＋".join(vol["parts"])}　／　こんな人に：{html.escape(vol["reader"])}</p>'
                 f'<p class="count">執筆済み {written} / {total} 節・図解 {nfig} 点</p></header>')
        body = (topbar + '<div class="layout"><aside class="side"><nav><p class="side-h">目次</p><ul>' + "".join(side)
                + '</ul></nav></aside><main class="book">' + cover + "\n".join(main) + pager + "</main></div>")
        title = f'{vol["label"]}「{vol["name"]}」｜{book}'
        with open(os.path.join(ROOT, vol["id"] + ".html"), "w", encoding="utf-8") as f:
            f.write(page(title, f'{book} {vol["label"]}（{"・".join(vol["parts"])}）', body))

    # 表紙（巻の一覧）
    w_all = sum(v[0] for v in stats.values())
    cards = []
    for vol in vols:
        w, t, nf = stats[vol["id"]]
        color = parts[vol["parts"][0]]["color"]
        plist = "".join(f'<li style="--c:{parts[p]["color"]}">{html.escape(parts[p]["title"])}</li>' for p in vol["parts"])
        cards.append(f'<a class="vcard" href="{vol["id"]}.html" style="--c:{color}"><span class="vl">{vol["label"]}</span>'
                     f'<h2>{vol["name"]}</h2><ul>{plist}</ul><p class="who">こんな人に：{html.escape(vol["reader"])}</p>'
                     f'<div class="bar"><i style="width:{w / t * 100:.1f}%"></i></div><p class="cnt">執筆済み {w} / {t} 節</p></a>')
    body = (f'<main class="cover"><p class="series">連載「{html.escape(book)}」原稿</p><h1>{html.escape(book)}</h1>'
            '<p class="lead">システム開発の基本と、AIの活用法を、教科書のように部・章・節で体系的に学ぶ本です。全5部21章・85節。</p>'
            f'<div class="prog"><div class="bar"><i style="width:{w_all / len(all_nums) * 100:.1f}%"></i></div>'
            f'<p>全体の進み具合：{w_all} / {len(all_nums)} 節</p></div>'
            f'<div class="vcards">{"".join(cards)}</div>'
            '<p class="note">原稿は執筆途中です。まだ書いていない節は、目次だけを表示しています。</p></main>')
    with open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page(book, f"{book}（上・中・下巻）の原稿", body))
    for k, v in stats.items():
        print(f"{k}: {v[0]}/{v[1]} 節, 図 {v[2]}")


if __name__ == "__main__":
    build()
