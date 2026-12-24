# CRISPRessoBatchs

CRISPRessoBatchs 是 CRISPResso2 的批量封装工具。该工具一次分析整块 96 孔板或一批克隆扩增子，输出编辑率表与碱基替换表。工具提供 `batch`、`pools`、`baseconvert` 三个子命令，并提供环境自检子命令 `doctor`。

## 特性

- `pools` 子命令读取 96 孔板排版表，按单元格中的「样本|靶点」把 FASTQ 分拣到各靶点目录。
- 一条扩增子可以携带多个 guide RNA（sgRNA）。CRISPResso2 为每个 sgRNA 建立独立的定量窗口。
- `batch` 子命令接受三种 FASTQ 布局：`paired`、`single`、`concat`。
- 工具调用 CRISPResso2 时保留其绘图输出（如 `Nucleotide_percentage_quilt.png`）。工具本身不导入 matplotlib。
- 每次运行写出 `summary.tsv`，记录逐靶点状态、退出码与耗时。
- 每次运行写出 `crispressobatchs_run.json`，记录工具版本、git commit、命令行、平台与逐靶点状态。
- 重跑时工具跳过已完成的靶点。用户加 `--force` 后，工具重跑全部靶点。

## 环境要求

- 工具要求 Python 3.9 或更高版本。
- 工具调用 CRISPResso2 2.3.x。CRISPResso2 只在 bioconda 发布，PyPI 上没有该软件。
- 工具在 macOS（Apple Silicon）与 WSL2 上验证可用。Windows 原生 Python 不支持。
- WSL 的 `/mnt` 通常拒绝符号链接。工具遇到符号链接失败后改为复制 FASTQ。

## 安装

以下命令创建 conda 环境 `crispresso2_env`、安装本项目，并执行环境自检。

```bash
git clone https://github.com/qiuyu-cao/CRISPRessoBatchs.git
cd CRISPRessoBatchs
conda env create -f environment.yml
conda activate crispresso2_env
pip install -e .
crispressobatchs doctor        # 必需项应全部 OK
```

机器上已有 CRISPResso2 2.3.x 环境时，用户执行以下三条命令即可。

```bash
conda activate <你的环境>
pip install -e .
crispressobatchs doctor
```

## 快速开始

仓库不含测序数据。`examples/make_demo_data.py` 生成一份合成数据，编辑率约 50%，用于验证安装。以下三条命令生成合成数据，并分别运行 `batch` 与 `pools` 工作流。

```bash
python examples/make_demo_data.py
crispressobatchs batch --mode paired --fq-dir examples/demo/rawdata \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/out
crispressobatchs pools --batch-arrays examples/demo/pools/batch_arrays_demo.txt \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/pools_out
```

验收标准有三条：

- 两条命令都以 `Succeeded: 2, Failed: 0` 结束。
- `summary.tsv` 的每行状态为 `succeeded`。
- 输出目录包含 `Nucleotide_percentage_quilt.png`。

用户执行 `python examples/make_demo_data.py --clean` 可删除合成数据。

## 用法

### 96 孔板（`pools`）

`pools` 子命令先把 FASTQ 复制到 `results/<靶点>/rawdata/`，再逐靶点运行 CRISPResso2。用户加 `--symlink-fastq` 后，工具改用符号链接。

```bash
crispressobatchs pools --batch-arrays inputs/batch_arrays.txt \
    --batch-amp inputs/batch_amp.xlsx --out-dir results --threads 16 --jobs 2
```

### 按靶点分目录（`batch`）

`batch` 子命令处理已按靶点分好目录的 FASTQ。以下三组命令分别对应 `paired`、`single`、`concat` 三种布局。

```bash
# 配对
crispressobatchs batch --mode paired --fq-dir rawdata --batch-amp batch_amp.xlsx \
    --out-dir results --threads 12
# 单端（克隆测序），直接引用原始路径
crispressobatchs batch --mode single --fq-dir rawdata --batch-amp batch_amp.xlsx \
    --out-dir results --use-original-paths --min-aln-score 30
# R1+R2 拼成单端
crispressobatchs batch --mode concat --fq-dir rawdata --batch-amp batch_amp.xlsx --out-dir results
```

### 碱基替换统计（`baseconvert`）

`baseconvert` 子命令读取 CRISPRessoBatch 输出的 `Alleles_frequency_table.zip`，统计碱基替换。单 guide 靶点得到 `A>G`、`C>T/G/A`、`A>G|C>T` 三列。多 guide 靶点得到两级列名。工具的 `guides` 工作表记录各 guide 在扩增子中的位置。

```bash
crispressobatchs baseconvert --batch-amp batch_amp.xlsx --batch-results-dir results --threads 8
```

### 常用选项

下表列出常用选项。

| 选项 | 作用 |
|------|------|
| `--dry-run` | 只打印将要执行的 CRISPRessoBatch 命令，不运行、不写文件 |
| `--jobs N` | 同时处理 N 个靶点（每个靶点仍用 `--threads`） |
| `--force` | 重跑已完成的靶点 |
| `--copy-fastq` | 复制而非符号链接 FASTQ（WSL/SMB 下用） |

工具用以下退出码表示运行结果。

| 退出码 | 含义 |
|--------|------|
| `0` | 全部靶点成功 |
| `1` | 部分靶点失败，结果目录仍可复查 |
| `2` | 参数、输入或环境错误 |
| `130` | 用户中断 |

