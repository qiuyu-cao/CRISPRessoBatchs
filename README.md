# CRISPRessoBatchs

CRISPResso2 的批量封装：一次处理整块 96 孔板或一批克隆扩增子，产出可比对的
编辑率与替换统计表。命令只有三个：`batch`、`pools`、`baseconvert`，外加一个
环境自检 `doctor`。

- 输入只需两张表：扩增子表 `batch_amp`（`name` / `amplicon_seq` / `sgRNA`）和孔板排版表 `batch_arrays`。
- 一条扩增子可以带多个 sgRNA，每个 guide 各自一个定量窗口。
- 只输出表格（xlsx/tsv），**不生成任何图片**：CRISPResso2 的绘图已用 `--suppress_plots --suppress_batch_summary_plots` 关闭，项目自身也不依赖 matplotlib。
- 每次运行在输出目录留下 `summary.tsv` 与 `crispressobatchs_run.json`（版本、git commit、命令行、每个靶点耗时与状态）。

本文档同时面向人和 AI agent：安装、命令、输入格式只在这里维护，不另设副本；
文末「故障排查」「macOS / WSL 差异」「给 AI agent 的验收块」是执行时的硬约束。

## 子命令

| 命令 | 用途 | 输入 |
|------|------|------|
| `batch` | 已按靶点分好目录的 FASTQ（配对/单端/拼接三种模式） | `--fq-dir` + `--batch-amp` |
| `pools` | 96 孔板排版，按 `样本\|靶点` 自动分拣 FASTQ 再跑 batch | `--batch-arrays` + `--batch-amp` |
| `baseconvert` | 从 `Alleles_frequency_table.zip` 统计 A>G / C>T/G/A 等碱基转换 | `--batch-amp` + `--batch-results-dir` |
| `doctor` | 检查 Python、pandas/openpyxl、CRISPRessoBatch、输出目录、Matplotlib 缓存 | — |

## 安装

CRISPResso2 只在 bioconda 发布，不在 PyPI，因此先建 conda 环境：

```bash
git clone https://github.com/<your-account>/CRISPRessoBatchs.git
cd CRISPRessoBatchs
conda env create -f environment.yml
conda activate crispresso2_env
pip install -e .
crispressobatchs doctor
```

已有 CRISPResso2 2.3.x 环境时，只需最后两步：

```bash
conda activate <你的环境>
pip install -e .
crispressobatchs doctor
```

Windows 用户请在 WSL 里装，不要在 Windows 原生 Python 下装（CRISPResso2 依赖较重的
Linux 构建）。macOS（Intel 与 Apple Silicon）与 WSL2 都验证可用。

## 快速验证

仓库里不含测序数据；下面的脚本生成一份几百条 reads 的合成数据（预期编辑率约 50%）：

```bash
python examples/make_demo_data.py
crispressobatchs doctor --out-dir examples/demo/out
crispressobatchs batch --mode paired --fq-dir examples/demo/rawdata \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/out
crispressobatchs pools --batch-arrays examples/demo/pools/batch_arrays_demo.txt \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/pools_out
```

两条命令都以 `Succeeded: 2, Failed: 0` 结束，`summary.tsv` 中每行状态为
`succeeded`。清理：`python examples/make_demo_data.py --clean`。

## 输入格式

### `batch_amp`（扩增子表，xlsx / xls / csv / tsv）

| 列 | 必填 | 说明 |
|----|------|------|
| `name` | 是 | 靶点名，同时是结果子目录名；pools 模式下必须与排版表 `\|` 后的靶点一致（区分大小写） |
| `amplicon_seq` | 是 | 扩增子序列 |
| `sgRNA`（或 `guide_seq`） | 否 | 单个或多 guide；多个用逗号/分号/中文逗号/顿号/空格分隔，程序统一成 CRISPResso2 认的逗号串 |
| `quantification_window_coordinates` | 否 | 如 `10-30`；多 guide 行留空 |
| `window_start` / `window_end` | 否 | 与上式二选一 |

多 guide 的两种用法：

- **一行多 guide**：同一批 reads 上同时评估多个切割位点。批级 `Modified%` 是所有
  guide 窗口的并集，不能归因到单个 sgRNA。
- **多行各一 guide**（推荐做 sgRNA 比较）：`amplicon_seq` 相同、`name` 与 `sgRNA`
  各自独立，每个靶点单独跑一次，得到独立编辑率。

### `batch_arrays`（孔板排版，纯文本）

```
# /absolute/path/to/fastq/dir/plateA
	1	2	3	...	12
A	sample1|TARGET_A	sample2|TARGET_A	NA	...	...
B	sample3|TARGET_B	...
...
```

- `#` 开头的行写 FASTQ 目录（可连续多行，共用同一个板布局）。
- 表头首列为空，列号写 `1..12` 或 `A1..F12` 都可。
- 单元格格式 `样本名|靶点名`（按第一个 `|` 拆分），空孔写 `NA` 或留空。
- FASTQ 命名：`<目录名>-R<行>-F<列>.R1.fq.gz` / `.R2.fq.gz`（`.fastq.gz` 亦可）。

