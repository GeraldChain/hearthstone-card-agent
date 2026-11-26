# 炉石传说卡牌搜索器

一个用于练手的 terminal agent：直接调用 Mafia 的 OpenAI-compatible Responses API，并通过独立的 MCP stdio 服务查询 [HearthstoneJSON](https://hearthstonejson.com/) 卡牌数据。不使用 LangChain、DeepAgents 等 agent 框架。

## 架构

```text
Terminal CLI
    │
    ▼
自写 Responses API agent loop ─────► Mafia / gpt-5.6-sol
    │                                      │
    └──── MCP client ◄── stdio ──► MCP server
                                      │
                                      ▼
                            HearthstoneJSON API + 本地缓存
```

模型只负责理解描述、选择 MCP 工具和组织回答；真实卡牌字段和图片地址来自 HearthstoneJSON。

## MCP tools

- `search_cards`：按本地化名称、卡牌效果、风味文本、ID、机制、职业、类型、稀有度、种族或系列进行模糊搜索；支持职业/类型/稀有度/费用以及 `mechanic=CHARGE` 等精确机制过滤。
- `get_card`：根据 card ID、dbfId 或本地化名称精确获取一张牌，可限制为当前标准模式。
- `list_supported_locales`：列出数据源支持的语言。
- `get_card_dataset_info`：查看某语言卡牌数量、来源和缓存信息。
- `get_current_standard_info`：从炉石官网公开卡牌库获取当前 Standard 成员快照。
- `refresh_card_data`：主动刷新某语言的本地缓存。

每张卡返回名称、效果、费用、身材、职业、类型、稀有度、系列、机制、画师、512px 图片 URL 和数据来源（不存在的字段会省略）。当前使用 `cards.collectible.json`，即玩家收藏中可见的卡牌和基础英雄；如果以后要搜衍生物、英雄技能和附魔，可扩展为 `cards.json`。

当问题包含“标准/Standard”时，agent 会传入 `game_format=STANDARD`。MCP 使用炉石官网公开卡牌库的当前 Standard `dbfId` 列表与 HearthstoneJSON 做交集，结果缓存 6 小时，因此不会把仅限狂野的旧卡混入标准查询。

## 安装

需要 Python 3.11+。当前机器可以直接使用 pyenv 中的 Python 3.12：

```bash
cd /Users/minimax/Documents/project/hearthstone-card-agent
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
```

## 配置 Mafia

项目默认值与 `/Users/minimax/.codex/config.toml` 对齐：

- base URL：`https://api.appintheloop.com/v1`
- wire API：Responses API
- model：`gpt-5.6-sol`
- reasoning effort：`high`

推荐通过环境变量传入密钥：

```bash
export MAFIA_API_KEY='粘贴你的 sk-... 密钥'
```

或者复制 `.env.example` 后编辑 `.env`：

```bash
cp .env.example .env
```

也可以把密钥粘贴到 `hearthstone_agent/config.py` 的 `HARDCODED_MAFIA_API_KEY`，但不要把真实密钥提交到 Git。

## 运行

```bash
hearthstone-agent
```

可尝试：

```text
一张战吼会给对手召唤两只雏龙的冲锋随从
A 4-mana Mage spell that deals 6 damage
雄叫びで相手の陣地にミニオンを2体召喚するカード
```

首次查询某种语言时会下载对应的最新 collectible 卡牌 JSON，之后使用本地缓存。回答中的图片以 Markdown 图片链接输出；能否在 terminal 内直接显示图片取决于终端，URL 始终可以打开。

下载器使用 certifi 并合并 macOS `/etc/ssl/cert.pem` 的系统根证书，避免 pyenv 的 OpenSSL CA 路径缺失导致 `CERTIFICATE_VERIFY_FAILED`。如果公司网络使用自定义根证书，也可以通过 `SSL_CERT_FILE` 指定 CA bundle。

## 单独调试 MCP

MCP 服务使用 stdio，agent 会自动拉起它。安装后也可以用 MCP Inspector 调试：

```bash
npx @modelcontextprotocol/inspector hearthstone-mcp
```

## 测试

```bash
pytest
```

## 数据说明

卡牌字段参考 [HearthstoneJSON Cards 文档](https://hearthstonejson.com/docs/cards.html)，卡牌数据来自其[最新 localized collectible JSON](https://api.hearthstonejson.com/v1/latest/enUS/cards.collectible.json)。HearthstoneJSON 数据集采用 CC0；游戏数据和图片版权归 Blizzard Entertainment，项目与 Blizzard 无关联。
