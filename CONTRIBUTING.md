# 反馈和维护

公开 Issues 只发版本、环境、合成条件、操作步骤和脱敏后的报错。不要上传真实作业、学号、学校、聊天截图、令牌或本机路径。

1. 在仓库根目录运行 python -m pip install -r underground-structure-course-design/requirements.txt 和 python -B tools/verify.py。
2. 新增分发文件须同步 package-files.txt。模板更改后先人工脱敏再更新校验值。提交前人工检查暂存差异，推送后的检查无法撤回已公开信息。
3. 修改 CHANGELOG.md 和技能版本信息。推送 main 和提交 PR 自动运行测试。
4. 在已审查的 main 提交上创建递增标签，例如 git tag v5.0.1，再执行 git push origin v5.0.1。Actions 会重新检测并发布 ZIP 和摘要。不要重复使用或倒退标签。
5. 从主页下载一次核对校验值。项目目录、测试输出和个人版内容不得加入仓库。
