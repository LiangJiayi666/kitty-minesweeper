# 成绩、启动与分发测试记录

日期：2026-11-29（Asia/Shanghai）。负责 agent：persistence_playtest。

## 测试方式与范围

- 使用真实 `Minesweeper` 类，成绩文件只写入 `TemporaryDirectory`，没有改动用户排行榜。
- 持久化覆盖两个预设模式、缺失文件、250 次连续保存后的最快十条、旧日期和小数精度、自定义模式不落盘、空文件、错误表头、坏 CSV、非 UTF-8、非数字、NaN、正负无穷、负数、空时间、目录占位、权限失败、部分写入失败。
- 启动覆盖 e/m 大小写与空白、自定义最小棋盘/最低雷数/最大雷数、多轮非法输入后重试。仅 Tk 布局控件使用轻量替身，实际输入、main、状态初始化逻辑照常执行；真实 GUI 测试由另一 agent 执行。
- 分发覆盖默认资源路径与当前工作目录隔离、四个 GIF 存在、Notebook 与 `.py` 全文一致、Notebook 可编译。
- 沿项目路径未找到适用的 AGENTS.md。

复跑命令（工作目录为 workspace 根目录）：

```powershell
python -m unittest discover -s '05_小工具与实验/扫雷/tests' -p test_persistence_playtest.py -v
```

## 已复现的问题

1. **非数字历史成绩导致异常。** 在临时成绩文件写入 `time,date\nnot-a-time,2026-11-01 12:00\n` 后调用 `save_score()`，`sort_values()` 抛出未捕获 `TypeError: '<' not supported between instances of 'float' and 'str'`。
2. **成绩文件校验不足。** `wrong,header\nfoo,bar\n` 被静默改写为四列；NaN、负数、无穷和空时间均被接收入榜。已交给主 agent 加入表头、数值类型、有限值与非负校验；异常时警告并保留原文件。修复后的全部对应回归通过。
3. **保存中途失败破坏旧排行榜。** 以合法旧成绩 `time,date\n1.5,2024-12-23 10:02\n` 开始，对 `DataFrame.to_csv` 注入“写出部分数据后抛 OSError”，收到警告但原文件内容变成 `time,date\nBROKEN`。主 agent 已改为同目录临时文件完整写入、关闭后再原子替换；部分写入失败和替换时目标文件被锁两种故障均保留原表并清除临时文件，回归通过。

## 运行记录

- 首轮 15 个测试：13 个通过；1 个错误（非数字 TypeError）、1 个失败（错误表头未警告）。
- 补充数值边界后 17 个测试：校验修复后全部通过，耗时 4.465 秒。
- 增加部分写入故障后 18 个测试：17 通过、1 失败，耗时 6.319 秒；唯一失败对应上述问题 3，已报告主 agent。
- 原子写入修复后，加入目标替换失败与临时文件清理检查：**19 个测试全部通过，耗时 8.751 秒**。最终原始输出见 `artifacts/persistence_final_results.txt`。
- 并行修改布局期间曾出现 Tk 替身缺少 Frame 的测试设施错误；已扩展布局替身并复跑，非游戏缺陷。

注意：250 次是独立成绩保存操作，不计作 GUI 实际对局。
