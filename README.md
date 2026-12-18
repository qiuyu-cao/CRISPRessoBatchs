# CRISPRessoBatchs

CRISPResso2 的批量封装：一次跑完一块 96 孔板或一批克隆扩增子，输出可比对的编辑率与碱基替换表。
命令只有三个——`batch`、`pools`、`baseconvert`，外加一个环境自检 `doctor`。

## 特性

- 96 孔板排版输入，按 `样本|靶点` 自动分拣 FASTQ 并按靶点批量分析。
- 一条扩增子可带多个 sgRNA，每个 guide 各自一个定量窗口。
- 三种输入布局：配对（paired）、单端（single）、R1+R2 拼接（concat）。
- 只输出表格，不生成任何图片（CRISPResso2 绘图已关闭），项目不依赖 matplotlib。
- 每次运行写出 `summary.tsv` 与 `crispressobatchs_run.json`（版本、git commit、命令行、逐靶点状态与耗时）。
- 中断后重跑自动跳过已完成靶点，`--force` 可强制重跑。

## 环境要求

- Python ≥ 3.9
- CRISPResso2 2.3.x（仅 bioconda 发布，PyPI 没有）
- macOS（Intel / Apple Silicon）或 WSL2；Windows 原生 Python 不支持
- WSL 下 `/mnt` 通常不允许符号链接，工具会自动改为复制，无需手动处理

## 安装

```bash
git clone https://github.com/<your-account>/CRISPRessoBatchs.git
cd CRISPRessoBatchs
conda env create -f environment.yml
conda activate crispresso2_env
pip install -e .
crispressobatchs doctor        # 必需项应全部 OK
```

已有 CRISPResso2 2.3.x 环境时，只需：

```bash
conda activate <你的环境>
pip install -e .
crispressobatchs doctor
```

## 快速开始

仓库不含测序数据，脚本会生成一份几百条 reads 的合成数据（预期编辑率约 50%）：

```bash
python examples/make_demo_data.py
crispressobatchs batch --mode paired --fq-dir examples/demo/rawdata \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/out
crispressobatchs pools --batch-arrays examples/demo/pools/batch_arrays_demo.txt \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/pools_out
```

判断成功的三条：两条命令都以 `Succeeded: 2, Failed: 0` 结束；`summary.tsv` 中每行状态为
`succeeded`；输出目录下没有 `*.png`。清理：`python examples/make_demo_data.py --clean`。

## 用法

### 96 孔板（pools）

```bash
crispressobatchs pools --batch-arrays inputs/batch_arrays.txt \
    --batch-amp inputs/batch_amp.xlsx --out-dir results --threads 16 --jobs 2
```

FASTQ 复制到 `results/<靶点>/rawdata/` 后逐靶点分析。`--symlink-fastq` 改为符号链接。

### 按靶点分目录（batch）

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

### 碱基替换统计（baseconvert）

```bash
crispressobatchs baseconvert --batch-amp batch_amp.xlsx --batch-results-dir results --threads 8
```

单 guide 输出三列 `A>G` / `C>T/G/A` / `A>G|C>T`；多 guide 输出两级列名并附 `guides` 工作表。

### 常用选项

| 选项 | 作用 |
|------|------|
| `--dry-run` | 只打印将要执行的 CRISPRessoBatch 命令，不运行、不写文件 |
| `--jobs N` | 同时处理 N 个靶点（每个靶点仍用 `--threads`） |
| `--force` | 重跑已完成的靶点 |
| `--copy-fastq` | 复制而非符号链接 FASTQ（WSL/SMB 下用） |

退出码：`0` 全部成功；`1` 有靶点失败（结果仍可复查）；`2` 参数、输入或环境错误。

## 输入格式

### `batch_amp`（扩增子表，xlsx / xls / csv / tsv）