## 输入格式

### `batch_amp`（扩增子表）

`batch_amp` 表描述每个靶点的扩增子与 guide。工具读取 xlsx、xls、csv、tsv 四种格式。表中各列如下。

| 列 | 必填 | 说明 |
|----|------|------|
| `name` | 是 | 靶点名，同时作为结果子目录名；pools 模式下必须与排版表 `\|` 后的靶点一致（区分大小写） |
| `amplicon_seq` | 是 | 扩增子序列 |
| `sgRNA`（或 `guide_seq`） | 否 | 单个或多 guide，多个用逗号/分号/中文逗号/顿号/空格分隔 |
| `quantification_window_coordinates` | 否 | 如 `10-30`；多 guide 行留空 |
| `window_start` / `window_end` | 否 | 与上式二选一 |

用户在一行写多个 guide 时，工具在同一批 reads 上同时评估多个位点。此时批级 `Modified%` 是各 guide 窗口的并集。用户需要逐 sgRNA 的独立编辑率时，把每个 guide 写成独立一行，各行共用同一 `amplicon_seq`。

### `batch_arrays`（孔板排版表）

`batch_arrays` 是纯文本排版表，换行符必须是 LF。

```
# /absolute/path/to/fastq/dir/plateA
	1	2	3	...	12
A	sample1|TARGET_A	sample2|TARGET_A	NA	...	...
B	sample3|TARGET_B	...
```

- `#` 开头的行写 FASTQ 目录。连续多行 `#` 表示这些目录共用同一块板布局。
- 表头首列为空。列号可以是 `1..12`，也可以是 `A1..F12`。
- 单元格格式为 `样本|靶点`。工具按第一个 `|` 拆分单元格。用户对空孔写 `NA`，或者留空。
- FASTQ 文件名为 `<目录名>-R<行>-F<列>.R1.fq.gz` 与 `<目录名>-R<行>-F<列>.R2.fq.gz`。工具也接受 `.fastq.gz` 后缀。

## 输出

每次运行，工具在输出目录写入以下文件与目录。

```
results/
├── summary.tsv                     # 每靶点状态、退出码、耗时
├── crispressobatchs_run.json       # 版本、git commit、命令行、平台、逐靶点记录
├── fq_is_exists.txt                # 仅 pools：每孔 Yes/No/NA
└── <靶点>/
    ├── batch.txt                   # 喂给 CRISPRessoBatch 的样本表
    ├── CRISPRessoBatch.command.txt # 实际执行的完整命令
    ├── CRISPRessoBatch.stdout.log  # CRISPResso2 原始输出
    ├── CRISPRessoBatch_on_batch/   # 编辑率、映射统计、核苷酸比例等 txt/xlsx 与 CRISPResso2 图
    ├── Quantification_window_nucleotide_percentage_aggregated.xlsx
    ├── Nucleotide_percentage_summary_aggregated.xlsx
    └── ACtN_stat.xlsx              # 仅 baseconvert 后产生
```

## 故障排查

下表按报错原文列出常见问题与处理方式。

| 报错 / 现象 | 处理 |
|-------------|------|
| `CRISPRessoBatch: command not found` | `conda activate crispresso2_env`；非交互 shell 先 `source "$(conda info --base)/etc/profile.d/conda.sh"` |
| `PackagesNotFoundError: crispresso2` | 走 bioconda：`conda install -c conda-forge -c bioconda crispresso2=2.3.3` |
| `guide(s) not found in amplicon_seq` | guide 不在扩增子内（正反链都没有），核对序列后再跑 |
| `no FASTQ matched under <dir>` | batch 要 `<fq-dir>/<靶点名>/*R1.fq.gz`；pools 要 `<目录名>-R<行>-F<列>.R1.fq.gz` |
| `missing FASTQ for plate ... well ...` | 板号/孔号与文件名不符，对照 `fq_is_exists.txt` 检查 |
| `Matplotlib ... cache` 警告 | 家目录只读，`export MPLCONFIGDIR=$HOME/.cache/matplotlib`；不影响正确性 |
| 输出里没有 `*.png` | 检查 `CRISPRessoBatch.command.txt` 中没有 `--suppress_plots`；查看 `CRISPRessoBatch.stdout.log` 中的 matplotlib 报错 |

## 开发

项目包含 70 个单元测试，全部使用标准库 `unittest`。用户执行以下两条命令执行本地检查。

```bash
python -m unittest discover -s tests -t .   # 单元测试
ruff check .                                 # 静态检查
```

`ruff` 属于 `dev` 可选依赖。用户执行 `pip install -e ".[dev]"` 后可以运行静态检查。

`src/crispresso_batchs/` 存放包本体，包含 `cli`、`workflows`、`organize`、`crispresso`、`pools`、`baseconvert`、`table`、`types`、`utils`、`doctor` 等模块。`tests/` 存放单元测试，`examples/` 存放合成数据脚本，`docs/design.md` 记录模块划分与设计取舍，`CHANGELOG.md` 记录版本历史。GitHub Actions 在 Ubuntu 24.04 与 macOS 上以 Python 3.9、3.11、3.12 运行单元测试。

## 许可

本项目采用 MIT 许可，条款见 [LICENSE](LICENSE)。
