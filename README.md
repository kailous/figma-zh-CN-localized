![Figma 中文语言包配置示例](help/Surge/00.png)

# figma-zh-CN-localized

这里维护 Figma 主界面的中文语言包，以及 FigCN 使用的插件和字体词典。

## 主界面语言包

中文语言包的下载地址保持不变。

```text
https://kailous.github.io/figma-zh-CN-localized/lang/zh.json
```

只要把 Figma 官方英文语言包请求重定向到这个地址，Figma 客户端和网页端就会加载中文语言包。

## 使用方式

推荐用 Surge、Clash、Quantumult X、mitmproxy 或网关设备做 HTTP 307 重定向。

Surge 规则示例：

```text
类型: http 307
正则: https:\/\/www\.figma\.com\/webpack-artifacts\/assets\/figma_app(?:_beta|__rspack)?-[a-f0-9]+\.min\.en\.json(?:\.br)?
替换: https://kailous.github.io/figma-zh-CN-localized/lang/zh.json
```

也可以使用自制工具 [FigCN](https://github.com/kailous/FigCN)。

## FigCN 插件与字体词典

在 [FigCN](https://figcn.rainforest.org.cn/) 的「设置 → 效率增强」中开启「中文搜插件」，输入「斜切」即可查找 Skew。已收录的插件会显示中英文名称和中文卡片简介。插件内部界面保持原样。仅重定向主语言包不会启用这些功能。

- [查看或提交插件](https://figcn.rainforest.org.cn/plugins.html) · [查看或提交字体](https://figcn.rainforest.org.cn/figma-chinese-fonts.html)
- 审核通过的词条由 [GitHub Actions](.github/workflows/publish-dictionaries.yml) 提交到本仓库。官网校验后分发，FigCN 4.1.4 起会自动检查插件词典更新。
- 集成时可从[词典清单](https://figcn.rainforest.org.cn/data/manifest.json)读取版本和 SHA-256，使用官网的[插件词典](https://figcn.rainforest.org.cn/data/plugins.json)和[字体词典](https://figcn.rainforest.org.cn/data/fonts.json)地址。

## 目录说明

```text
lang/
  plugins.json        # 插件中英文名、作者、卡片简介和搜索词
  plugin-history.json # 插件词条发布、修改和撤回记录
  fonts.json          # 字体别名和拼音
  manifest.json       # 上述三个文件的版本、更新时间和校验值
  zh.json             # 公开发布的中文语言包，路径保持稳定
  en_latest.json      # 最近一次同步的 Figma 英文包
  en_latest.json.br   # 最近一次同步的英文源包副本

_agent/
  skills/figma_localize/
    SKILL.md          # Agent 维护规则、术语表和质量要求
    agents/           # Codex Skill 列表和触发提示元数据
    scripts/          # 监视、同步、对比、校验、合并工具
  workflows/
    localize.md       # Agent 更新工作流

.github/
  workflows/
    check-figma-locale.yml  # 每 30 分钟检测语言包更新并自动同步/通知

help/                 # 使用配置教程
```

## 监视官方语言包更新

仓库提供云端 GitHub Actions 与本地 macOS 双保险监视脚本 `_agent/skills/figma_localize/scripts/watch_locale.py`，同时跟踪稳定版 (`figma_app`)、Beta (`figma_app_beta`) 与 Rspack (`figma_app__rspack`) 三种变体。

- **云端 GitHub Actions**：在仓库 `Settings → Secrets and variables → Actions` 中添加 `FIGMA_COOKIE`（用于抓取 `/files/recent` 中的最新 hash）和可选的 `LOCALE_WEBHOOK_URL`（支持 Bark、Telegram、企业微信、飞书、钉钉或通用 JSON Webhook）。
- **本地 macOS 定时/手动检测**：运行 `python3 _agent/skills/figma_localize/scripts/watch_locale.py --sync --notify-macos`（配合环境变量 `FIGMA_COOKIE` 与 `FIGMA_WEBHOOK_URL`）。

## 更新方式

本项目现在按 Agent-first 方式维护。日常更新不需要人工整理语言包，只需要让 Agent 执行本地工具链。

常用命令：

```bash
# 使用根目录最近下载的 figma_app*.min.en.json.br(.json) 更新英文包
python3 _agent/skills/figma_localize/scripts/run_all.py

# 指定本地下载包
python3 _agent/skills/figma_localize/scripts/run_all.py --source figma_app-xxxx.min.en.json.br.json

# 使用 Skill 从已登录的 Figma 团队首页源码发现 URL 后直接同步
python3 _agent/skills/figma_localize/scripts/run_all.py --source 'https://www.figma.com/webpack-artifacts/assets/figma_app-xxxx.min.en.json.br'

# 强制尝试远程探测下载
python3 _agent/skills/figma_localize/scripts/run_all.py --remote
```

如果 `translate.py` 提示有待翻译字段，Agent 应读取 `.cache/pending.json`，按 `_agent/skills/figma_localize/SKILL.md` 的术语表生成 `.cache/translated.json`，然后运行：

```bash
python3 _agent/skills/figma_localize/scripts/validate_translation.py
python3 _agent/skills/figma_localize/scripts/run_all.py --skip-sync --skip-translate
```

上线前至少确认：

```bash
python3 _agent/skills/figma_localize/scripts/verify.py
python3 -m json.tool lang/zh.json > /dev/null
```

## 发布约束

- `lang/zh.json` 是唯一公开中文包路径，不要改名或移动。
- 根目录下载的 `figma_app*.min.en.json.br` / `.br.json` 是临时输入，不提交。
- `.cache/` 和 `lang/backup/` 是运行产物，不提交。
- Figma、FigJam、Slides、Weave、Riff、MCP、Code Connect 等产品名和技术名按 Agent 术语表处理。

## 贡献

欢迎直接提交翻译质量改进、工具链修复或配置教程更新。语言包更新优先通过 `_agent/skills/figma_localize/scripts/` 完成，避免手工编辑大 JSON。