## 常用命令

```bash
# 96 孔板：复制 FASTQ 到 results/<靶点>/rawdata/，逐靶点跑
crispressobatchs pools --batch-arrays inputs/batch_arrays.txt \
    --batch-amp inputs/batch_amp.xlsx --out-dir results --threads 16 --jobs 2

# 克隆测序（单端），直接引用原始路径，不搬运文件
crispressobatchs batch --mode single --fq-dir rawdata --batch-amp batch_amp.xlsx \
    --out-dir results --use-original-paths --min-aln-score 30

# R1+R2 拼成单端再跑
crispressobatchs batch --mode concat --fq-dir rawdata --batch-amp batch_amp.xlsx --out-dir results

# 只打印将要执行的命令，不跑
crispressobatchs pools --batch-arrays inputs/batch_arrays.txt --batch-amp batch_amp.xlsx \
    --out-dir results --dry-run

# 碱基转换统计（多 guide 会得到两级列名 + guides 工作表）
crispressobatchs baseconvert --batch-amp batch_amp.xlsx --batch-results-dir results --threads 8
```

退出码：`0` 全部成功；`1` 有靶点失败（结果目录仍可用）；`2` 参数或环境错误。

## 输出结构

```
results/
├── summary.tsv                     # 每靶点状态、退出码、耗时
├── crispressobatchs_run.json       # 版本、git commit、命令行、平台、逐靶点记录
├── fq_is_exists.txt                # 仅 pools：每孔 Yes/No/NA
└── <靶点>/
    ├── batch.txt                   # 喂给 CRISPRessoBatch 的样本表
    ├── CRISPRessoBatch.command.txt # 实际执行的完整命令（可复现）
    ├── CRISPRessoBatch.stdout.log  # CRISPResso2 原始输出
    ├── CRISPRessoBatch_on_batch/
    │   ├── CRISPRessoBatch_quantification_of_editing_frequency.txt/.xlsx
    │   ├── CRISPRessoBatch_mapping_statistics.txt/.xlsx
    │   ├── Nucleotide_percentage_summary*.txt/.xlsx
    │   ├── CRISPResso_on_<样本>/    # 每样本原始表格（多 guide 时每 guide 一套 around_sgRNA 表）
    │   └── ...
    ├── Quantification_window_nucleotide_percentage_aggregated.xlsx
    ├── Nucleotide_percentage_summary_aggregated.xlsx
    └── ACtN_stat.xlsx              # 仅 baseconvert 后产生
```

中断后重跑默认跳过已完成靶点（判据：`CRISPRessoBatch_status.json` 的
`percent_complete == 100`）；`--force` 强制重跑。

## 与旧脚本的关系

旧版的 `CRISPRessoBatchs.py`、`CRISPRessoBatchs_single.py`、`CRISPRessoBatchs_no_sgRNA.py`、
`CRISPRessoBatchs_concat.py`、`CRISPRessoBatchs_copy.py`、`CRISPRessoPools.py`、
`BaseConvert_stat.py` 已不在此仓库，备份在相邻的 `CRISPRessoBatchs_bak/` 目录。对应关系：

| 旧脚本 | 新命令 |
|--------|--------|
| `CRISPRessoBatchs.py` | `batch --mode paired` |
| `CRISPRessoBatchs_single.py` | `batch --mode single` |
| `CRISPRessoBatchs_no_sgRNA.py` | `batch --mode single`（表里不给 `sgRNA`） |
| `CRISPRessoBatchs_concat.py` | `batch --mode concat` |
| `CRISPRessoBatchs_copy.py` | `batch --mode paired --copy-fastq` |
| `CRISPRessoPools.py` | `pools` |
| `BaseConvert_stat.py` | `baseconvert` |

模块划分与设计取舍见 [docs/design.md](docs/design.md)，版本历史见 [CHANGELOG.md](CHANGELOG.md)。

## 故障排查

