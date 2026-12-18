# 设计说明

## 目标

把散在七个单文件脚本里的 CRISPResso2 批处理流程收敛成一个可安装、可测试、可追溯的命令行工具，
并保留旧脚本的输出形态（`batch.txt` 字段、样本命名、汇总 xlsx 列），使新旧结果可以直接比对。

## 模块划分

```
src/crispresso_batchs/
  _version.py    版本号唯一来源（pyproject 构建时读取）
  cli.py         argparse 入口；子命令 batch / pools / baseconvert / doctor / version
  types.py       FastqMode、BatchAmpRecord、CrispressoRunOptions
  utils.py       文件名清洗、guide 解析、反向互补、平台探测、git commit
  table.py       batch_amp 读取与规范化、guide 存在性预检
  organize.py    FASTQ 落盘与 batch.txt 生成（paired / single / concat）
  crispresso.py  命令构建、执行、报告转换（无绘图）
  workflows.py   靶点解析、并发执行、summary.tsv 与运行清单
  pools.py       孔板排版解析、按靶点 stage FASTQ
  baseconvert.py ACtN 统计
  doctor.py      环境预检
```

数据流：

```
batch_amp ──► table ──► workflows ──► organize ──► crispresso(执行) ──► 报告转换
batch_arrays ──► pools(按靶点 stage) ──┘
```

旧脚本的四个变体（paired / single / concat / no_sgRNA）差异只在 FASTQ 准备方式，
现已收敛为 `organize.py` 的一种模式；`no_sgRNA` 等价于表里不给 guide，不再单独存在。

## 为什么去掉绘图

两条原因：

1. matplotlib 在无图形界面的服务器、只读家目录、WSL 上经常出问题（缓存目录不可写、
   字体缓存重建），而绘图不是分析必需品。
2. 逐样本热图会随样本数线性增长，占满结果目录；表格本身已经足够复查。

因此本项目删除 `plotting.py` 与 matplotlib 依赖，并给 CRISPRessoBatch 传
`--suppress_plots --suppress_batch_summary_plots`，一次运行不产生任何 PNG/PDF。
`--plot_window_size` 随之删除（它只影响图）。CRISPResso2 的 HTML 报告保留，因为它是文本报告。

如以后确实需要图，正确做法是另建一个可选包读取结果 xlsx 绘图，而不是把绘图塞回主流程。

## 版本管理与可追溯性

- `_version.py` 是唯一来源；`pyproject.toml` 用 `dynamic = ["version"]` 读取它。
- `crispressobatchs --version` 打印包版本；`crispressobatchs version` 额外打印平台与
  PATH 上的 CRISPRessoBatch 版本。
- 每次运行在输出目录写 `crispressobatchs_run.json`：工具版本、git commit、命令行、
  参数、平台、每个靶点的状态/退出码/耗时。结果目录被复制到别处后仍能回答"这是哪版代码跑出来的"。
- 每个靶点目录写 `CRISPRessoBatch.command.txt`（完整可复现命令）与
  `CRISPRessoBatch.stdout.log`（子进程原始输出）。

## 并发模型

两个独立维度：

- `--threads` 传给 CRISPRessoBatch 的 `-p`，控制单靶点内部线程数；
- `--jobs` 控制同时处理几个靶点（线程池，每个靶点仍是独立子进程）。

总占用约 `threads × jobs`，文档中明确建议不超过物理核数。并发时每个靶点写自己的日志文件，
互不干扰；`summary.tsv` 按输入顺序输出，不受完成顺序影响。

## 退出码

| 码 | 含义 |
|----|------|
| 0 | 全部成功（含被跳过的已完成靶点） |
| 1 | 有靶点失败或输入缺失，结果目录仍可用于复查 |
| 2 | 参数、输入表或环境错误（未开始跑） |
| 130 | 用户中断 |

## 测试策略

- 全部用标准库 `unittest`，不引入 pytest，降低使用者门槛；CI 与本地命令一致。
- 覆盖：guide 解析（多分隔符/去重/反链）、表读取与列校验、三种 FASTQ 模式与样本命名、
  命令构建（含 suppress 标志、多 guide、exclude 默认值）、窗口裁剪与替换统计、dry-run 全链路、
  summary/manifest 产物、CLI 参数与退出码。
- 不做真实 CRISPResso2 的 CI 测试（装 bioconda 太重）；端到端由 `examples/make_demo_data.py`
  加 README「给 AI agent 的验收块」覆盖。

## 刻意不做的事

- 不做 guide 设计、不推断 guide、不补全扩增子序列。
- 不做统计检验或作图。
- 不改 CRISPResso2 的输出结构（只做转表）。
- 不自动清理结果目录（保留策略交给用户/agent）。