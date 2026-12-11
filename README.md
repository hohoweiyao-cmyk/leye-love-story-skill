# 乐也婚礼 · AI 爱情记录官（`leye-love-story`）

面向婚庆策划团队的 **Hermes Agent 专属 Skill 仓库（V2.5）**。  
支持通过微信与新郎/新娘「背靠背」分主题私聊采集故事与排雷，结合客户参考图做视觉解构与平替预警，默认调用中转站 **`doubao-seedream-5.0-pro`** 一键出 **「专属 Logo 草图 + 迎宾 + 主舞台 A/B 两版对比图」**，最终自动渲染为 **杂志风高清视觉简报长图（PNG） + PDF + 网页** 发给主策划与设计师，彻底告别难读的 Markdown 源码。

---

## 目录结构

```text
leye-love-story-skill/
├── SKILL.md                          # 核心指令集（V2.5 提速 + 防翻车 + 以图解图 + 概念图版）
├── scripts/
│   └── render_brief.py               # 纯 Python 标准库渲染器（自动读 Key -> 生图 -> 长图/PDF）
├── examples/
│   └── zhangwei_lina_sample.json     # 「张伟 × 李娜」V2.5 实战结构化简报样板数据
├── output/                           # 本地测试输出目录（已在 .gitignore 中忽略，不进仓库）
└── README.md                         # 本使用与更新指南
```

---

## 一、老板 Mac mini 一条命令安装 & 以后更新（免密通用）

不管首次安装还是后续升级最新版，在 Mac mini 终端运行这一条命令即可（**自动保留 `~/.hermes/leye_orders/` 历史客户记录，绝不覆盖**）：

```bash
if [ -d ~/.hermes/skills/leye-love-story/.git ]; then git -C ~/.hermes/skills/leye-love-story pull; else [ -d ~/.hermes/skills/leye-love-story ] && mv ~/.hermes/skills/leye-love-story ~/.hermes/skills/leye-love-story.bak; git clone https://github.com/hohoweiyao-cmyk/leye-love-story-skill.git ~/.hermes/skills/leye-love-story; fi
```

或者直接在微信里对老板的 Hermes 主智能体发一句：  
`帮我运行 git -C ~/.hermes/skills/leye-love-story pull 更新一下 leye-love-story 技能。`

---

## 二、测试渲染 & 自动出「Logo 草图 + 迎宾 + 主舞台 A/B 概念图」

### 1. 默认自动出图渲染（`doubao-seedream-5.0-pro`）
脚本会自动读取系统环境变量或 `~/.hermes/.env` 中的 `BEIDIAONIU_API_KEY` / `OPENAI_API_KEY`，零额外配置即可生图并嵌进长图：
```bash
python3 ~/.hermes/skills/leye-love-story/scripts/render_brief.py \
  --input ~/.hermes/skills/leye-love-story/examples/zhangwei_lina_sample.json \
  --outdir ~/.hermes/leye_orders/sample_v25_brief \
  --generate-images
```

### 2. 传入客户风格参考图 / 切换 `doubao-seedream-5.5`
- **垫图参考**：追加 `--ref-images /路径/参考图1.jpg,/路径/空场图.jpg`（若中转站接口暂不支持当前垫图参数会自动平稳降级为纯文生图）。
- **对比 5.5 效果**：追加 `--image-model doubao-seedream-5.5` 即可一键切换模型。
- **纯版式测试（0 生图成本）**：去掉 `--generate-images`，即可输出带空间构图指引的占位卡版高清长图。
