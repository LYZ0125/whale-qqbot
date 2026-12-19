# 参与贡献

欢迎 issue、PR、或者在评论区分享你踩到的坑。

## 能帮上忙的事

- **补充踩坑**：你遇到问题、查到根因、找到解法 —— 这种最值钱。
  直接编辑 `docs/pitfalls.md`，按「症状 → 根因 → 解法」写。
- **修 Linux / Docker / 小内存服务器相关的问题**：脚本、compose、systemd。
- **文档**：错别字、步骤缺失、路径写错。
- **插件**：`deploy/plugins/` 下的是 MIT 许可的自写插件样例。

## 提交 PR 前

1. `python -m py_compile deploy/scripts/*.py` 通过（CI 也会跑）
2. `bash -n deploy/scripts/*.sh` 通过
3. **不要提交任何密钥**：`.env`、`users.json`、`secret.key`、`data/` 都在 `.gitignore` 里
4. 改了行为，顺手改 `README.md` / `docs/`

## Issue

用模板提。贴日志前把 key / token / QQ 号 / 服务器 IP 打码。

## 许可

提交的内容按 MIT 许可发表。
