# 创学智伴公开体验版部署

入口：`app.py`，部署配置：`render.yaml`。公开地址计划使用 `www.mengqihsh.icu`；根域名 `mengqihsh.icu` 保留给个人网站。

本目录只包含运行代码、知识插件和品牌素材。不要加入本机 `.streamlit/secrets.toml`、`.env`、`data/*.db` 或演示记录。模型密钥只在 Render 环境变量中设置。

Render 免费服务的文件系统会在重启或闲置休眠后重置，因此本版本仅供公开体验，访客的项目记录不能保证长期保存。`app.py` 为每个浏览器会话创建独立访客记录，避免不同访客进入同一个项目。

部署后检查 `/_stcore/health`，打开首页新建项目，测试一条真实 AI 对话，确认 `www.mengqihsh.icu` 的证书和 DNS 生效。抖音收藏夹保留原 Vercel 地址 `https://douyin-collector-kappa.vercel.app`。
