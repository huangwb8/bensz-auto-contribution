# PyPI 发布流程

本项目使用 `pyproject.toml`、setuptools 和 twine 发布 Python 包。默认推荐 GitHub Actions Trusted Publishing；需要从本地机器或自建发布机发布时，也支持基于本地 PyPI 配置直传，不在仓库中保存 PyPI API token。

## 前置条件

- 包版本号以 `pyproject.toml` 为唯一来源。
- `bac.__version__` 和新账本的 `tool_version` 从已安装的包元数据读取；直接运行尚未安装包元数据的源码时使用 `0+unknown`，不声明具体发布版本。
- GitHub Release tag 必须使用 `vX.Y.Z`，并与 `pyproject.toml` 一致，例如 `v1.2.0`。
- 需要在 PyPI 为本项目配置 Trusted Publishing：
  - Owner：`huangwb8`
  - Repository：`bensz-auto-contribution`
  - Workflow：`publish-pypi.yml`
  - Environment：`pypi`

## 本地检查

创建 release 前先运行：

```bash
python -m pip install --upgrade build twine pytest
python -m pip install '.[mcp]'
python -m pytest -q
rm -rf dist
python -m build
python -m twine check dist/*
python -m pip install --force-reinstall dist/bensz_auto_contribution-*.whl
bac --help
```

## 发布步骤

1. 按 SemVer 更新 `pyproject.toml` 版本号。
2. 将 `CHANGELOG.md` 中对应的 `[Unreleased]` 条目移动到发布版本下。
3. 运行上方本地检查。
4. 提交 release 相关改动。
5. 创建并推送匹配 tag：

```bash
git tag vX.Y.Z
git push origin main --tags
```

6. 基于该 tag 创建 GitHub Release。
7. 发布 GitHub Release 后，`.github/workflows/publish-pypi.yml` 会构建包、检查元数据、上传构建产物并发布到 PyPI。

## 本地发布

当明确需要绕过 GitHub Actions 时，使用本地 PyPI 配置发布：

```bash
rm -rf dist
python -m build
python -m twine check dist/*
python -m twine upload dist/*
```

`twine upload` 默认读取 `~/.pypirc`、keyring 或 `TWINE_USERNAME`/`TWINE_PASSWORD` 等本地配置。不要把 PyPI token 写入仓库、命令历史或发布文档。

同一版本还要创建 GitHub Release 时，先确认 `publish-pypi.yml` 的原始启用状态；若处于启用状态，在创建 Release 前临时停用，Release 创建后恢复，避免 `release.published` 再次触发 PyPI 发布。原本停用的工作流保持停用。停用或恢复失败必须报告实际状态。

```bash
gh workflow disable publish-pypi.yml
# 从本地上传构建产物，创建本版本 GitHub Release
gh workflow enable publish-pypi.yml
```

## 手动触发

工作流也支持 `workflow_dispatch` 手动触发。仅在 `pypi` environment 已启用审批保护时使用，因为它会把当前 `pyproject.toml` 版本发布到 PyPI。

## 失败处理

- 如果 tag 与 `pyproject.toml` 不一致，工作流会在发布前停止。
- 如果 `twine check` 失败，应先修复包元数据再重试。
- 如果 PyPI 因版本已存在而拒绝上传，需要递增版本号并创建新 release。PyPI 文件一经发布不可覆盖。
