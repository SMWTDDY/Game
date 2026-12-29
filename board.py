"""A self-contained, escaped local status page with relative clip links."""
from datetime import datetime
from html import escape
import os
from urllib.parse import quote


def stamp(ts):
    return datetime.fromtimestamp(ts).strftime("%m/%d %H:%M")


def label(txt):
    return escape(str(txt), quote=True)


def publish(output, status, games, rows, ranking, clips, warnings, search, failures, recent):
    now = datetime.now().strftime("%Y / %m / %d　%H:%M:%S")
    counts = [("已试玩",len(rows)),("待首轮",len(games.keys()-rows.keys())),
              ("累计对局",sum(r["plays"] for r in rows.values())),("静音集锦",len(clips))]
    numbers = "".join(f"<div><span>{k}</span><b>{n:,}</b></div>" for k,n in counts)
    tags = {"win":"通关", "record":"新纪录", "fail":"翻车"}
    cards = ""
    for clip in clips[:12]:
        game = clip["game"]
        path = quote(clip["file"])
        cards += f"""<a class="clip {clip['kind']}" href="./游戏集锦/{path}">
        <small>▶　{tags[clip['kind']]}　·　{stamp(clip['ts'])}</small>
        <strong>{label(rows.get(game,{}).get('title',game))}</strong>
        <span>{label(clip['detail'])}</span></a>"""
    def entry(k, rank):
        r = rows[k]
        name = label(r["title"])
        url = games.get(k,{}).get("url","")
        if url.startswith("https://github.com/"):
            name = f'<a target="_blank" rel="noreferrer" href="{label(url)}">{name}</a>'
        note = "通关" if r["won"] else "触顶" if r["capped"] else f'{r["best_ticks"]/60:.2f} s'
        return (f'<tr><td>{rank:02d}</td><th>{name}</th><td>{r["plays"]}</td>'
                f'<td>{note}</td><td>{r["best_score"]:,.0f}</td></tr>')
    def table(order):
        return ("<div class=scroll><table><thead><tr><td>#</td><th>游戏 · 点名称看来源</th><td>局数</td>"
                "<td>最长存活</td><td>最高分</td></tr></thead><tbody>"+
                "".join(entry(k,i) for i,k in enumerate(order,1))+"</tbody></table></div>")
    log = "".join(f'<li><time>{stamp(r["ts"])}</time><b>{label(r["title"])}</b>'
                  f'<span>{r["score"]:,.0f} 分 · {r["ticks"]/60:.2f} s</span></li>' for r in recent)
    notes = "".join(f"<p>{label(w)}</p>" for w in warnings)
    if failures:
        notes += "<p>已隔离，稍后重试　"+"、".join(label(r["game"]) for r in failures)+"</p>"
    page = """<!doctype html><html lang=zh-CN><meta charset=utf-8>
    <meta name=viewport content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>夜场街机 · 挑战记录</title>
    <style>
    *{box-sizing:border-box}body{margin:0;background:#10161d;color:#ecf2f7;font:15px/1.6 'Microsoft YaHei',sans-serif}
    main{max-width:1100px;margin:auto;padding:42px 26px 60px}
    header,.metrics,.grid,li,section{display:grid;gap:14px}header{grid-template-columns:1fr auto;align-items:center}
    small,td,time,.metrics b{font-family:Consolas,'Microsoft YaHei',monospace;font-variant-numeric:tabular-nums}
    small{letter-spacing:1.2px;color:#9eeacf}h1,h2,p{margin:0}h1{font-size:clamp(28px,4vw,47px);letter-spacing:2px}
    p,span,time,thead{color:#a8b9c6}h2{font-size:20px;margin:32px 0 12px}
    .status{font-size:14px;border-left:3px solid #a1edcc;padding-left:14px}.status b{color:#a1edcc}
    .metrics{margin:30px 0;grid-template-columns:repeat(4,1fr);gap:1px;background:#34424d;border:1px solid #34424d}
    .metrics div{background:#18232d;padding:15px 22px}.metrics b{display:block;font-size:35px}
    a{color:inherit;text-decoration:none}a:hover{color:#9eeacf;text-decoration:underline}
    .grid{grid-template-columns:repeat(3,1fr)}.clip{padding:16px 19px;background:#1c2a33;border-radius:10px;border-top:3px solid #a1edcc}
    .clip strong{display:block;font-size:21px;margin:8px 0;overflow-wrap:anywhere}
    .fail{border-color:#ffa886}.fail small{color:#ffa886}.clip:hover{background:#263845;text-decoration:none}
    section{grid-template-columns:1.45fr 1fr;gap:30px}article{min-width:0}.scroll{overflow:auto}
    table{border-collapse:collapse;width:100%;white-space:nowrap;font-size:14px}
    th,td,li{padding:10px 6px;border-bottom:1px solid #2c3a45;text-align:right}th{text-align:left}
    td:first-child{text-align:left;color:#93abbd}ol{padding:0;margin:0}li{grid-template-columns:auto 1fr auto;text-align:left;align-items:center;font-size:13px}
    li b{overflow-wrap:anywhere}li span{white-space:nowrap}summary{cursor:pointer;color:#a1edcc}details,footer{margin-top:28px}
    footer{padding-top:18px;border-top:1px solid #34424d}footer p,article p{font-size:13px;margin-top:10px}
    @media(max-width:830px){main{padding:24px 16px}header,section{grid-template-columns:1fr}.grid,.metrics{grid-template-columns:repeat(2,1fr)}section{gap:0}}
    @media(max-width:510px){.grid{grid-template-columns:1fr}th,td{font-size:12px;padding:8px 3px}}
    </style><main>"""
    page += f"""<header><div><small>ARCADE　/　LOCAL LEAGUE</small><h1>夜场街机</h1></div>
    <div class=status><b>{label(status)}</b><p>更新于 {now}　·　刷新查看最新结果</p></div></header>
    <div class=metrics>{numbers}</div><p>游戏库 {len(games)} 款　·　上次检索 {label(search)}</p>{notes}
    <h2>精彩回放　<small><a href="./游戏集锦/">查看全部 ↗</a></small></h2>
    <div class=grid>{cards or '<p>正在等一个值得回放的瞬间。</p>'}</div>
    <section><article><h2>当前最难</h2>{table(ranking[:8])}
    <p>按各游戏历史最长存活时间从短到长排。至少 3 局，已通关、曾达到时限和疑似启动失败的游戏不参排。适用于当前策略，局数会影响结果。</p></article>
    <article><h2>最近对局</h2><ol>{log}</ol></article></section>
    <details><summary>查看全部 {len(rows)} 款已玩游戏</summary>{table(sorted(rows,key=lambda k:rows[k]['title']))}</details>
    <footer><p>接通电源且键鼠空闲满 3 分钟才开局。后台每 5 分钟检查一次。使用同目录的暂停和恢复脚本可切换运行状态。</p>
    <p>游戏画面在本机单独录制。集锦每天最多 8 条，总量接近 2 GiB 时暂停剪辑，已有视频会保留。</p></footer></main></html>"""
    tmp = output/"小游戏后台.tmp"
    tmp.write_text(page,encoding="utf-8")
    os.replace(tmp,output/"小游戏后台.html")
