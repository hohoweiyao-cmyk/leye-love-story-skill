# 乐也婚礼 · AI 爱情记录官（`leye-love-story`）

面向婚庆策划团队的 **Hermes Agent 专属 Skill 仓库**。  
支持通过微信与新郎/新娘「背靠背」分主题私聊采集故事与排雷，最终自动生成 **杂志风高清视觉简报长图（PNG） + PDF + 网页** 发给主策划与设计师，彻底告别难读的 Markdown 源码。

---

## 目录结构

```text
leye-love-story-skill/
├── SKILL.md                          # 核心指令集（V2.0 提速 + 防翻车 + 视觉简报规范）
├── scripts/
│   └── render_brief.py               # 纯 Python 标准库渲染器（JSON -> 杂志风 HTML / 高清长图 PNG / PDF）
├── examples/
│   └── zhangwei_lina_sample.json     # 「张伟 × 李娜」实战结构化简报样板数据
├── output/                           # 本地测试输出目录（已在 .gitignore 中忽略，不进仓库）
└── README.md                         # 本使用与更新指南
```

---

## 一、如何推送到你自己的 Gitee / GitHub 私有仓库

> **推荐用 Gitee（码云）私有仓库**：老板 Mac mini 国内直连拉取，无需开梯子、秒级同步。

1. 在 Gitee 或 GitHub 新建一个**私有仓库**（例如命名为 `leye-love-story-skill`），不要勾选自动生成 README。
2. 在你自己的电脑终端运行以下 3 行命令推上去：

```bash
cd ~/Projects/agents/antigravity/leye-love-story-skill
git remote add origin <你的私有仓库地址>
git push -u origin main
```

---

## 二、老板 Mac mini 首次接入（替代旧本地静态 Skill）

先备份旧版目录（不动客户数据 `~/.hermes/leye_orders/`），再直接把仓库克隆到 Hermes 标准技能目录：

```bash
# 1. 若此前手动建过旧版目录，先移到桌面或改名备份
[ -d ~/.hermes/skills/leye-love-story ] && mv ~/.hermes/skills/leye-love-story ~/.hermes/skills/leye-love-story.bak

# 2. 克隆你的远程仓库到 Hermes 技能目录
git clone <你的私有仓库地址> ~/.hermes/skills/leye-love-story
```

*(如果私有仓库需要免密拉取，可在老板 Mac mini 上配一个只读 Deploy Key / 访问令牌。)*

---

## 三、以后怎么极速更新迭代？（真正一劳永逸）

1. **你在自己电脑迭代**：修改 `SKILL.md` 话术或 `render_brief.py` 排版后，执行 `git commit` + `git push`。
2. **老板 Mac mini 同步更新**：
   - 方式 A：在微信里直接跟老板的主智能体发一句：  
     `帮我运行 git -C ~/.hermes/skills/leye-love-story pull，更新一下 leye-love-story 技能。`
   - 方式 B：或者由他的 WorkBuddy / 定时任务每天自动执行一次 `git -C ~/.hermes/skills/leye-love-story pull`。
   - **安全保证**：客户沟通记录和生成的档案全在 `~/.hermes/leye_orders/`，与技能仓库完全隔离，`pull` 更新 100% 不影响任何已有订单。

---

## 四、手动测试渲染与开启“概念图自动生图”

### 1. 零 API 成本测试样板渲染（输出 HTML + 高清长图 + PDF）
```bash
python3 ~/.hermes/skills/leye-love-story/scripts/render_brief.py \
  --input ~/.hermes/skills/leye-love-story/examples/zhangwei_lina_sample.json \
  --outdir ~/.hermes/leye_orders/sample_brief
```

### 2. 开启中转站 `doubao-seedream-5.5` 自动配图（约 ¥0.13/张，一场 2 张仅 ¥0.26）
在运行环境（或 `~/.hermes/.env`）配置 `BEIDIAONIU_API_KEY` 后，加上 `--generate-images` 参数即可自动生成主舞台与迎宾区概念图并内嵌到长图简报中：
```bash
BEIDIAONIU_API_KEY="你的中转站Key" python3 ~/.hermes/skills/leye-love-story/scripts/render_brief.py \
  --input ~/.hermes/leye_orders/<order_id>.json \
  --outdir ~/.hermes/leye_orders/<order_id>_brief \
  --generate-images
```