| 报错 / 现象 | 原因 | 处理 |
|-------------|------|------|
| `CRISPRessoBatch: command not found` | conda 环境未激活 | `conda activate crispresso2_env`；非交互 shell 先 `source "$(conda info --base)/etc/profile.d/conda.sh"` |
| `PackagesNotFoundError: crispresso2` | 没走 bioconda 频道 | `conda install -c conda-forge -c bioconda crispresso2=2.3.3` |
| `Matplotlib ... cache` / `~/.matplotlib is not a writable directory` | 家目录只读 | `export MPLCONFIGDIR=$HOME/.cache/matplotlib`；仅警告，不阻断 |
| `Operation not permitted` / 符号链接创建失败 | WSL `/mnt`、SMB 或 FAT 盘 | 加 `--copy-fastq`（batch）或不用 `--symlink-fastq`（pools） |
| `Missing required columns in amplicon table` | 表头写错或多空格 | 表头必须是 `name`、`amplicon_seq`（`sgRNA` 可选） |
| `No usable target rows found` | 首行不是表头，或 name 列被合并单元格破坏 | 检查表结构后另存 csv 重试 |
| `guide(s) not found in amplicon_seq` | guide 不在扩增子内（正反链都没有） | 核对序列/版本；硬跑只会得到 0% 编辑的假结果 |
| `no FASTQ matched under <dir>` | 目录层级或命名不符 | batch 要 `<fq-dir>/<靶点名>/*R1.fq.gz`；pools 要 `<目录名>-R<行>-F<列>.R1.fq.gz` |
| `FASTQ directory not found` | 路径写错或盘未挂载 | `ls` 确认；WSL 先 `mount -t drvfs E: /mnt/e` |
| pools 里大量 `No` | FASTQ 命名与板号/孔号不匹配 | 对照 `fq_is_exists.txt` 逐孔检查 |
| `Alleles_frequency_table.zip not found` | 该样本 CRISPResso 未跑成功 | 看 `<靶点>/CRISPRessoBatch.stdout.log` |
| 输出里出现 `*.png` | 装的是 2.0.x，或有人加回了绘图 | 确认 `crispressobatchs --version` 是 2.1.0 |
| `error: package directory 'src/crispresso_batchs' does not exist` | 不在仓库根目录执行 `pip install -e .` | `cd` 到含 `pyproject.toml` 的目录 |
| 跑到一半退出、重跑很慢 | 误加了 `--force` | 默认会跳过 `percent_complete == 100` 的靶点 |

## macOS / WSL 差异

| 项目 | macOS | WSL2 |
|------|-------|------|
| FASTQ stage | 默认符号链接（省磁盘） | 默认复制（`/mnt` 常拒绝符号链接） |
| 路径写法 | `/Users/...` | `/mnt/e/...`，Windows 的 `E:` 盘要换算 |
| conda 激活 | zsh 需 `conda init zsh` | 非交互 shell 用 `source "$(conda info --base)/etc/profile.d/conda.sh"` |
| 换行符 | LF | `batch_arrays.txt` 必须 LF，用 `dos2unix` 而不是记事本另存 |
| 内存 | — | `~/.wslconfig` 里 `[wsl2] memory=32GB`，改完 `wsl --shutdown` |
| 长任务 | `caffeinate -i <命令>` 防休眠 | 无需额外处理 |
| 图缓存 | `MPLCONFIGDIR` 可留默认 | 建议设到 Linux 侧 `$HOME/.cache/matplotlib`，别写 `/mnt` |

Windows 原生（`MINGW*` / `MSYS*` / `CYGWIN*`）不支持，请在 WSL 里装。

## 给 AI agent 的验收块

agent 读完本文档即可执行；下面是可机器判定的完成标准，缺一条都不算成功。

```bash
# 1) 环境：必需项必须全绿（[WARN] 可接受）
crispressobatchs doctor --out-dir /tmp/crispresso_check

# 2) demo：batch 与 pools 都要 2/2 成功
python examples/make_demo_data.py
crispressobatchs batch --mode paired --fq-dir examples/demo/rawdata \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/out --threads 4
crispressobatchs pools --batch-arrays examples/demo/pools/batch_arrays_demo.txt \
    --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/pools_out --threads 4

# 3) 产物断言：版本、状态、无图片、编辑率（demo 预期约 50%）
python - <<'PY'
import json, pathlib, pandas as pd
out = pathlib.Path("examples/demo/out")
m = json.loads((out / "crispressobatchs_run.json").read_text())
assert m["version"] == "2.1.0" and all(t["status"] == "succeeded" for t in m["targets"])
assert not list(out.rglob("*.png")), "不应产生任何图片"
x = out / "DEMO_T1" / "CRISPRessoBatch_on_batch" / \
    "CRISPRessoBatch_quantification_of_editing_frequency.xlsx"
print(pd.read_excel(x)[["Modified%", "Reads_aligned"]].to_string(index=False))
PY
```

真实数据跑完后的验收：`summary.tsv` 每行 `succeeded`；`crispressobatchs_run.json`
里没有 `failed`/`missing`；`Reads_aligned` 不为 0；pools 的 `fq_is_exists.txt` 里
`No` 的孔位能解释。

执行约束（防止把错误数据当结果）：

- 缺 `batch_amp` / `batch_arrays` / FASTQ 目录，或路径不可访问 → 停下来问，不要猜路径，不要编造扩增子或 guide 序列。
- `guide(s) not found in amplicon_seq` 是硬信号：序列写错或版本不符，问清楚再跑。
- 同一报错连续出现两次 → 停下报告，不要反复换参数硬试。
- 不要 `sudo`、不要改用户已有的 conda 环境、不要往仓库提交结果目录或演示数据。
- 交付时给出三条路径：`summary.tsv`、`crispressobatchs_run.json`、
  `CRISPRessoBatch_on_batch/CRISPRessoBatch_quantification_of_editing_frequency.xlsx`。

## 许可

MIT，见 [LICENSE](LICENSE)。