| 列 | 必填 | 说明 |
|----|------|------|
| `name` | 是 | 靶点名，同时作为结果子目录名；pools 模式下必须与排版表 `\|` 后的靶点一致（区分大小写） |
| `amplicon_seq` | 是 | 扩增子序列 |
| `sgRNA`（或 `guide_seq`） | 否 | 单个或多 guide，多个用逗号/分号/中文逗号/顿号/空格分隔 |
| `quantification_window_coordinates` | 否 | 如 `10-30`；多 guide 行留空 |
| `window_start` / `window_end` | 否 | 与上式二选一 |

一行多 guide 用于同一批 reads 上同时评估多个位点，批级 `Modified%` 是各窗口的并集；
需要逐 sgRNA 独立编辑率时，改为多行（`amplicon_seq` 相同、`name` 与 `sgRNA` 各自独立）。

### `batch_arrays`（孔板排版，纯文本，需 LF 换行）

```
# /absolute/path/to/fastq/dir/plateA
	1	2	3	...	12
A	sample1|TARGET_A	sample2|TARGET_A	NA	...	...
B	sample3|TARGET_B	...
```

- `#` 行写 FASTQ 目录，可连续多行共用同一板布局。
- 表头首列为空，列号写 `1..12` 或 `A1..F12` 均可。
- 单元格格式 `样本|靶点`（按第一个 `|` 拆分），空孔写 `NA` 或留空。
- FASTQ 命名：`<目录名>-R<行>-F<列>.R1.fq.gz` / `.R2.fq.gz`（`.fastq.gz` 亦可）。

## 输出

```
results/
├── summary.tsv                     # 每靶点状态、退出码、耗时
├── crispressobatchs_run.json       # 版本、git commit、命令行、平台、逐靶点记录
├── fq_is_exists.txt                # 仅 pools：每孔 Yes/No/NA
└── <靶点>/
    ├── batch.txt                   # 喂给 CRISPRessoBatch 的样本表
    ├── CRISPRessoBatch.command.txt # 实际执行的完整命令
    ├── CRISPRessoBatch.stdout.log  # CRISPResso2 原始输出
    ├── CRISPRessoBatch_on_batch/   # 编辑率、映射统计、核苷酸比例等 txt/xlsx
    ├── Quantification_window_nucleotide_percentage_aggregated.xlsx
    ├── Nucleotide_percentage_summary_aggregated.xlsx
    └── ACtN_stat.xlsx              # 仅 baseconvert 后产生
```

## 故障排查

| 报错 / 现象 | 处理 |
|-------------|------|
| `CRISPRessoBatch: command not found` | `conda activate crispresso2_env`；非交互 shell 先 `source "$(conda info --base)/etc/profile.d/conda.sh"` |
| `PackagesNotFoundError: crispresso2` | 走 bioconda：`conda install -c conda-forge -c bioconda crispresso2=2.3.3` |
| `guide(s) not found in amplicon_seq` | guide 不在扩增子内（正反链都没有），核对序列后再跑 |
| `no FASTQ matched under <dir>` | batch 要 `<fq-dir>/<靶点名>/*R1.fq.gz`；pools 要 `<目录名>-R<行>-F<列>.R1.fq.gz` |
| `missing FASTQ for plate ... well ...` | 板号/孔号与文件名不符，对照 `fq_is_exists.txt` 检查 |
| `Matplotlib ... cache` 警告 | 家目录只读，`export MPLCONFIGDIR=$HOME/.cache/matplotlib`；不影响正确性 |
| 输出里出现 `*.png` | 装的是 2.0.x 或改回了绘图，确认 `crispressobatchs --version` 为 2.1.0 |

## 开发

```bash
python -m unittest discover -s tests -t .   # 单元测试
ruff check .                                 # 静态检查
```

`src/crispresso_batchs/` 为包本体（cli / workflows / organize / crispresso / pools /
baseconvert / table / types / utils / doctor），`tests/` 为测试，`examples/` 为合成数据脚本，
模块划分与设计取舍见 [docs/design.md](docs/design.md)，版本历史见 [CHANGELOG.md](CHANGELOG.md)。
GitHub Actions 在 Ubuntu 与 macOS 上跑 3.9 / 3.11 / 3.12。

## 许可

MIT，见 [LICENSE](LICENSE)。
