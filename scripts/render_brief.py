#!/usr/bin/env python3
"""乐也婚礼 · 内部视觉创意简报渲染器（HTML + 高清长图 PNG + PDF）。

纯 Python 标准库实现核心逻辑，零第三方依赖即可在 macOS 开箱即用；
若开启 --generate-images 且配置了 BEIDIAONIU_API_KEY / OPENAI_API_KEY，
自动调用中转站生图模型生成主舞台与迎宾区概念参考图。
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_IMAGE_BASE_URL = "https://ai.beidiaoniu.com/v1"
DEFAULT_IMAGE_MODEL = "doubao-seedream-5.0-pro"

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
]


def esc(value: Any) -> str:
    """安全转义 HTML 文本。"""
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def find_chrome() -> str | None:
    """查找本机可用的 Chrome / Chromium 内核浏览器。"""
    for candidate in CHROME_CANDIDATES:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def parse_env_file(env_path: Path) -> dict[str, str]:
    """安全解析 .env 文件中的键值对，不打印或泄露敏感内容。"""
    result: dict[str, str] = {}
    if not env_path.exists():
        return result
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                result[key] = val
    except OSError:
        return result
    return result


def load_api_credentials(
    cli_key: str = "",
    cli_base: str = "",
) -> tuple[str, str]:
    """按优先级自动获取中转站 API Key 与 Base URL（零配置适配老板 Mac mini）。"""
    hermes_env = parse_env_file(Path.home() / ".hermes" / ".env")
    api_key = (
        cli_key
        or os.getenv("BEIDIAONIU_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or hermes_env.get("BEIDIAONIU_API_KEY")
        or hermes_env.get("OPENAI_API_KEY")
        or hermes_env.get("API_KEY")
        or ""
    )
    base_url = (
        cli_base
        or os.getenv("BEIDIAONIU_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or hermes_env.get("BEIDIAONIU_BASE_URL")
        or hermes_env.get("OPENAI_BASE_URL")
        or DEFAULT_IMAGE_BASE_URL
    )
    return api_key.strip(), base_url.strip()


def _post_image_request(
    endpoint: str,
    api_key: str,
    body_obj: dict[str, Any],
    save_path: Path,
) -> Path | None:
    """发送单次生图请求并保存本地图片。"""
    payload = json.dumps(body_obj).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=110) as resp:
        resp_data = json.loads(resp.read().decode("utf-8"))
    item = (resp_data.get("data") or [{}])[0]
    if item.get("b64_json"):
        save_path.write_bytes(base64.b64decode(item["b64_json"]))
        return save_path
    if item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=60) as img_resp:
            save_path.write_bytes(img_resp.read())
        return save_path
    return None


def generate_concept_image(
    prompt: str,
    save_path: Path,
    api_key: str,
    base_url: str,
    model: str,
    is_logo: bool = False,
    ref_image_paths: list[Path] | None = None,
) -> Path | None:
    """调用中转站图片接口生成概念参考图或 Logo 草图（支持垫图与三层重试兜底）。"""
    endpoint = base_url.rstrip("/") + "/images/generations"
    preferred_size = "1024x1024" if is_logo else "1024x768"

    ref_uris: list[str] = []
    for p in (ref_image_paths or [])[:2]:
        if p.exists() and p.is_file():
            ref_uris.append(image_to_data_uri(p))

    attempts: list[dict[str, Any]] = []
    if ref_uris and not is_logo:
        attempts.append(
            {
                "model": model,
                "prompt": prompt,
                "image": ref_uris[0] if len(ref_uris) == 1 else ref_uris,
                "n": 1,
                "size": preferred_size,
                "response_format": "b64_json",
            }
        )
    attempts.append(
        {
            "model": model,
            "prompt": prompt,
            "n": 1,
            "size": preferred_size,
            "response_format": "b64_json",
        }
    )
    attempts.append(
        {
            "model": model,
            "prompt": prompt,
            "n": 1,
        }
    )

    last_err: Exception | None = None
    for idx, body_obj in enumerate(attempts):
        try:
            saved = _post_image_request(endpoint, api_key, body_obj, save_path)
            if saved:
                return saved
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if idx == 0 and "image" in body_obj:
                print("[提示] 垫图参数不兼容，自动切换纯文生图重试...", file=sys.stderr)
            continue

    print(f"[警告] 概念图生成失败（已自动降级为构图占位卡）：{last_err}", file=sys.stderr)
    return None


def image_to_data_uri(path: Path) -> str:
    """将本地图片转为内嵌 Data URI，确保单文件 HTML 随处打开不破图。"""
    suffix = path.suffix.lower().lstrip(".") or "png"
    mime = "jpeg" if suffix in ("jpg", "jpeg") else suffix
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{mime};base64,{encoded}"


def build_html(
    data: dict[str, Any],
    image_map: dict[int, Path],
    ref_paths: list[Path] | None = None,
) -> str:
    """渲染高审美、杂志风中文视觉创意简报 HTML。"""
    meta = data.get("meta", {})
    red_alerts = data.get("red_alerts", [])
    budget_note = data.get("budget_audit_note", "")
    ref_decon = data.get("reference_deconstruction", {})
    big_idea = data.get("one_big_idea", {})
    palette = data.get("visual_palette", {})
    zones = data.get("spatial_zones", [])
    surprises = data.get("hidden_surprises", [])
    ab = data.get("ab_upsell", {})
    ppt = data.get("ppt_copy", {})
    quotes = data.get("raw_quotes", [])
    checklist = data.get("missing_checklist", [])

    # 1.5 参考图视觉解构 & 平替预警（V2.5 新增，支持附带客户参考图缩略对照）
    ref_decon_html = ""
    if ref_decon and (ref_decon.get("visual_codes") or ref_decon.get("gap_and_alternatives")):
        codes_li = "".join(f"<li>{esc(x)}</li>" for x in ref_decon.get("visual_codes", []))
        gaps_li = "".join(f"<li>{esc(x)}</li>" for x in ref_decon.get("gap_and_alternatives", []))
        ref_summary = ref_decon.get("summary", "")
        valid_refs = [p for p in (ref_paths or []) if p.exists()]
        if valid_refs:
            ref_thumb = f"""
            <div class="ref-thumb-box">
              <img class="ref-thumb-img" src="{image_to_data_uri(valid_refs[0])}" alt="客户风格参考图" />
              <div class="ref-thumb-cap">客户发来的风格参考图</div>
            </div>
            """
            inner_body = f"""
            <div class="ref-decon-with-img">
              {ref_thumb}
              <div class="ref-decon-stack">
                <div class="ref-col">
                  <div class="micro-label">客户真正喜欢的 3 个底层密码</div>
                  <ul class="ref-list">{codes_li}</ul>
                </div>
                <div class="ref-col ref-col-gap">
                  <div class="micro-label warn-txt">厅况 / 预算落差与乐也平替方案</div>
                  <ul class="ref-list">{gaps_li}</ul>
                </div>
              </div>
            </div>
            """
        else:
            inner_body = f"""
            <div class="ref-decon-grid">
              <div class="ref-col">
                <div class="micro-label">客户真正喜欢的 3 个底层密码</div>
                <ul class="ref-list">{codes_li}</ul>
              </div>
              <div class="ref-col ref-col-gap">
                <div class="micro-label warn-txt">厅况 / 预算落差与乐也平替方案</div>
                <ul class="ref-list">{gaps_li}</ul>
              </div>
            </div>
            """
        ref_decon_html = f"""
        <div class="ref-decon-card">
          <div class="ref-decon-head">
            <span>以图解图 · 客户参考图视觉解构 & 防翻车平替</span>
            {f'<span class="ref-sub">{esc(ref_summary)}</span>' if ref_summary else ''}
          </div>
          {inner_body}
        </div>
        """

    # 1. 顶部红黄警报区
    alerts_html = ""
    for item in red_alerts:
        alerts_html += f"""
        <div class="alert-card alert-danger">
          <div class="alert-badge">{esc(item.get("tag", "红线提醒"))}</div>
          <div class="alert-title">{esc(item.get("title", ""))}</div>
          <div class="alert-detail">{esc(item.get("detail", ""))}</div>
        </div>
        """
    if budget_note:
        alerts_html += f"""
        <div class="alert-card alert-warn">
          <div class="alert-badge warn-badge">预算口径核验提醒</div>
          <div class="alert-detail">{esc(budget_note)}</div>
        </div>
        """

    # 2. 风格标签与色卡
    style_tags = "".join(
        f'<span class="pill pill-good">✓ {esc(t)}</span>'
        for t in palette.get("style_keywords", [])
    )
    avoid_tags = "".join(
        f'<span class="pill pill-avoid">✕ {esc(t)}</span>'
        for t in palette.get("avoid_keywords", [])
    )
    colors_html = ""
    for c in palette.get("colors", []):
        hex_code = esc(c.get("hex", "#EDE8DF"))
        colors_html += f"""
        <div class="swatch-item">
          <div class="swatch-block" style="background:{hex_code};">
            <span class="swatch-ratio">{esc(c.get("ratio", ""))}</span>
          </div>
          <div class="swatch-meta">
            <div class="swatch-name">{esc(c.get("name", ""))}</div>
            <div class="swatch-hex">{hex_code}</div>
          </div>
        </div>
        """

    # 3. 概念参考图 / 构图指南卡（支持最多 4 张：Logo 草图 / 迎宾 / 主舞台 A / 主舞台 B）
    scenes_html = ""
    for idx, scene in enumerate(palette.get("concept_scenes", [])):
        img_path = image_map.get(idx)
        is_ab = bool(scene.get("is_ab_upgrade"))
        is_logo = bool(scene.get("is_logo"))
        card_cls = "concept-card concept-card-b" if is_ab else "concept-card"
        badge_html = '<span class="concept-badge-b">B 版加单升级</span>' if is_ab else (
            '<span class="concept-badge-logo">专属图形</span>' if is_logo else ""
        )
        if img_path and img_path.exists():
            img_cls = "concept-img concept-img-logo" if is_logo else "concept-img"
            media_block = f'<img class="{img_cls}" src="{image_to_data_uri(img_path)}" alt="{esc(scene.get("zone", ""))}"/>'
            note_block = f'<div class="concept-note">{esc(scene.get("composition_notes", ""))}</div>'
        else:
            media_block = f"""
            <div class="concept-placeholder">
              <div class="placeholder-top">待生图概念卡 · 配合 --generate-images 默认由 Seedream 5.0 出图</div>
              <div class="placeholder-comp"><strong>空间构图指引：</strong>{esc(scene.get("composition_notes", ""))}</div>
              <div class="placeholder-prompt"><span>AI 生图参考词：</span>{esc(scene.get("prompt", ""))}</div>
            </div>
            """
            note_block = ""
        scenes_html += f"""
        <div class="{card_cls}">
          <div class="concept-label-row">
            <span class="concept-label">{esc(scene.get("zone", ""))}</span>
            {badge_html}
          </div>
          {media_block}
          {note_block}
        </div>
        """

    # 4. 宾客动线空间拆解
    zones_html = ""
    for z in zones:
        zones_html += f"""
        <div class="zone-card">
          <div class="zone-header">{esc(z.get("zone", ""))}</div>
          <div class="zone-grid">
            <div class="zone-col">
              <div class="micro-label">宾客进门画面</div>
              <div class="zone-text">{esc(z.get("guest_feeling", ""))}</div>
            </div>
            <div class="zone-col zone-col-design">
              <div class="micro-label gold">设计师落手点（层次与材质）</div>
              <div class="zone-text">{esc(z.get("designer_guide", ""))}</div>
            </div>
            <div class="zone-col">
              <div class="micro-label">乐也工艺与控制</div>
              <div class="zone-text">{esc(z.get("craft_and_cost", ""))}</div>
            </div>
          </div>
        </div>
        """

    # 5. 双视角隐藏惊喜对比
    surprises_rows = ""
    for s in surprises:
        surprises_rows += f"""
        <tr>
          <td class="td-topic">{esc(s.get("topic", ""))}</td>
          <td>{esc(s.get("groom_side", ""))}</td>
          <td>{esc(s.get("bride_side", ""))}</td>
          <td class="td-usage">{esc(s.get("usage", ""))}</td>
        </tr>
        """

    # 6. A/B 加单方案
    a_items = "".join(f"<li>{esc(x)}</li>" for x in ab.get("a_plan_items", []))
    b_items = "".join(f"<li>{esc(x)}</li>" for x in ab.get("b_plan_items", []))

    # 7. PPT 文案与金句
    titles_html = "".join(
        f'<div class="ppt-title-item"><strong>{esc(t.get("name", ""))}</strong><span>{esc(t.get("note", ""))}</span></div>'
        for t in ppt.get("titles", [])
    )
    quotes_html = "".join(
        f'<div class="quote-item"><span class="quote-who">{esc(q.get("who", ""))}</span><span class="quote-txt">{esc(q.get("quote", ""))}</span></div>'
        for q in quotes
    )
    checklist_html = "".join(f"<li>{esc(c)}</li>" for c in checklist)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>乐也婚礼 · 内部创意简报 · {esc(meta.get("groom", ""))} × {esc(meta.get("bride", ""))}</title>
  <style>
    :root {{
      --bg: #FAF7F2;
      --card: #FFFFFF;
      --ink: #1E1B18;
      --muted: #6B625B;
      --line: #E8E0D4;
      --gold: #A67C52;
      --gold-soft: #F5EFE6;
      --danger: #B83227;
      --danger-bg: #FFF5F4;
      --warn: #A86414;
      --warn-bg: #FFF9EC;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      background: var(--bg);
      color: var(--ink);
      font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", -apple-system, sans-serif;
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}
    .page {{
      width: 820px;
      margin: 0 auto;
      padding: 36px 32px 44px;
      background: var(--bg);
    }}
    /* 刊头 */
    .masthead {{
      border-bottom: 2px solid var(--ink);
      padding-bottom: 18px;
      margin-bottom: 22px;
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
    }}
    .brand-kicker {{
      font-size: 11px;
      letter-spacing: 2.2px;
      color: var(--gold);
      font-weight: 600;
      margin-bottom: 6px;
    }}
    .couple-title {{
      font-size: 30px;
      font-weight: 700;
      letter-spacing: 1px;
      line-height: 1.2;
    }}
    .masthead-right {{
      text-align: right;
      font-size: 12px;
      color: var(--muted);
    }}
    .order-chip {{
      display: inline-block;
      background: var(--ink);
      color: #FAF7F2;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 11px;
      margin-bottom: 5px;
      letter-spacing: 0.5px;
    }}
    /* 硬参数速览 */
    .meta-grid {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 10px;
      margin-bottom: 14px;
    }}
    .meta-box {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 10px 13px;
    }}
    .meta-k {{ font-size: 11px; color: var(--muted); margin-bottom: 2px; }}
    .meta-v {{ font-size: 13.5px; font-weight: 600; color: var(--ink); }}
    .summary-strip {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 12px 15px;
      margin-bottom: 20px;
      font-size: 13px;
      color: var(--ink);
    }}
    .summary-strip p + p {{ margin-top: 5px; }}
    .summary-label {{ color: var(--gold); font-weight: 600; margin-right: 6px; }}
    /* 章节标题 */
    .sec-head {{
      display: flex;
      align-items: baseline;
      gap: 10px;
      margin: 24px 0 12px;
      border-bottom: 1px solid var(--line);
      padding-bottom: 6px;
    }}
    .sec-num {{
      font-size: 12px;
      font-weight: 700;
      color: var(--gold);
      letter-spacing: 1px;
    }}
    .sec-title {{
      font-size: 17px;
      font-weight: 700;
      color: var(--ink);
    }}
    .sec-sub {{
      font-size: 12px;
      color: var(--muted);
      margin-left: auto;
    }}
    /* 红黄警报 */
    .alert-card {{
      border-radius: 10px;
      padding: 13px 16px;
      margin-bottom: 10px;
    }}
    .alert-danger {{
      background: var(--danger-bg);
      border: 1px solid #F2C9C5;
      border-left: 5px solid var(--danger);
    }}
    .alert-warn {{
      background: var(--warn-bg);
      border: 1px solid #F1DEC0;
      border-left: 5px solid var(--warn);
    }}
    .alert-badge {{
      display: inline-block;
      font-size: 11px;
      font-weight: 700;
      color: var(--danger);
      margin-bottom: 4px;
    }}
    .warn-badge {{ color: var(--warn); }}
    .alert-title {{ font-size: 14.5px; font-weight: 700; color: #7C1E16; margin-bottom: 3px; }}
    .alert-detail {{ font-size: 13px; color: #3D2E2C; }}
    /* 核心母题 */
    .idea-card {{
      background: #221F1C;
      color: #FAF7F2;
      border-radius: 12px;
      padding: 20px 22px;
      margin-bottom: 16px;
    }}
    .idea-kicker {{ font-size: 11px; color: #D7B48A; letter-spacing: 1.6px; margin-bottom: 6px; }}
    .idea-theme {{ font-size: 24px; font-weight: 700; margin-bottom: 4px; }}
    .idea-sub {{ font-size: 13.5px; color: #E2D9CE; margin-bottom: 10px; }}
    .idea-logic {{
      font-size: 12.8px;
      color: #CFC6BA;
      border-top: 1px solid rgba(255,255,255,0.14);
      padding-top: 10px;
    }}
    /* 色卡与标签 */
    .pills-wrap {{ display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 14px; }}
    .pill {{ font-size: 12px; padding: 4px 10px; border-radius: 999px; font-weight: 500; }}
    .pill-good {{ background: #EFEAE1; color: var(--ink); }}
    .pill-avoid {{ background: #FBECEB; color: var(--danger); }}
    .swatch-grid {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 10px;
      margin-bottom: 16px;
    }}
    .swatch-item {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      overflow: hidden;
    }}
    .swatch-block {{
      height: 54px;
      position: relative;
      border-bottom: 1px solid var(--line);
    }}
    .swatch-ratio {{
      position: absolute;
      right: 7px;
      bottom: 5px;
      background: rgba(30,27,24,0.72);
      color: #FFF;
      font-size: 10.5px;
      padding: 1px 6px;
      border-radius: 999px;
    }}
    .swatch-meta {{ padding: 8px 10px; }}
    .swatch-name {{ font-size: 12px; font-weight: 600; line-height: 1.35; }}
    .swatch-hex {{ font-size: 11px; color: var(--muted); margin-top: 2px; font-family: monospace; }}
    /* 概念图双栏 */
    .concept-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 12px;
    }}
    .concept-card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 12px;
    }}
    .concept-card-b {{
      border: 1.5px solid var(--gold);
      background: #FFFDF9;
    }}
    .concept-label-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
      margin-bottom: 8px;
    }}
    .concept-label {{ font-size: 13px; font-weight: 700; color: var(--ink); }}
    .concept-badge-b {{
      font-size: 10.5px;
      font-weight: 700;
      color: #8A5F36;
      background: var(--gold-soft);
      padding: 2px 7px;
      border-radius: 999px;
      white-space: nowrap;
    }}
    .concept-badge-logo {{
      font-size: 10.5px;
      font-weight: 600;
      color: var(--ink);
      background: #EFEAE1;
      padding: 2px 7px;
      border-radius: 999px;
      white-space: nowrap;
    }}
    .concept-img {{ width: 100%; height: 210px; object-fit: cover; border-radius: 8px; display: block; }}
    .concept-img-logo {{
      object-fit: contain;
      background: #FFFFFF;
      border: 1px solid var(--line);
      padding: 10px;
    }}
    /* 参考图视觉解构卡 */
    .ref-decon-card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 14px 16px;
      margin-bottom: 14px;
    }}
    .ref-decon-head {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 10px;
      font-size: 13.5px;
      font-weight: 700;
      padding-bottom: 8px;
      margin-bottom: 10px;
      border-bottom: 1px dashed var(--line);
    }}
    .ref-sub {{ font-size: 11.5px; font-weight: 500; color: var(--muted); }}
    .ref-decon-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
    }}
    .ref-decon-with-img {{
      display: grid;
      grid-template-columns: 225px 1fr;
      gap: 14px;
      align-items: stretch;
    }}
    .ref-thumb-box {{
      background: #FAF7F2;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 6px;
      display: flex;
      flex-direction: column;
    }}
    .ref-thumb-img {{
      width: 100%;
      flex: 1;
      min-height: 150px;
      max-height: 215px;
      object-fit: cover;
      border-radius: 6px;
      display: block;
    }}
    .ref-thumb-cap {{
      font-size: 11px;
      font-weight: 600;
      color: var(--muted);
      text-align: center;
      margin-top: 6px;
    }}
    .ref-decon-stack {{
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}
    .ref-col {{ font-size: 12.5px; }}
    .ref-col-gap {{
      background: var(--warn-bg);
      border-radius: 8px;
      padding: 8px 11px;
    }}
    .warn-txt {{ color: var(--warn); }}
    .ref-list {{ padding-left: 16px; }}
    .ref-list li + li {{ margin-top: 4px; }}
    .concept-placeholder {{
      background: linear-gradient(135deg, #F5EFE6 0%, #EDE5D8 100%);
      border: 1px dashed #C7B9A5;
      border-radius: 8px;
      padding: 12px;
      min-height: 155px;
    }}
    .placeholder-top {{ font-size: 11px; font-weight: 700; color: var(--gold); margin-bottom: 6px; }}
    .placeholder-comp {{ font-size: 12px; color: var(--ink); margin-bottom: 6px; }}
    .placeholder-prompt {{ font-size: 11px; color: var(--muted); line-height: 1.5; }}
    .placeholder-prompt span {{ font-weight: 600; color: var(--ink); }}
    .concept-note {{ font-size: 12px; color: var(--muted); margin-top: 8px; }}
    /* 空间动线卡 */
    .zone-card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 14px 16px;
      margin-bottom: 10px;
    }}
    .zone-header {{
      font-size: 14.5px;
      font-weight: 700;
      color: var(--ink);
      margin-bottom: 10px;
      padding-bottom: 6px;
      border-bottom: 1px dashed var(--line);
    }}
    .zone-grid {{
      display: grid;
      grid-template-columns: 1fr 1.35fr 0.95fr;
      gap: 12px;
    }}
    .zone-col {{ font-size: 12.5px; }}
    .zone-col-design {{
      background: var(--gold-soft);
      padding: 8px 10px;
      border-radius: 8px;
    }}
    .micro-label {{
      font-size: 11px;
      font-weight: 700;
      color: var(--muted);
      margin-bottom: 4px;
    }}
    .micro-label.gold {{ color: #8A5F36; }}
    .zone-text {{ color: var(--ink); line-height: 1.55; }}
    /* 双视角表格 */
    .surprise-table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      overflow: hidden;
      font-size: 12.5px;
    }}
    .surprise-table th {{
      background: #EFE9DF;
      text-align: left;
      padding: 9px 11px;
      font-weight: 700;
      font-size: 12px;
      border-bottom: 1px solid var(--line);
    }}
    .surprise-table td {{
      padding: 10px 11px;
      border-bottom: 1px solid var(--line);
      vertical-align: top;
    }}
    .surprise-table tr:last-child td {{ border-bottom: none; }}
    .td-topic {{ font-weight: 700; width: 14%; }}
    .td-usage {{ background: #FDFBF7; color: #3B2E22; width: 34%; }}
    /* A/B 加单对照 */
    .ab-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
      margin-bottom: 10px;
    }}
    .ab-card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 14px 16px;
    }}
    .ab-card-b {{
      border: 1.5px solid var(--gold);
      background: #FFFDF9;
    }}
    .ab-title {{ font-size: 14px; font-weight: 700; margin-bottom: 8px; }}
    .ab-card-b .ab-title {{ color: #8A5F36; }}
    .ab-list {{ padding-left: 16px; font-size: 12.5px; }}
    .ab-list li + li {{ margin-top: 5px; }}
    .pitch-box {{
      background: var(--gold-soft);
      border-radius: 8px;
      padding: 10px 14px;
      font-size: 12.5px;
      color: #4A3725;
    }}
    /* PPT 与金句 */
    .ppt-card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 14px 16px;
      margin-bottom: 12px;
    }}
    .ppt-title-item {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      padding: 6px 0;
      border-bottom: 1px dashed var(--line);
      font-size: 13px;
    }}
    .ppt-title-item:last-child {{ border-bottom: none; }}
    .ppt-title-item span {{ font-size: 12px; color: var(--muted); }}
    .ppt-para-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
      margin-top: 10px;
    }}
    .ppt-para {{
      background: #FAF7F2;
      border-radius: 8px;
      padding: 10px 12px;
      font-size: 12.5px;
    }}
    .ppt-para h4 {{ font-size: 12px; color: var(--gold); margin-bottom: 5px; }}
    .quote-list {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 12px 15px;
    }}
    .quote-item {{
      font-size: 12.5px;
      padding: 5px 0;
      border-bottom: 1px dashed var(--line);
    }}
    .quote-item:last-child {{ border-bottom: none; }}
    .quote-who {{
      display: inline-block;
      font-weight: 700;
      color: var(--gold);
      margin-right: 8px;
    }}
    .todo-card {{
      margin-top: 12px;
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 12px 16px;
      font-size: 12.5px;
    }}
    .todo-card ul {{ padding-left: 18px; margin-top: 5px; }}
    .todo-card li + li {{ margin-top: 4px; }}
    .footer {{
      margin-top: 22px;
      padding-top: 10px;
      border-top: 1px solid var(--line);
      display: flex;
      justify-content: space-between;
      font-size: 11px;
      color: var(--muted);
    }}
    @media print {{
      body {{ background: var(--bg); }}
      .page {{ width: 100%; padding: 16px; }}
    }}
  </style>
</head>
<body>
  <div class="page" id="brief-root">
    <header class="masthead">
      <div>
        <div class="brand-kicker">LEYE WEDDING · 乐也婚礼内部创意作战简报</div>
        <h1 class="couple-title">{esc(meta.get("groom", ""))} × {esc(meta.get("bride", ""))}</h1>
      </div>
      <div class="masthead-right">
        <div class="order-chip">{esc(meta.get("order_id", ""))}</div>
        <div>{esc(meta.get("chat_rounds", ""))}</div>
      </div>
    </header>

    <section class="meta-grid">
      <div class="meta-box">
        <div class="meta-k">婚期与酒店</div>
        <div class="meta-v">{esc(meta.get("wedding_date", ""))} · {esc(meta.get("hotel", ""))}</div>
      </div>
      <div class="meta-box">
        <div class="meta-k">桌数与汇报预算</div>
        <div class="meta-v">{esc(meta.get("tables", ""))} ｜ {esc(meta.get("budget_reported", ""))}</div>
      </div>
      <div class="meta-box">
        <div class="meta-k">建议纯布置设计档位</div>
        <div class="meta-v">{esc(meta.get("budget_pure_decor_est", ""))}</div>
      </div>
    </section>

    <section class="summary-strip">
      <p><span class="summary-label">决策画像</span>{esc(meta.get("decision_maker", ""))}</p>
      <p><span class="summary-label">情感底色</span>{esc(meta.get("relationship_essence", ""))}</p>
    </section>

    {f'<div class="sec-head"><span class="sec-num">01</span><h2 class="sec-title">红线与口径核验</h2><span class="sec-sub">全组必看 · 同步主持人与督导</span></div>{alerts_html}' if alerts_html else ''}

    <div class="sec-head">
      <span class="sec-num">02</span>
      <h2 class="sec-title">核心视觉母题 & 色彩材质定调</h2>
      <span class="sec-sub">做减法保高级感，让设计师一眼定方向</span>
    </div>

    <div class="idea-card">
      <div class="idea-kicker">ONE BIG IDEA · 全场唯一视觉主线</div>
      <div class="idea-theme">《{esc(big_idea.get("theme_name", ""))}》</div>
      <div class="idea-sub">{esc(big_idea.get("subtitle", ""))}</div>
      <div class="idea-logic">{esc(big_idea.get("design_logic", ""))}</div>
    </div>

    {ref_decon_html}

    <div class="pills-wrap">
      {style_tags}
      {avoid_tags}
    </div>

    <div class="swatch-grid">
      {colors_html}
    </div>

    <div class="concept-grid">
      {scenes_html}
    </div>

    <div class="sec-head">
      <span class="sec-num">03</span>
      <h2 class="sec-title">宾客动线空间拆解（给策划与设计）</h2>
      <span class="sec-sub">按进门到主舞台顺序落地</span>
    </div>
    {zones_html}

    <div class="sec-head">
      <span class="sec-num">04</span>
      <h2 class="sec-title">双视角隐藏惊喜 & 现场打法</h2>
      <span class="sec-sub">背靠背采集挖出的信息差</span>
    </div>
    <table class="surprise-table">
      <thead>
        <tr>
          <th>维度</th>
          <th>新郎藏着 / 记着</th>
          <th>新娘藏着 / 想要</th>
          <th>策划落地打法（不踩雷）</th>
        </tr>
      </thead>
      <tbody>
        {surprises_rows}
      </tbody>
    </table>

    <div class="sec-head">
      <span class="sec-num">05</span>
      <h2 class="sec-title">A / B 两版加单对照（把单价往上拔 20%–30%）</h2>
      <span class="sec-sub">设计师同一套底图藏/开图层出图</span>
    </div>
    <div class="ab-grid">
      <div class="ab-card">
        <div class="ab-title">{esc(ab.get("a_plan_title", ""))}</div>
        <ul class="ab-list">{a_items}</ul>
      </div>
      <div class="ab-card ab-card-b">
        <div class="ab-title">{esc(ab.get("b_plan_title", ""))}</div>
        <ul class="ab-list">{b_items}</ul>
      </div>
    </div>
    <div class="pitch-box"><strong>提案二选一话术建议：</strong>{esc(ab.get("pitch_tip", ""))}</div>

    <div class="sec-head">
      <span class="sec-num">06</span>
      <h2 class="sec-title">去 AI 味提案 PPT 文案 & 新人原话金句</h2>
      <span class="sec-sub">可直接粘贴进方案 PPT</span>
    </div>
    <div class="ppt-card">
      {titles_html}
      <div class="ppt-para-grid">
        <div class="ppt-para">
          <h4>第 2 页 · 故事线</h4>
          <p>{esc(ppt.get("story_page", ""))}</p>
        </div>
        <div class="ppt-para">
          <h4>第 3 页 · 藏进现场的心思</h4>
          <p>{esc(ppt.get("detail_page", ""))}</p>
        </div>
      </div>
    </div>

    <div class="quote-list">
      {quotes_html}
    </div>

    {f'<div class="todo-card"><strong>主策划下次碰头待核对清单：</strong><ul>{checklist_html}</ul></div>' if checklist else ''}

    <footer class="footer">
      <span>乐也婚礼 · AI 爱情记录官 V2.0 本地生成</span>
      <span>内部作战简报 · 严禁外传新人原话隐私</span>
    </footer>
  </div>
  <script>
    (function () {{
      function syncHeight() {{
        var root = document.getElementById("brief-root");
        if (root) {{
          document.documentElement.setAttribute(
            "data-brief-height",
            String(Math.ceil(root.getBoundingClientRect().height))
          );
        }}
      }}
      if (document.readyState === "loading") {{
        document.addEventListener("DOMContentLoaded", syncHeight);
      }} else {{
        syncHeight();
      }}
    }})();
  </script>
</body>
</html>
"""


def measure_html_height_via_dump_dom(chrome: str, html_path: Path, user_data_dir: Path) -> int | None:
    """利用 Chrome Headless --dump-dom（无需端口绑定）精确读取页面渲染高度。"""
    import re

    res = subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--user-data-dir={user_data_dir}",
            "--virtual-time-budget=1500",
            "--window-size=840,900",
            "--dump-dom",
            html_path.as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    match = re.search(r'data-brief-height="(\d+)"', res.stdout or "")
    if match:
        return int(match.group(1))
    return None


def measure_html_height_via_cdp(chrome: str, html_path: Path, user_data_dir: Path) -> int | None:
    """利用 Chrome Headless CDP 精确测量页面总高度（可选）。"""
    import socket
    import struct

    proc = subprocess.Popen(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--user-data-dir={user_data_dir}",
            "--remote-debugging-port=0",
            "--window-size=840,900",
            html_path.as_uri(),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        ws_url = None
        deadline = time.time() + 8
        while time.time() < deadline:
            line = proc.stderr.readline()
            if "DevTools listening on " in line:
                ws_url = line.strip().split("DevTools listening on ", 1)[1]
                break
            if proc.poll() is not None:
                break
        if not ws_url:
            return None

        # 解析 ws://127.0.0.1:PORT/devtools/browser/...，先查 /json 获取 page target
        host_port = ws_url.split("/")[2]
        host, port_str = host_port.split(":")
        port = int(port_str)
        with urllib.request.urlopen(f"http://{host}:{port}/json", timeout=3) as resp:
            targets = json.loads(resp.read().decode("utf-8"))
        page_ws = next((t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page"), None)
        if not page_ws:
            return None

        path_part = "/" + page_ws.split("/", 3)[3]
        sock = socket.create_connection((host, port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {path_part} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(handshake.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                return None
            buf += chunk

        def ws_send(msg_obj: dict[str, Any]) -> None:
            raw = json.dumps(msg_obj).encode("utf-8")
            mask = os.urandom(4)
            header = bytearray([0x81])
            length = len(raw)
            if length < 126:
                header.append(0x80 | length)
            elif length < 65536:
                header.append(0x80 | 126)
                header.extend(struct.pack("!H", length))
            else:
                header.append(0x80 | 127)
                header.extend(struct.pack("!Q", length))
            header.extend(mask)
            masked = bytes(b ^ mask[i % 4] for i, b in enumerate(raw))
            sock.sendall(bytes(header) + masked)

        def ws_recv() -> dict[str, Any]:
            while True:
                b1, b2 = sock.recv(2)
                ln = b2 & 0x7F
                if ln == 126:
                    ln = struct.unpack("!H", sock.recv(2))[0]
                elif ln == 127:
                    ln = struct.unpack("!Q", sock.recv(8))[0]
                data_bytes = b""
                while len(data_bytes) < ln:
                    data_bytes += sock.recv(ln - len(data_bytes))
                if (b1 & 0x0F) == 1:
                    return json.loads(data_bytes.decode("utf-8"))

        time.sleep(0.6)
        ws_send(
            {
                "id": 1,
                "method": "Runtime.evaluate",
                "params": {
                    "expression": "Math.ceil(document.getElementById('brief-root').getBoundingClientRect().height)",
                    "returnByValue": True,
                },
            }
        )
        for _ in range(10):
            msg = ws_recv()
            if msg.get("id") == 1:
                val = msg.get("result", {}).get("result", {}).get("value")
                sock.close()
                return int(val) if val else None
        sock.close()
    except Exception:  # noqa: BLE001
        return None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    return None


def export_png_and_pdf(html_path: Path, png_path: Path, pdf_path: Path) -> None:
    """调用本机 Chrome Headless 导出高清长图 PNG 与 PDF（使用独立临时 user-data-dir 隔离日常 Chrome）。"""
    chrome = find_chrome()
    if not chrome:
        print("[提示] 本机未检测到 Chrome/Chromium，已保留 brief.html，可用浏览器直接打开查看。")
        return

    with tempfile.TemporaryDirectory(prefix="leye_chrome_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        # 1. 导出 PDF
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={tmp_path / 'pdf_profile'}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )

        # 2. 精确测量高度后导出整张 @2x 长图（优先 --dump-dom，其次 CDP）
        measured = measure_html_height_via_dump_dom(chrome, html_path, tmp_path / "dom_profile")
        if not measured:
            measured = measure_html_height_via_cdp(chrome, html_path, tmp_path / "cdp_profile")
        target_height = (measured + 20) if measured else 3600
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={tmp_path / 'shot_profile'}",
                "--hide-scrollbars",
                "--force-device-scale-factor=2",
                f"--window-size=840,{target_height}",
                f"--screenshot={png_path}",
                html_path.as_uri(),
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="乐也婚礼 · 视觉创意简报渲染器")
    parser.add_argument("--input", required=True, help="结构化简报 JSON 路径")
    parser.add_argument("--outdir", required=True, help="输出目录（生成 brief.html / brief.png / brief.pdf）")
    parser.add_argument(
        "--generate-images",
        action="store_true",
        help="调用中转站接口生成 Logo 草图与概念参考图（默认自动读取环境变量或 ~/.hermes/.env）",
    )
    parser.add_argument("--image-model", default=DEFAULT_IMAGE_MODEL, help="生图模型 ID（默认 doubao-seedream-5.0-pro）")
    parser.add_argument("--api-key", default="", help="可选：显式指定中转站 API Key")
    parser.add_argument("--base-url", default="", help="可选：显式指定中转站 Base URL")
    parser.add_argument("--ref-images", default="", help="可选：逗号分隔的客户参考图/空场图本地路径")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    outdir = Path(args.outdir).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    data = json.loads(input_path.read_text(encoding="utf-8"))

    # 收集本地参考图（CLI 参数优先，其次 JSON 中 reference_deconstruction.ref_image_paths）
    ref_paths: list[Path] = []
    raw_refs = [x.strip() for x in args.ref_images.split(",") if x.strip()]
    if not raw_refs:
        raw_refs = data.get("reference_deconstruction", {}).get("ref_image_paths", []) or []
    for raw_ref in raw_refs:
        p = Path(str(raw_ref)).expanduser()
        if not p.is_absolute():
            p = (input_path.parent / p).resolve()
        if p.exists():
            ref_paths.append(p)

    scenes = data.get("visual_palette", {}).get("concept_scenes", [])
    image_map: dict[int, Path] = {}
    for idx, scene in enumerate(scenes[:4]):
        preset = scene.get("image_path")
        if preset:
            p = Path(str(preset)).expanduser()
            if not p.is_absolute():
                p = (input_path.parent / p).resolve()
            if p.exists():
                image_map[idx] = p

    if args.generate_images:
        api_key, base_url = load_api_credentials(args.api_key, args.base_url)
        if not api_key:
            print("[提示] 未在环境变量或 ~/.hermes/.env 中找到 API Key，跳过在线生图并采用本地图或占位卡。", file=sys.stderr)
        else:
            for idx, scene in enumerate(scenes[:4]):
                if idx in image_map:
                    continue
                prompt = scene.get("prompt", "")
                if prompt:
                    save_file = outdir / f"concept_{idx + 1}.png"
                    result = generate_concept_image(
                        prompt=prompt,
                        save_path=save_file,
                        api_key=api_key,
                        base_url=base_url,
                        model=args.image_model,
                        is_logo=bool(scene.get("is_logo")),
                        ref_image_paths=ref_paths,
                    )
                    if result:
                        image_map[idx] = result

    html_content = build_html(data, image_map, ref_paths=ref_paths)
    html_path = outdir / "brief.html"
    png_path = outdir / "brief.png"
    pdf_path = outdir / "brief.pdf"

    html_path.write_text(html_content, encoding="utf-8")
    export_png_and_pdf(html_path, png_path, pdf_path)

    print(f"HTML 已生成：{html_path}")
    if png_path.exists():
        print(f"高清长图已生成：{png_path}")
    if pdf_path.exists():
        print(f"PDF 已生成：{pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
